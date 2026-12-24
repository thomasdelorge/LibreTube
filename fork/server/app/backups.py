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


def date_of(name: str) -> datetime:
    return datetime.strptime(name, "%Y%m%dT%H%M%S%fZ").replace(tzinfo=UTC)


def list_all() -> list[dict]:
    files = sorted(folder().glob("*.json.gz"), reverse=True)
    return [
        {
            "name": (name := file.name.removesuffix(".json.gz")),
            "date": date_of(name),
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


SECRET = re.compile(r"token|password|secret|auth|cookie|user_id", re.IGNORECASE)
CHANNEL_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")


def _dicts(value: object) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _strings(value: object) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def latest() -> dict:
    """The content of the last backup, or nothing."""
    names = sorted(file.name.removesuffix(".json.gz") for file in folder().glob("*.json.gz"))
    return describe(json.loads(load(names[-1]) or b"{}")) if names else describe({})


def describe(backup: dict) -> dict:
    """What a backup holds, ready to show. Its content comes from the app and is not trusted."""
    groups = [
        {"name": _text(group.get("groupName")) or "Sans nom", "ids": set(_strings(group.get("channels")))}
        for group in _dicts(backup.get("groups"))
    ]
    subscriptions = []
    for item in _dicts(backup.get("subscriptions")):
        channel_id = (_text(item.get("channelId")) or _text(item.get("url")) or "").rpartition("/")[2]
        if CHANNEL_ID.fullmatch(channel_id):
            subscriptions.append(
                {
                    "id": channel_id,
                    "name": _text(item.get("name")) or channel_id,
                    "avatar": _text(item.get("avatar")),
                    "groups": [group["name"] for group in groups if channel_id in group["ids"]],
                }
            )
    playlists = []
    for item in _dicts(backup.get("localPlaylists")):
        details = item.get("playlist")
        name = _text(details.get("name")) if isinstance(details, dict) else None
        videos = [
            {
                "id": video_id,
                "title": _text(video.get("title")) or video_id,
                "channel": _text(video.get("uploader")),
            }
            for video in _dicts(item.get("videos"))
            if VIDEO_ID.fullmatch(video_id := _text(video.get("videoId")) or "")
        ]
        playlists.append({"name": name or "Sans nom", "videos": videos})
    preferences = sorted(
        (key, "masqué" if SECRET.search(key) else str(item.get("value")))
        for item in _dicts(backup.get("preferences"))
        if (key := _text(item.get("key")))
    )
    searches = [query for item in _dicts(backup.get("searchHistory")) if (query := _text(item.get("query")))]
    avatars = {
        item.get(name): avatar
        for key, name, field in (
            ("watchHistory", "uploader", "uploaderAvatar"),
            ("subscriptions", "name", "avatar"),
        )
        for item in _dicts(backup.get(key))
        if _text(item.get(name)) and (avatar := _text(item.get(field)))
    }
    return {
        "avatars": avatars,
        "subscriptions": sorted(subscriptions, key=lambda item: item["name"].casefold()),
        "groups": [{"name": group["name"], "count": len(group["ids"])} for group in groups],
        "playlists": playlists,
        "preferences": preferences,
        "searches": searches,
        "history": len(_dicts(backup.get("watchHistory"))),
        "positions": len(_dicts(backup.get("watchPositions"))),
    }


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
