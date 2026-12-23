import json
from uuid import uuid4

import httpx
import pytest

from app import llm, youtube
from app.db import MARKED

A, B, C = "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"
SEGMENTS = [{"start": 0, "text": "bonjour"}, {"start": 40, "text": "au revoir"}]


def view(video_id=A, **values):
    return {
        "id": str(uuid4()),
        "video_id": video_id,
        "title": "Titre",
        "channel": "Chaîne",
        "duration_s": 600,
        "started_at": 1_766_500_000_000,
        "watched_ms": 60_000,
        "max_position_ms": 60_000,
    } | values


@pytest.mark.parametrize("header", [None, "Bearer wrong", "Bearer ", "Basic " + "t" * 40, "Bearer é"])
def test_api_refuses_without_the_token(client, header):
    headers = {"Authorization": header.encode()} if header else {}
    for method, path in [
        ("PUT", "/api/backups"),
        ("POST", "/api/views"),
        ("GET", f"/api/videos/{A}"),
        ("PUT", f"/api/videos/{A}/review"),
        ("PUT", f"/api/videos/{A}/notes/{uuid4()}"),
        ("DELETE", f"/api/videos/{A}/notes/{uuid4()}"),
        ("GET", f"/api/videos/{A}/transcript"),
        ("POST", f"/api/videos/{A}/summary"),
    ]:
        assert client.request(method, path, headers=headers).status_code == 401, path


def test_session_cookie_does_not_open_the_api(browser):
    del browser.headers["Authorization"]
    assert browser.get(f"/api/videos/{A}").status_code == 401


def test_backup_round_trip_and_import(browser):
    backup = {
        "watchHistory": [
            {"videoId": A, "title": "Vue", "uploader": "X", "duration": 600},
            {"videoId": B, "title": "Balayée", "uploader": "Y", "duration": 600},
            {"videoId": C, "title": "Entamée", "duration": 600},
            {"videoId": "../../etc", "title": "bad"},
        ],
        "watchPositions": [
            {"videoId": A, "position": 590_000},
            {"videoId": B, "position": MARKED},
            {"videoId": C, "position": 5_000},
        ],
        "preferences": [{"key": "é", "value": True}],
    }
    raw = json.dumps(backup, ensure_ascii=False).encode()
    response = browser.put("/api/backups", content=raw)
    assert response.status_code == 201
    assert browser.get(f"/backups/{response.json()['name']}.json").content == raw

    for state, title in [("seen", "Vue"), ("hidden", "Balayée"), ("started", "Entamée")]:
        page = browser.get("/history", params={"state": state}).text
        assert [t for t in ("Vue", "Balayée", "Entamée") if f"<strong>{t}</strong>" in page] == [title]


@pytest.mark.parametrize(
    "raw", [b"", b"{", b"[]", b"{}", b'{"watchHistory": [1]}', b'{"watchHistory": 3}', b"\xff"]
)
def test_bad_backups_are_refused_and_not_stored(browser, raw):
    assert browser.put("/api/backups", content=raw).status_code == 422
    assert "Aucune sauvegarde" in browser.get("/backups").text


def test_backup_names_cannot_escape_the_folder(browser):
    for name in ("..%2f..%2fbackend.db", "backend", "%2e%2e"):
        assert browser.get(f"/backups/{name}.json").status_code == 404


def test_sessions_grow_and_are_counted_once(browser):
    first = view()
    assert browser.post("/api/views", json=[first, view(B)]).status_code == 204
    browser.post("/api/views", json=[first | {"watched_ms": 595_000, "max_position_ms": 595_000}])
    browser.post("/api/views", json=[first])  # late duplicate, must not shrink
    page = browser.get(f"/video/{A}").text
    assert "9 min passées dessus" in page
    assert "Vue</span>" in page
    assert page.count("23 décembre 2025") == 1


def test_missing_metadata_does_not_erase_known_metadata(browser):
    browser.post("/api/views", json=[view()])
    browser.post("/api/views", json=[view(title=None, channel=None, duration_s=None)])
    assert "Titre" in browser.get(f"/video/{A}").text


