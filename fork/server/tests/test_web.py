import json
import sqlite3
from datetime import date, timedelta
from urllib.parse import quote

import pytest

from app import auth, db, stats
from app.db import MARKED, SCHEMA, save_video
from tests.test_api import A, B, C, view

COMMENT = "6f1c0f2e-7f0a-4c39-9d6e-0d7f3a1b2c3d"
BACKUP = "/backups/20260101T000000000000Z"
PAGES = ["/", "/history", "/channels", f"/video/{A}", "/backups", BACKUP, f"{BACKUP}.json"]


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
    for path in ("/", "/history", "/channels", "/backups"):
        assert browser.get(path).status_code == 200
    for path in (f"/video/{A}", BACKUP, "/backups/..%2fx"):
        assert browser.get(path).status_code == 404


def test_content_is_escaped(browser):
    evil = "<script>alert(1)</script>"
    browser.post("/api/views", json=[view(title=evil, channel=evil)])
    browser.put(
        f"/api/videos/{A}/comments/{COMMENT}", json={"position_s": None, "text": evil, "created_at": 1}
    )
    for path in ("/", "/history", "/channels", f"/history?channel={quote(evil)}", f"/video/{A}"):
        response = browser.get(path)
        assert evil not in response.text
        assert "script-src" not in response.headers["content-security-policy"]


def test_history_filters(browser):
    browser.post("/api/views", json=[view(title="100% vrai"), view(B, title="autre")])
    browser.put(f"/api/videos/{A}/comments/{COMMENT}", json={"position_s": 1, "text": "n", "created_at": 1})
    for params, found in [
        ({"q": "100%"}, (True, False)),
        ({"q": "%"}, (True, False)),
        ({"only": "comments"}, (True, False)),
        ({"channel": "Chaîne"}, (True, True)),
        ({"channel": "Cha"}, (False, False)),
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
    conn.execute("INSERT INTO review VALUES (?, 4, 0)", (A,))
    save_video(conn, B, "transcript only")
    rows, _ = stats.history(conn)
    assert [(row["id"], row["state"]) for row in rows] == [(A, "unplayed")]

    save_video(conn, B, "live", duration_s=0)
    add_view(conn, B, 1_000)
    assert stats.video(conn, B)["state"] == "started"


def test_progress_and_channel_stats(conn):
    conn.execute("UPDATE video SET duration_s = 1000")
    conn.execute("UPDATE video SET position_ms = 250000 WHERE id = ?", (A,))
    conn.execute("UPDATE video SET position_ms = ? WHERE id = ?", (MARKED, B))
    save_video(conn, C, "vue", "c", 1000)
    conn.execute("INSERT INTO view VALUES ('v', ?, 1000, 30000, 990000)", (C,))
    conn.execute("INSERT INTO review VALUES (?, 4, 0)", (C,))
    save_video(conn, "ddddddddddd", "transcript only", "c", 1000)
    progress = {row["id"]: (row["state"], row["progress"]) for row in stats.history(conn)[0]}
    assert progress == {A: ("started", 25), B: ("hidden", 0), C: ("seen", 99)}

    row = stats.channels(conn, sort="seen")[0]
    assert [row[key] for key in ("videos", "seen", "started", "hidden")] == [3, 1, 1, 1]
    assert (row["watched_ms"], row["played_ms"], row["rating"]) == (30_000, 1_240_000, 4)
    conn.execute("DELETE FROM review")
    conn.execute("DELETE FROM view")
    assert stats.channels(conn)[0]["videos"] == 2
    assert stats.channels(conn, sort="seen") == []  # too few videos for a share


def test_player_is_loaded_on_demand(browser):
    browser.post("/api/views", json=[view()])
    assert "<iframe" not in browser.get(f"/video/{A}").text
    assert f"youtube-nocookie.com/embed/{A}?start=90&" in browser.get(f"/video/{A}?t=90").text
    assert browser.get(f"/video/{A}?t=x").status_code == 422


def test_backup_page_lists_its_content(browser):
    channel = "UC" + "a" * 22
    backup = {
        "watchHistory": [
            {
                "videoId": A,
                "title": "Vue",
                "uploader": "Suivie",
                "uploaderAvatar": "https://yt3.ggpht.com/a",
                "duration": 600,
            }
        ],
        "watchPositions": [{"videoId": A, "position": 590_000}],
        "subscriptions": [
            {"channelId": channel, "name": "Suivie", "url": "javascript:alert(1)", "avatar": None},
            {"channelId": "javascript:alert(1)", "name": "Mauvaise"},
            3,
        ],
        "groups": [{"groupName": "Mon groupe", "channels": [channel, 4]}, {"channels": None}],
        "localPlaylists": [
            {
                "playlist": {"name": "À voir"},
                "videos": [{"videoId": B, "title": "Plus tard"}, {"videoId": "x"}],
            },
            {"playlist": 3, "videos": 4},
        ],
        "preferences": [
            {"key": "auth_token", "value": "SECRET"},
            {"key": "sb_user_id", "value": "SECRET"},
            {"key": "theme", "value": "dark"},
            {"key": 1},
        ],
        "searchHistory": [{"query": "chats"}],
    }
    name = browser.put("/api/backups", content=json.dumps(backup)).json()["name"]
    page = browser.get(f"/backups/{name}").text
    for text in ("Suivie", "Mon groupe", "À voir", "Plus tard", "auth_token", "dark", "chats", "100 % vues"):
        assert text in page, text
    for text in ("javascript:", "SECRET", "Mauvaise"):
        assert text not in page, text
    page = browser.get("/channels?subscribed=1").text
    assert ">Abonné<" in page
    assert 'src="https://yt3.ggpht.com/a"' in page


def test_first_version_notes_become_comments(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    old = sqlite3.connect(tmp_path / "backend.db")
    old.executescript(f"""
        CREATE TABLE video (seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, title TEXT, channel TEXT,
            duration_s INTEGER, position_ms INTEGER);
        CREATE TABLE review (video_id TEXT PRIMARY KEY REFERENCES video(id), rating INTEGER, comment TEXT NOT NULL,
            updated_at INTEGER NOT NULL);
        CREATE TABLE note (id TEXT PRIMARY KEY, video_id TEXT NOT NULL REFERENCES video(id),
            position_s INTEGER NOT NULL, text TEXT NOT NULL, created_at INTEGER NOT NULL);
        INSERT INTO video (id) VALUES ('{A}'), ('{B}');
        INSERT INTO review VALUES ('{A}', 5, 'super', 7), ('{B}', NULL, 'sans note', 8);
        INSERT INTO note VALUES ('n', '{A}', 12, 'ici', 9);
    """)
    old.close()
    for _ in range(2):  # and nothing happens the second time
        db.init()
        conn = db.connect()
        rows = conn.execute("SELECT video_id, position_s, text, created_at FROM comment ORDER BY created_at")
        assert [tuple(row) for row in rows] == [
            (A, None, "super", 7),
            (B, None, "sans note", 8),
            (A, 12, "ici", 9),
        ]
        assert [tuple(row) for row in conn.execute("SELECT * FROM review")] == [(A, 5, 7)]
        conn.close()
