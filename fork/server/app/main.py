from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import api, auth, db, web

CSP = "default-src 'none'; style-src 'self'; img-src 'self' https://i.ytimg.com https://yt3.ggpht.com https://yt3.googleusercontent.com; frame-src https://www.youtube-nocookie.com; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    auth.token()  # refuse to start without a strong token
    db.init()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def security_headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if not request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(auth.LoginRequired)
def to_login(_request: Request, _error: auth.LoginRequired) -> Response:
    return RedirectResponse("/login", 303)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


app.include_router(api.router)
app.include_router(web.public)
app.include_router(web.router)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"))
