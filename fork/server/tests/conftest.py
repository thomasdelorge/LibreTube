import pytest
from fastapi.testclient import TestClient

TOKEN = "t" * 40


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("APP_TOKEN", TOKEN)
    monkeypatch.setenv("TZ", "Europe/Paris")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    from app import youtube
    from app.main import app

    monkeypatch.setattr(youtube, "fetch_chapters", lambda _: [])

    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        yield client


@pytest.fixture
def app_client(client):
    client.headers["Authorization"] = f"Bearer {TOKEN}"
    return client


@pytest.fixture
def browser(app_client):
    """Both the app and a logged in browser."""
    assert app_client.post("/login", data={"token": TOKEN}).status_code == 303
    return app_client
