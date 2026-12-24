"""Watch states, history and statistics for the web pages."""

import os
import sqlite3
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .db import MARKED

RATINGS = {1: "😡", 2: "😕", 3: "😐", 4: "🙂", 5: "🤩"}
RATING_NAMES = {1: "Nul", 2: "Bof", 3: "Moyen", 4: "Bien", 5: "Excellent"}
STATES = {"seen": "Vue", "started": "Commencée", "hidden": "Masquée", "unplayed": "Non lue"}
PAGE_SIZE = 50

# Same rule as the app: 75 % played and less than 60 s left. A live stream has no duration and is never finished.
_FINISHED = "duration_s > 0 AND duration_s - {p} / 1000 <= 60 AND {p} / 1000 >= 0.75 * duration_s"

VIDEOS = f"""
WITH total AS (
    SELECT video_id, SUM(watched_ms) AS watched_ms, MAX(max_position_ms) AS max_position_ms,
        MAX(started_at) AS last_view
    FROM view GROUP BY video_id
), entry AS (
    SELECT video.*, COALESCE(total.watched_ms, 0) AS watched_ms, total.last_view, review.rating,
        (SELECT COUNT(*) FROM comment WHERE comment.video_id = video.id) AS comments,
        CASE WHEN duration_s > 0 THEN MIN(100, MAX(
            COALESCE(total.max_position_ms, 0),
            CASE WHEN video.position_ms = {MARKED} THEN 0 ELSE COALESCE(video.position_ms, 0) END
        ) / 10 / duration_s) ELSE 0 END AS progress,
        EXISTS (SELECT 1 FROM summary WHERE summary.video_id = video.id) AS has_summary,
        CASE
            WHEN total.watched_ms > 0 THEN
                CASE WHEN {_FINISHED.format(p="total.max_position_ms")} THEN 'seen' ELSE 'started' END
            WHEN video.position_ms = {MARKED} THEN 'hidden'
            WHEN video.position_ms IS NULL AND total.last_view IS NULL THEN 'unplayed'
            WHEN {_FINISHED.format(p="video.position_ms")} THEN 'seen'
            ELSE 'started'
        END AS state
    FROM video LEFT JOIN total ON total.video_id = video.id LEFT JOIN review ON review.video_id = video.id
)
"""  # noqa: S608 - constants only


def zone() -> ZoneInfo:
    return ZoneInfo(os.environ.get("TZ") or "Europe/Paris")


def local_day(millis: int) -> date:
    return datetime.fromtimestamp(millis / 1000, zone()).date()


def _start_of(day: date) -> int:
    return int(datetime.combine(day, time(), zone()).timestamp() * 1000)


def history(
    db: sqlite3.Connection,
    *,
    text: str = "",
    state: str = "",
    only: str = "",
    channel: str = "",
    day: date | None = None,
    page: int = 1,
) -> tuple[list[sqlite3.Row], bool]:
    """Return one page of videos, last watched first and undated ones at the end, and whether there are more."""
    # a video that was only opened to read its transcript is not history
    where = ["(state != 'unplayed' OR rating IS NOT NULL OR comments > 0 OR has_summary)"]
    params = []
    if text:
        pattern = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(title LIKE ? ESCAPE '\\' OR channel LIKE ? ESCAPE '\\')")
        params += [pattern, pattern]
    if state in STATES:
        where.append("state = ?")
        params.append(state)
    if only == "rated":
        where.append("rating IS NOT NULL")
    elif only == "comments":
        where.append("comments > 0")
    elif only == "summary":
        where.append("has_summary")
    if channel:
        where.append("channel = ?")
        params.append(channel)
    if day:
        where.append(
            "EXISTS (SELECT 1 FROM view WHERE video_id = entry.id AND started_at >= ? AND started_at < ?)"
        )
        params += [_start_of(day), _start_of(day + timedelta(days=1))]
    rows = db.execute(
        f"{VIDEOS} SELECT * FROM entry WHERE {' AND '.join(where)} "  # noqa: S608 - fixed fragments, bound values
        "ORDER BY last_view IS NULL, last_view DESC, seq DESC LIMIT ? OFFSET ?",
        (*params, PAGE_SIZE + 1, (page - 1) * PAGE_SIZE),
    ).fetchall()
    return rows[:PAGE_SIZE], len(rows) > PAGE_SIZE


