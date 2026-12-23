"""Read-only web pages."""

import json
from datetime import date, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from . import auth, backups, stats
from .api import Db, VideoId, read_transcript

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
templates.env.globals |= {"RATINGS": stats.RATINGS, "STATES": stats.STATES}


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
    request: Request, db: Db, q: str = "", state: str = "", only: str = "", day: str = "", page: int = 1
) -> HTMLResponse:
    try:
        chosen_day = date.fromisoformat(day) if day else None
    except ValueError:
        chosen_day = None
    if chosen_day and not 2000 <= chosen_day.year <= 2100:  # the limits of the calendar overflow
        chosen_day = None
    page = min(max(page, 1), 100_000)
    rows, more = stats.history(db, text=q.strip(), state=state, only=only, day=chosen_day, page=page)
    query = urlencode({k: v for k, v in {"q": q, "state": state, "only": only, "day": day}.items() if v})
    context = {"rows": rows, "more": more, "page": page, "query": query, "day": chosen_day}
    return templates.TemplateResponse(
        request, "history.html", context | {"q": q, "state": state, "only": only}
    )


@router.get("/video/{video_id}")
def video_page(request: Request, video_id: VideoId, db: Db) -> HTMLResponse:
    video = stats.video(db, video_id)
    if video is None:
        raise HTTPException(404)
    summary = db.execute("SELECT model, content FROM summary WHERE video_id = ?", (video_id,)).fetchone()
    context = {
        "video": video,
        "views": db.execute(
            "SELECT started_at, watched_ms FROM view WHERE video_id = ? ORDER BY started_at DESC", (video_id,)
        ).fetchall(),
        "notes": db.execute(
            "SELECT position_s, text FROM note WHERE video_id = ? ORDER BY position_s, created_at",
            (video_id,),
        ).fetchall(),
        "summary": summary and {"model": summary["model"], **json.loads(summary["content"])},
        "transcript": read_transcript(db, video_id),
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
