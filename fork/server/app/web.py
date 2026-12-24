"""Read-only web pages."""

import json
from datetime import date, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from . import auth, backups, stats
from .api import Db, VideoId, read_chapters, read_comments, read_summary, read_transcript

MONTHS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]
MONTHS_SHORT = ["janv", "févr", "mars", "avr", "mai", "juin", "juil", "août", "sept", "oct", "nov", "déc"]
DAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

public = APIRouter(include_in_schema=False)
router = APIRouter(include_in_schema=False, dependencies=[Depends(auth.require_browser)])
templates = Jinja2Templates(Path(__file__).parent / "templates")


def duration(millis: int) -> str:
    minutes = millis // 60_000
    if minutes == 0:
        return f"{millis // 1000} s"
    return f"{minutes // 60} h {minutes % 60:02} min" if minutes >= 60 else f"{minutes} min"


def clock(seconds: int) -> str:
    hours, minutes, seconds = seconds // 3600, seconds // 60 % 60, seconds % 60
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def long_date(day: date) -> str:
    return f"{DAYS[day.weekday()]} {day.day} {MONTHS[day.month - 1]} {day.year}"


templates.env.filters |= {
    "duration": duration,
    "clock": clock,
    "long_date": long_date,
    "local_day": stats.local_day,
    "month": lambda day: MONTHS_SHORT[day.month - 1],
}
templates.env.globals |= {
    "RATINGS": stats.RATINGS,
    "RATING_NAMES": stats.RATING_NAMES,
    "STATES": stats.STATES,
    "SORTS": stats.CHANNEL_SORTS,
}


@public.get("/login")
def login_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "login.html")


@public.post("/login")
def login(request: Request, token: Annotated[str, Form(max_length=500)]) -> Response:
    if not auth.is_token(token.strip()):
        return templates.TemplateResponse(request, "login.html", {"error": True}, status_code=401)
    response = RedirectResponse("/", 303)
    # Lax: only GET pages without side effects, and links from other apps must open the page
    response.set_cookie(
        auth.COOKIE, auth.new_session(), max_age=auth.MAX_AGE, httponly=True, secure=True, samesite="lax"
    )
    return response


@public.post("/logout")
def logout() -> Response:
    response = RedirectResponse("/login", 303)
    response.delete_cookie(auth.COOKIE)
    return response


@router.get("/")
def home(request: Request, db: Db) -> HTMLResponse:
    today = datetime.now(stats.zone()).date()
    return templates.TemplateResponse(request, "home.html", stats.overview(db, today))


@router.get("/history")
def history(
    request: Request,
    db: Db,
    q: str = "",
    state: str = "",
    only: str = "",
    channel: str = "",
    day: str = "",
    page: int = 1,
) -> HTMLResponse:
    try:
        chosen_day = date.fromisoformat(day) if day else None
    except ValueError:
        chosen_day = None
    if chosen_day and not 2000 <= chosen_day.year <= 2100:  # the limits of the calendar overflow
        chosen_day = None
    page = min(max(page, 1), 100_000)
    rows, more = stats.history(
        db, text=q.strip(), state=state, only=only, channel=channel, day=chosen_day, page=page
    )
    filters = {"q": q, "state": state, "only": only, "channel": channel}
    context = filters | {
        "rows": rows,
        "more": more,
        "page": page,
        "query": urlencode({k: v for k, v in (filters | {"day": day}).items() if v}),
        "day": chosen_day,
        "stats": next(iter(stats.channels(db, name=channel)), None) if channel else None,
        "avatar": backups.latest()["avatars"].get(channel) if channel else None,
    }
    return templates.TemplateResponse(request, "history.html", context)


@router.get("/channels")
def channels(
    request: Request, db: Db, q: str = "", sort: str = "videos", subscribed: bool = False, full: bool = False
) -> HTMLResponse:
    # the history only knows the names, so a renamed channel is not recognised
    backup = backups.latest()
    names = {item["name"] for item in backup["subscriptions"]}
    rows = [
        row
        for row in stats.channels(db, sort=sort, text=q.strip())
        if not subscribed or row["channel"] in names
    ]
    context = {
        "rows": rows if full else rows[:40],
        "total": len(rows),
        "query": urlencode({"q": q, "sort": sort, "subscribed": int(subscribed), "full": 1}),
        "names": names,
        "avatars": backup["avatars"],
        "q": q,
        "sort": sort,
        "subscribed": subscribed,
    }
    return templates.TemplateResponse(request, "channels.html", context)


@router.get("/video/{video_id}")
def video_page(
    request: Request, video_id: VideoId, db: Db, t: Annotated[int | None, Query(ge=0, lt=10**6)] = None
) -> HTMLResponse:
    """With `t`, the player is loaded and starts there. Without it, nothing is asked to YouTube's player."""
    video = stats.video(db, video_id)
    if video is None:
        raise HTTPException(404)
    context = {
        "video": video,
        "views": db.execute(
            "SELECT started_at, watched_ms FROM view WHERE video_id = ? ORDER BY started_at DESC", (video_id,)
        ).fetchall(),
        "comments": read_comments(db, video_id),
        "summary": read_summary(db, video_id),
        "chapters": read_chapters(db, video_id),
        "transcript": read_transcript(db, video_id),
        "start": t,
    }
    return templates.TemplateResponse(request, "video.html", context)


@router.get("/backups")
def backup_list(request: Request) -> HTMLResponse:
    files = [f | {"date": f["date"].astimezone(stats.zone())} for f in backups.list_all()]
    return templates.TemplateResponse(request, "backups.html", {"files": files})


@router.get("/backups/{name}.json")
def backup_file(name: str) -> Response:
    content = backups.load(name)
    if content is None:
        raise HTTPException(404)
    headers = {"Content-Disposition": f'attachment; filename="libretube-backup-{name}.json"'}
    return Response(content, media_type="application/json", headers=headers)


@router.get("/backups/{name}")
def backup_page(request: Request, name: str, db: Db) -> HTMLResponse:
    content = backups.load(name)
    if content is None:
        raise HTTPException(404)
    context = backups.describe(json.loads(content)) | {
        "name": name,
        "date": backups.date_of(name).astimezone(stats.zone()),
        "watched": {row["channel"]: row for row in stats.channels(db)},
    }
    return templates.TemplateResponse(request, "backup.html", context)
