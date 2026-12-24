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
        ("PUT", f"/api/videos/{A}/rating"),
        ("PUT", f"/api/videos/{A}/comments/{uuid4()}"),
        ("DELETE", f"/api/videos/{A}/comments/{uuid4()}"),
        ("GET", f"/api/videos/{A}/chapters"),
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


def test_rating_and_comments(app_client):
    url = f"/api/videos/{A}"
    assert app_client.get(url).json() == {"rating": None, "comments": [], "summary": None}
    assert app_client.put(f"{url}/rating", json={"rating": 4}).status_code == 204
    assert app_client.put(f"{url}/rating", json={"rating": 6}).status_code == 422
    assert app_client.put(f"{url}/rating", json={}).status_code == 422

    def put(comment_id, position, text):
        body = {"position_s": position, "text": text, "created_at": 5}
        return app_client.put(f"{url}/comments/{comment_id}", json=body).status_code

    late, early, general = str(uuid4()), str(uuid4()), str(uuid4())
    assert put(late, 90, " b ") == 204
    assert put(early, 10, "a") == 204
    assert put(early, 10, "a2") == 204  # sent twice
    assert put(general, None, "c") == 204
    assert put(uuid4(), 1, "  ") == 422
    video = app_client.get(url).json()
    assert video["rating"] == 4
    assert [(c["position_s"], c["text"]) for c in video["comments"]] == [(None, "c"), (10, "a2"), (90, "b")]

    app_client.delete(f"/api/videos/{B}/comments/{late}")  # another video: nothing happens
    assert len(app_client.get(url).json()["comments"]) == 3
    app_client.delete(f"{url}/comments/{late}")
    assert len(app_client.get(url).json()["comments"]) == 2
    app_client.put(f"{url}/rating", json={"rating": None})
    assert app_client.get(url).json()["rating"] is None


def test_chapters_are_cached_but_failures_are_not(app_client, monkeypatch):
    chapters = [{"start": 0, "title": "Intro"}]
    answers = [youtube.ChaptersError("x"), chapters]
    calls = []

    def fetch(video_id):
        calls.append(video_id)
        result = answers.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(youtube, "fetch_chapters", fetch)
    url = f"/api/videos/{A}/chapters"
    assert [app_client.get(url).json() for _ in range(3)] == [[], chapters, chapters]
    assert len(calls) == 2


def test_chapters_are_read_from_the_page():
    def marker(title, start):
        return {
            "macroMarkersListItemRenderer": {
                "title": {"simpleText": title},
                "onTap": {"watchEndpoint": {"startTimeSeconds": start}},
            }
        }

    data = json.dumps({"a": [marker("Intro; </b>", 0), marker("Suite", 65)], "b": marker("Suite", 65)})
    page = f"<script>var ytInitialData = {data};</script>"
    assert youtube.parse_chapters(page) == [
        {"start": 0, "title": "Intro; </b>"},
        {"start": 65, "title": "Suite"},
    ]
    with pytest.raises(youtube.ChaptersError):
        youtube.parse_chapters("<html>consent</html>")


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
    point = {"start": 40, "title": "T", "text": "P"}
    content = {
        "summary": "S",
        "points": [point, point | {"start": 9999}],  # the second one is after the end
        "arguments": ["a"],
        "facts": [],
        "conclusion": "C",
    }
    sent = answer(monkeypatch, content=json.dumps(content))
    monkeypatch.setattr(youtube, "fetch_chapters", lambda _: [{"start": 0, "title": "Mon chapitre"}])
    url = f"/api/videos/{A}"
    result = app_client.post(f"{url}/summary", json={}).json()
    assert result == content | {"model": llm.DEFAULT_MODEL, "points": [point]}
    assert "Mon chapitre" in json.dumps(sent[0], ensure_ascii=False)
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
