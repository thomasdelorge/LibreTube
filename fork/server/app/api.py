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


class Review(Video):
    rating: int | None = Field(None, ge=1, le=5)
    comment: str = Field("", max_length=10_000)


class Note(Video):
    position_s: int = Field(ge=0, lt=2**31)
    text: str = Field(min_length=1, max_length=10_000)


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
    review = db.execute("SELECT rating, comment FROM review WHERE video_id = ?", (video_id,)).fetchone()
    notes = db.execute(
        "SELECT id, position_s, text FROM note WHERE video_id = ? ORDER BY position_s, created_at",
        (video_id,),
    ).fetchall()
    return {
        "rating": review["rating"] if review else None,
        "comment": review["comment"] if review else "",
        "notes": [dict(note) for note in notes],
        "summary": read_summary(db, video_id),
    }


@router.put("/videos/{video_id}/review", status_code=204)
def put_review(video_id: VideoId, review: Review, db: Db) -> None:
    save_video(db, video_id, review.title, review.channel, review.duration_s)
    if review.rating is None and not review.comment:
        db.execute("DELETE FROM review WHERE video_id = ?", (video_id,))
        return
    db.execute(
        "INSERT OR REPLACE INTO review VALUES (?, ?, ?, ?)",
        (video_id, review.rating, review.comment, int(time.time() * 1000)),
    )


@router.put("/videos/{video_id}/notes/{note_id}", status_code=204)
def put_note(video_id: VideoId, note_id: UUID, note: Note, db: Db) -> None:
    save_video(db, video_id, note.title, note.channel, note.duration_s)
    db.execute(
        "INSERT INTO note VALUES (?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET text = excluded.text",
        (str(note_id), video_id, note.position_s, note.text, int(time.time() * 1000)),
    )


@router.delete("/videos/{video_id}/notes/{note_id}", status_code=204)
def delete_note(video_id: VideoId, note_id: UUID, db: Db) -> None:
    db.execute("DELETE FROM note WHERE id = ? AND video_id = ?", (str(note_id), video_id))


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


@router.get("/videos/{video_id}/transcript")
def get_transcript(video_id: VideoId, db: Db) -> list[dict]:
    return _transcript(db, video_id)


@router.post("/videos/{video_id}/summary")
def post_summary(video_id: VideoId, body: SummaryRequest, db: Db) -> dict:
    segments = _transcript(db, video_id)
    try:
        summary = llm.summarize(body.title, segments, body.model)
    except llm.LlmError as error:
        raise HTTPException(502, str(error)) from error
    save_video(db, video_id, body.title, body.channel, body.duration_s)
    db.execute(
        "INSERT OR REPLACE INTO summary VALUES (?, ?, ?, ?)",
        (video_id, body.model, summary.model_dump_json(), int(time.time() * 1000)),
    )
    return {"model": body.model, **summary.model_dump()}
