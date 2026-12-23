"""Backup files, and import of the watch history they contain."""

import gzip
import json
import os
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from .db import data_dir, save_video

NAME = re.compile(r"\d{8}T\d{12}Z")
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


def folder() -> Path:
    return data_dir() / "backups"


def save(raw: bytes) -> str:
    """Write the backup atomically: a crash never leaves a truncated file under a valid name."""
    # shortcut: backups are never deleted (about 100 KB a day), add a retention if the disk fills up
    name = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    tmp = folder() / f"{name}.tmp"
    with tmp.open("wb") as file:
        file.write(gzip.compress(raw))
        file.flush()
        os.fsync(file.fileno())
    tmp.rename(folder() / f"{name}.json.gz")
    return name


def list_all() -> list[dict]:
    files = sorted(folder().glob("*.json.gz"), reverse=True)
    return [
        {
            "name": (name := file.name.removesuffix(".json.gz")),
            "date": datetime.strptime(name, "%Y%m%dT%H%M%S%fZ").replace(tzinfo=UTC),
            "size": file.stat().st_size,
        }
        for file in files
    ]


def load(name: str) -> bytes | None:
    path = folder() / f"{name}.json.gz"
    if not NAME.fullmatch(name) or not path.is_file():
        return None
    return gzip.decompress(path.read_bytes())


def parse(raw: bytes) -> dict | None:
    """Return the backup, or None if this is not a LibreTube backup."""
    try:
        backup = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(backup, dict):
        return None
    for key in ("watchHistory", "watchPositions"):
        items = backup.get(key) or []
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            return None
    # an app without any data still has preferences
    return backup if backup.get("preferences") or backup.get("watchHistory") else None


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and 0 <= value < 2**63 else None


def import_history(conn: sqlite3.Connection, backup: dict) -> None:
    """Add videos and positions. Nothing is deleted: the server keeps what the app has forgotten."""
    for item in backup.get("watchHistory") or []:
        video_id = _text(item.get("videoId")) or ""
        if VIDEO_ID.fullmatch(video_id):
            save_video(
                conn,
                video_id,
                _text(item.get("title")),
                _text(item.get("uploader")),
                _int(item.get("duration")),
            )
            # a position, even 0, tells videos of the history from those that were only opened or rated
            conn.execute("UPDATE video SET position_ms = COALESCE(position_ms, 0) WHERE id = ?", (video_id,))
    conn.executemany(
        "UPDATE video SET position_ms = ? WHERE id = ?",
        [
            (_int(item.get("position")) or 0, _text(item.get("videoId")))
            for item in backup.get("watchPositions") or []
        ],
    )
