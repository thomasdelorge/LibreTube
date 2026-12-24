"""JSON API used by the Android app."""

import json
import sqlite3
import time
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from . import backups, llm, youtube
from .auth import require_app
from .db import connect, get_db, save_video

router = APIRouter(prefix="/api", dependencies=[Depends(require_app)])

MAX_BACKUP = 50 * 1024 * 1024

Db = Annotated[sqlite3.Connection, Depends(get_db, scope="function")]  # committed before the answer is sent
VideoId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{11}$")]
Millis = Annotated[int, Field(ge=0, lt=2**53)]


class Video(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str | None = Field(None, max_length=500)
    channel: str | None = Field(None, max_length=500)
    duration_s: int | None = Field(None, lt=2**53)


class View(Video):
    id: UUID
    video_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    started_at: Millis
    watched_ms: Millis
    max_position_ms: Millis


class Rating(Video):
    rating: int | None = Field(ge=1, le=5)


class Comment(Video):
    position_s: int | None = Field(ge=0, lt=2**31)
    text: str = Field(min_length=1, max_length=10_000)
    created_at: Millis


class SummaryRequest(Video):
    model: str = Field(llm.DEFAULT_MODEL, pattern=r"^[\w~./:-]{1,100}$")


def _import(raw: bytes) -> str:
    backup = backups.parse(raw)
    if backup is None:
        raise HTTPException(422, "ce n'est pas une sauvegarde LibreTube")
    name = backups.save(raw)
    conn = connect()
    try:
        with conn:
            backups.import_history(conn, backup)
    finally:
        conn.close()
    return name


@router.put("/backups", status_code=201)
async def put_backup(request: Request) -> dict:
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BACKUP:
            raise HTTPException(413, "sauvegarde trop grosse")
    return {"name": await run_in_threadpool(_import, bytes(raw))}


@router.post("/views", status_code=204)
def post_views(views: Annotated[list[View], Field(max_length=500)], db: Db) -> None:
    for view in views:
        save_video(db, view.video_id, view.title, view.channel, view.duration_s)
        # sent again when a session has grown, or when the answer was lost
        db.execute(
            """INSERT INTO view VALUES (?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET
                watched_ms = MAX(watched_ms, excluded.watched_ms),
                max_position_ms = MAX(max_position_ms, excluded.max_position_ms)""",
            (str(view.id), view.video_id, view.started_at, view.watched_ms, view.max_position_ms),
        )


@router.get("/videos/{video_id}")
def get_video(video_id: VideoId, db: Db) -> dict:
    review = db.execute("SELECT rating FROM review WHERE video_id = ?", (video_id,)).fetchone()
    return {
        "rating": review["rating"] if review else None,
        "comments": [dict(row) for row in read_comments(db, video_id)],
        "summary": read_summary(db, video_id),
    }


def read_comments(db: sqlite3.Connection, video_id: str) -> list[sqlite3.Row]:
    """General comments first, then along the video."""
    return db.execute(
        "SELECT id, position_s, text, created_at FROM comment WHERE video_id = ? ORDER BY position_s, created_at",
        (video_id,),
    ).fetchall()


@router.put("/videos/{video_id}/rating", status_code=204)
def put_rating(video_id: VideoId, body: Rating, db: Db) -> None:
    save_video(db, video_id, body.title, body.channel, body.duration_s)
    if body.rating is None:
        db.execute("DELETE FROM review WHERE video_id = ?", (video_id,))
    else:
        db.execute(
            "INSERT OR REPLACE INTO review VALUES (?, ?, ?)", (video_id, body.rating, int(time.time() * 1000))
        )


@router.put("/videos/{video_id}/comments/{comment_id}", status_code=204)
def put_comment(video_id: VideoId, comment_id: UUID, body: Comment, db: Db) -> None:
    save_video(db, video_id, body.title, body.channel, body.duration_s)
    db.execute(
        """INSERT INTO comment VALUES (?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET
            text = excluded.text, position_s = excluded.position_s""",
        (str(comment_id), video_id, body.position_s, body.text, body.created_at),
    )


@router.delete("/videos/{video_id}/comments/{comment_id}", status_code=204)
def delete_comment(video_id: VideoId, comment_id: UUID, db: Db) -> None:
    db.execute("DELETE FROM comment WHERE id = ? AND video_id = ?", (str(comment_id), video_id))


def read_summary(db: sqlite3.Connection, video_id: str) -> dict | None:
    row = db.execute("SELECT model, content FROM summary WHERE video_id = ?", (video_id,)).fetchone()
    return {"model": row["model"], **json.loads(row["content"])} if row else None


def read_transcript(db: sqlite3.Connection, video_id: str) -> list[dict] | None:
    row = db.execute("SELECT segments FROM transcript WHERE video_id = ?", (video_id,)).fetchone()
    return youtube.merge(json.loads(row["segments"])) if row else None


def _transcript(db: sqlite3.Connection, video_id: str) -> list[dict]:
    if cached := read_transcript(db, video_id):
        return cached
    try:
        language, segments = youtube.fetch_transcript(video_id)
    except youtube.NoTranscript as error:
        raise HTTPException(404, "pas de transcript pour cette vidéo") from error
    except youtube.TranscriptError as error:
        raise HTTPException(503, f"YouTube ne donne pas le transcript ({error})") from error
    save_video(db, video_id)
    db.execute(
        "INSERT OR REPLACE INTO transcript VALUES (?, ?, ?)",
        (video_id, language, json.dumps(segments, ensure_ascii=False)),
    )
    db.commit()  # keep it even if the summary fails, and don't hold a write lock during the LLM call
    return youtube.merge(segments)


def read_chapters(db: sqlite3.Connection, video_id: str) -> list[dict]:
    """Chapters from the cache, or from YouTube the first time."""
    if row := db.execute("SELECT content FROM chapter WHERE video_id = ?", (video_id,)).fetchone():
        return json.loads(row["content"])
    try:
        chapters = youtube.fetch_chapters(video_id)
    except youtube.ChaptersError:
        return []  # not stored, so the next visit tries again
    save_video(db, video_id)
    db.execute(
        "INSERT OR REPLACE INTO chapter VALUES (?, ?)", (video_id, json.dumps(chapters, ensure_ascii=False))
    )
    db.commit()
    return chapters


@router.get("/videos/{video_id}/chapters")
def get_chapters(video_id: VideoId, db: Db) -> list[dict]:
    return read_chapters(db, video_id)


@router.get("/videos/{video_id}/transcript")
def get_transcript(video_id: VideoId, db: Db) -> list[dict]:
    return _transcript(db, video_id)


@router.post("/videos/{video_id}/summary")
def post_summary(video_id: VideoId, body: SummaryRequest, db: Db) -> dict:
    segments = _transcript(db, video_id)
    try:
        summary = llm.summarize(body.title, segments, read_chapters(db, video_id), body.model)
    except llm.LlmError as error:
        raise HTTPException(502, str(error)) from error
    save_video(db, video_id, body.title, body.channel, body.duration_s)
    db.execute(
        "INSERT OR REPLACE INTO summary VALUES (?, ?, ?, ?)",
        (video_id, body.model, summary.model_dump_json(), int(time.time() * 1000)),
    )
    return {"model": body.model, **summary.model_dump()}
