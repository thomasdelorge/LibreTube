"""One secret token: Bearer for the app, exchanged for a signed cookie in the browser."""

import hashlib
import hmac
import os
import time

from fastapi import HTTPException, Request

COOKIE = "session"
MAX_AGE = 90 * 24 * 3600


def token() -> str:
    value = os.environ.get("APP_TOKEN", "")
    if len(value) < 32:
        raise RuntimeError("APP_TOKEN must have at least 32 characters")
    return value


def is_token(candidate: str) -> bool:
    # shortcut: no rate limit, a random token of 32+ characters can't be guessed
    return hmac.compare_digest(candidate.encode(), token().encode())


def _sign(expires: str) -> str:
    return hmac.new(token().encode(), f"session:{expires}".encode(), hashlib.sha256).hexdigest()


def new_session() -> str:
    expires = str(int(time.time()) + MAX_AGE)
    return f"{expires}.{_sign(expires)}"


def is_session(cookie: str) -> bool:
    expires, _, signature = cookie.partition(".")
    if not hmac.compare_digest(signature.encode(), _sign(expires).encode()):
        return False
    return int(expires) > time.time()


def require_app(request: Request) -> None:
    scheme, _, value = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not is_token(value):
        raise HTTPException(401, "jeton refusé")


class LoginRequired(Exception):
    pass


def require_browser(request: Request) -> None:
    if not is_session(request.cookies.get(COOKIE, "")):
        raise LoginRequired
