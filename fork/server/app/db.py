"""SQLite storage. One connection per request, WAL mode."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS video (
    seq INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    title TEXT,
    channel TEXT,
    duration_s INTEGER,
    position_ms INTEGER  -- from the backup, MARKED if marked as watched by hand
);
CREATE TABLE IF NOT EXISTS view (
    id TEXT PRIMARY KEY,
    video_id TEXT NOT NULL REFERENCES video(id),
    started_at INTEGER NOT NULL,
    watched_ms INTEGER NOT NULL,
    max_position_ms INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS view_video ON view(video_id);
CREATE INDEX IF NOT EXISTS view_started ON view(started_at);
CREATE TABLE IF NOT EXISTS review (
    video_id TEXT PRIMARY KEY REFERENCES video(id),
    rating INTEGER CHECK (rating BETWEEN 1 AND 5),
    comment TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS note (
    id TEXT PRIMARY KEY,
    video_id TEXT NOT NULL REFERENCES video(id),
    position_s INTEGER NOT NULL,
    text TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS note_video ON note(video_id);
CREATE TABLE IF NOT EXISTS transcript (
    video_id TEXT PRIMARY KEY REFERENCES video(id),
    language TEXT NOT NULL,
    segments TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS summary (
    video_id TEXT PRIMARY KEY REFERENCES video(id),
    model TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
"""

# Long.MAX_VALUE, the position the app stores for "mark as watched"
MARKED = 2**63 - 1


def data_dir() -> Path:
    return Path(os.environ["DATA_DIR"])


def connect() -> sqlite3.Connection:
    # FastAPI may open and use the connection in two different worker threads, never at the same time
    conn = sqlite3.connect(data_dir() / "backend.db", timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init() -> None:
    (data_dir() / "backups").mkdir(parents=True, exist_ok=True)
    with closing(connect()) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)


def get_db() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as conn, conn:
        yield conn


def save_video(
    conn: sqlite3.Connection,
    video_id: str,
    title: str | None = None,
    channel: str | None = None,
    duration_s: int | None = None,
) -> None:
    """Create the video or complete it. Known values are never replaced by missing ones."""
    conn.execute(
        """INSERT INTO video (id, title, channel, duration_s) VALUES (?, ?, ?, ?)
        ON CONFLICT (id) DO UPDATE SET
            title = COALESCE(excluded.title, title),
            channel = COALESCE(excluded.channel, channel),
            duration_s = COALESCE(excluded.duration_s, duration_s)""",
        (video_id, title or None, channel or None, duration_s),
    )
