import sqlite3
from datetime import date, timedelta

import pytest

from app import auth, stats
from app.db import SCHEMA, save_video
from tests.test_api import A, B, view

PAGES = ["/", "/history", f"/video/{A}", "/backups", "/backups/20260101T000000000000Z.json"]


@pytest.mark.parametrize("path", PAGES)
def test_pages_need_a_login(client, path):
    for cookie in (None, "x", "9999999999.bad", "é", ".", f"1.{auth._sign('1')}"):
        headers = {"Cookie": f"session={cookie}".encode()} if cookie else {}
        response = client.get(path, headers=headers)
        assert (response.status_code, response.headers["location"]) == (303, "/login")


def test_login(client):
    assert client.post("/login", data={"token": "wrong"}).status_code == 401
    response = client.post("/login", data={"token": "t" * 40})
    assert response.status_code == 303
    cookie = response.headers["set-cookie"]
    assert "t" * 40 not in cookie
    assert all(flag in cookie for flag in ("HttpOnly", "Secure", "SameSite=lax"))
    assert client.get("/").status_code == 200
    client.post("/logout")
    assert client.get("/").status_code == 303


def test_empty_pages(browser):
    for path in ("/", "/history", "/backups"):
        assert browser.get(path).status_code == 200
    assert browser.get(f"/video/{A}").status_code == 404


def test_content_is_escaped(browser):
    evil = "<script>alert(1)</script>"
    browser.post("/api/views", json=[view(title=evil, channel=evil)])
    browser.put(f"/api/videos/{A}/review", json={"rating": 1, "comment": evil})
    for path in ("/", "/history", f"/video/{A}"):
        response = browser.get(path)
        assert evil not in response.text
        assert "script-src" not in response.headers["content-security-policy"]


def test_history_filters(browser):
    browser.post("/api/views", json=[view(title="100% vrai"), view(B, title="autre")])
    browser.put(
        f"/api/videos/{A}/notes/6f1c0f2e-7f0a-4c39-9d6e-0d7f3a1b2c3d", json={"position_s": 1, "text": "n"}
    )
    for params, found in [
        ({"q": "100%"}, (True, False)),
        ({"q": "%"}, (True, False)),
        ({"only": "notes"}, (True, False)),
        ({"only": "rated"}, (False, False)),
        ({"day": "2025-12-23"}, (True, True)),
        ({"day": "2025-12-22"}, (False, False)),
        ({"day": "nope", "state": "nope", "page": "0"}, (True, True)),
        ({"day": "9999-12-31"}, (True, True)),
        ({"day": "0001-01-01"}, (True, True)),
    ]:
        page = browser.get("/history", params=params).text
        assert ("100% vrai" in page, "autre" in page) == found, params


@pytest.fixture
def conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.executemany("INSERT INTO video (id, channel) VALUES (?, 'c')", [(A,), (B,)])
    return conn


def add_view(conn, video_id, millis, watched_ms=60_000):
    number = conn.execute("SELECT COUNT(*) FROM view").fetchone()[0]
    conn.execute("INSERT INTO view VALUES (?, ?, ?, ?, 0)", (str(number), video_id, millis, watched_ms))


def test_overview(conn):
    today = date(2026, 3, 30)  # Monday, the day after the clock change
    noon = stats._start_of(today) + 12 * 3_600_000
    day = 86_400_000
    add_view(conn, A, noon)
    add_view(conn, A, noon)
    add_view(conn, B, noon)
    add_view(conn, A, noon - day)
    add_view(conn, A, noon - 2 * day)
    add_view(conn, A, noon - 4 * day)
    result = stats.overview(conn, today)
    assert (result["week_count"], result["week_ms"]) == (2, 180_000)
    assert (result["total_count"], result["total_ms"]) == (2, 360_000)
    assert result["streak"] == 3
    assert len(result["weeks"]) == 53
    assert result["weeks"][-1][0]["count"] == 2
    assert result["weeks"][-1][0]["level"] > result["weeks"][-2][-1]["level"] > 0
    assert stats.overview(conn, today + timedelta(days=1))["streak"] == 3
    assert stats.overview(conn, today + timedelta(days=2))["streak"] == 0


def test_day_boundaries_are_local(conn):
    # 2026-06-30 22:30 UTC is already July 1st in Paris
    assert stats.local_day(1_782_858_600_000) == date(2026, 7, 1)
    assert stats._start_of(date(2026, 7, 1)) == 1_782_856_800_000


def test_unplayed_and_live_videos(conn):
    save_video(conn, A, "note")
    conn.execute("INSERT INTO review VALUES (?, 4, '', 0)", (A,))
    save_video(conn, B, "transcript only")
    rows, _ = stats.history(conn)
    assert [(row["id"], row["state"]) for row in rows] == [(A, "unplayed")]

    save_video(conn, B, "live", duration_s=0)
    add_view(conn, B, 1_000)
    assert stats.video(conn, B)["state"] == "started"