def test_review_and_notes(app_client):
    url = f"/api/videos/{A}"
    assert app_client.get(url).json() == {"rating": None, "comment": "", "notes": [], "summary": None}
    assert app_client.put(f"{url}/review", json={"rating": 4, "comment": " bien "}).status_code == 204
    assert app_client.put(f"{url}/review", json={"rating": 6}).status_code == 422

    late, early = str(uuid4()), str(uuid4())
    app_client.put(f"{url}/notes/{late}", json={"position_s": 90, "text": "b"})
    app_client.put(f"{url}/notes/{early}", json={"position_s": 10, "text": "a"})
    app_client.put(f"{url}/notes/{early}", json={"position_s": 10, "text": "a2"})  # sent twice
    assert app_client.put(f"{url}/notes/{uuid4()}", json={"position_s": 1, "text": "  "}).status_code == 422
    video = app_client.get(url).json()
    assert (video["rating"], video["comment"]) == (4, "bien")
    assert [(n["position_s"], n["text"]) for n in video["notes"]] == [(10, "a2"), (90, "b")]

    app_client.delete(f"/api/videos/{B}/notes/{late}")  # another video: nothing happens
    assert len(app_client.get(url).json()["notes"]) == 2
    app_client.delete(f"{url}/notes/{late}")
    assert len(app_client.get(url).json()["notes"]) == 1
    app_client.put(f"{url}/review", json={"rating": None, "comment": ""})
    assert app_client.get(url).json()["rating"] is None


def test_transcript_is_cached(app_client, monkeypatch):
    calls = []
    monkeypatch.setattr(youtube, "fetch_transcript", lambda v: calls.append(v) or ("fr", SEGMENTS))
    assert app_client.get(f"/api/videos/{A}/transcript").json() == SEGMENTS
    assert app_client.get(f"/api/videos/{A}/transcript").json() == SEGMENTS
    assert calls == [A]


@pytest.mark.parametrize(("error", "status"), [(youtube.NoTranscript, 404), (youtube.TranscriptError, 503)])
def test_transcript_errors(app_client, monkeypatch, error, status):
    def fail(_):
        raise error("x")

    monkeypatch.setattr(youtube, "fetch_transcript", fail)
    assert app_client.get(f"/api/videos/{A}/transcript").status_code == status


def answer(monkeypatch, status=200, content=""):
    sent = []

    def post(url, **kwargs):
        sent.append(kwargs["json"])
        body = {"choices": [{"message": {"content": content}}]}
        return httpx.Response(status, json=body, request=httpx.Request("POST", url))

    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(youtube, "fetch_transcript", lambda _: ("fr", SEGMENTS))
    return sent


def test_summary_is_stored_and_replaced(app_client, monkeypatch):
    content = {"summary": "S", "points": [{"start": 40, "text": "P"}, {"start": 9999, "text": "hors vidéo"}]}
    sent = answer(monkeypatch, content=json.dumps(content))
    url = f"/api/videos/{A}"
    result = app_client.post(f"{url}/summary", json={}).json()
    assert result == {"model": llm.DEFAULT_MODEL, "summary": "S", "points": [{"start": 40, "text": "P"}]}
    app_client.post(f"{url}/summary", json={"model": "other/model"})
    assert [s["model"] for s in sent] == [llm.DEFAULT_MODEL, "other/model"]
    assert app_client.get(url).json()["summary"]["model"] == "other/model"


@pytest.mark.parametrize(
    ("status", "content", "message"),
    [
        (401, "", "clé"),
        (402, "", "crédit"),
        (500, "", "500"),
        (200, "bla", "illisible"),
        (200, None, "illisible"),
    ],
)
def test_summary_errors_are_explained(app_client, monkeypatch, status, content, message):
    answer(monkeypatch, status, content)
    response = app_client.post(f"/api/videos/{A}/summary", json={})
    assert response.status_code == 502
    assert message in response.json()["detail"]
    assert app_client.get(f"/api/videos/{A}").json()["summary"] is None


def test_summary_without_key(app_client, monkeypatch):
    monkeypatch.setattr(youtube, "fetch_transcript", lambda _: ("fr", SEGMENTS))
    assert "absente" in app_client.post(f"/api/videos/{A}/summary", json={}).json()["detail"]


def test_captions_are_merged():
    captions = [{"start": s, "text": str(s)} for s in (0, 10, 29, 30, 45, 100)]
    assert youtube.merge(captions) == [
        {"start": 0, "text": "0 10 29"},
        {"start": 30, "text": "30 45"},
        {"start": 100, "text": "100"},
    ]