def video(db: sqlite3.Connection, video_id: str) -> sqlite3.Row | None:
    return db.execute(f"{VIDEOS} SELECT * FROM entry WHERE id = ?", (video_id,)).fetchone()  # noqa: S608


CHANNEL_SORTS = {
    "videos": ("Nombre de vidéos", "videos"),
    "time": ("Temps passé", "watched_ms"),
    "seen": ("Part de vues", "1.0 * seen / videos"),
    "hidden": ("Part de masquées", "1.0 * hidden / videos"),
    "rating": ("Avis moyen", "rating"),
    "recent": ("Dernière lecture", "last_view"),
}
MIN_VIDEOS = 3  # a share of one or two videos says nothing


def channels(
    db: sqlite3.Connection, *, sort: str = "videos", text: str = "", name: str | None = None
) -> list[sqlite3.Row]:
    column = CHANNEL_SORTS.get(sort, CHANNEL_SORTS["videos"])[1]
    where, params = ["channel IS NOT NULL", "state != 'unplayed'"], []
    if text:
        where.append("instr(lower(channel), lower(?)) > 0")
        params.append(text)
    if name is not None:
        where.append("channel = ?")
        params.append(name)
    having = f"HAVING videos >= {MIN_VIDEOS}" if sort in ("seen", "hidden") else ""
    return db.execute(
        f"""{VIDEOS} SELECT channel, COUNT(*) AS videos, SUM(state = 'seen') AS seen,
            SUM(state = 'started') AS started, SUM(state = 'hidden') AS hidden,
            SUM(watched_ms) AS watched_ms, AVG(rating) AS rating, COUNT(rating) AS rated,
            MAX(last_view) AS last_view,
            -- also covers videos from before the app measured time
            SUM(CASE WHEN duration_s > 0 THEN duration_s * progress * 10 ELSE 0 END) AS played_ms
        FROM entry WHERE {" AND ".join(where)} GROUP BY channel {having}
        ORDER BY {column} IS NULL, {column} DESC, videos DESC, channel""",  # noqa: S608 - fixed fragments, bound values
        params,
    ).fetchall()


def _streak(days: set[date], today: date) -> int:
    """Consecutive days with a video. Today not being watched yet doesn't break it."""
    day = today if today in days else today - timedelta(days=1)
    count = 0
    while day in days:
        count += 1
        day -= timedelta(days=1)
    return count


def _level(count: int, busiest: int) -> int:
    return 0 if count == 0 else 1 + min(3, 4 * (count - 1) // busiest)


def overview(db: sqlite3.Connection, today: date) -> dict:
    videos: dict[date, set[str]] = defaultdict(set)
    watched: dict[date, int] = defaultdict(int)
    for row in db.execute("SELECT video_id, started_at, watched_ms FROM view WHERE watched_ms > 0"):
        day = local_day(row["started_at"])
        videos[day].add(row["video_id"])
        watched[day] += row["watched_ms"]

    monday = today - timedelta(days=today.weekday())
    first = monday - timedelta(weeks=52)
    busiest = max((len(ids) for day, ids in videos.items() if day >= first), default=1)
    days = [first + timedelta(days=i) for i in range((today - first).days + 1)]
    cells = [
        {"day": d, "count": len(videos.get(d, ())), "watched_ms": watched.get(d, 0)}
        | {"level": _level(len(videos.get(d, ())), busiest)}
        for d in days
    ]
    week = [d for d in videos if monday <= d <= today]
    channels = db.execute(
        """SELECT channel, SUM(watched_ms) AS watched_ms, COUNT(DISTINCT video_id) AS count
        FROM view JOIN video ON video.id = view.video_id
        WHERE channel IS NOT NULL AND watched_ms > 0 GROUP BY channel ORDER BY 2 DESC LIMIT 8"""
    ).fetchall()
    ratings = dict(db.execute("SELECT rating, COUNT(*) FROM review WHERE rating IS NOT NULL GROUP BY rating"))
    return {
        "weeks": [cells[i : i + 7] for i in range(0, len(cells), 7)],
        "week_count": len(set().union(*(videos[d] for d in week))),
        "week_ms": sum(watched[d] for d in week),
        "total_count": len(set().union(*videos.values())),
        "total_ms": sum(watched.values()),
        "streak": _streak(set(videos), today),
        "channels": channels,
        "ratings": [(emoji, ratings.get(value, 0)) for value, emoji in sorted(RATINGS.items(), reverse=True)],
        "rating_max": max(ratings.values(), default=0),
    }
