import os

import pytest

from pathfinder import create_app
from pathfinder.models import db

CODE = "abcDEF123_-xyz"


class Browser:
    """A test client that sends what the web app sends."""

    def __init__(self, app):
        self.http = app.test_client()

    def __getattr__(self, method):
        def send(path, json=None, **kwargs):
            headers = {"X-PathFinder": "1", **kwargs.pop("headers", {})}
            return getattr(self.http, method)(f"/api{path}", json=json, headers=headers, **kwargs)

        return send


@pytest.fixture
def app(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "x" * 40,
            "PUBLIC_URL": "http://localhost:5173",
            "SQLALCHEMY_DATABASE_URI": os.environ.get("TEST_DATABASE_URL", f"sqlite:///{(tmp_path / 'test.db').as_posix()}"),
            "GITHUB_CLIENT_ID": "id",
            "GITHUB_CLIENT_SECRET": "secret",
            "WEB_DIST": str(tmp_path),
        }
    )
    with app.app_context():
        db.create_all()
    # No context stays open here: as on a real server, every request gets its own.
    yield app
    with app.app_context():
        db.drop_all()
        db.engine.dispose()


@pytest.fixture
def browser(app):
    return lambda: Browser(app)


@pytest.fixture
def person(browser, monkeypatch):
    """Signs someone in through the whole GitHub flow, with GitHub's side played by the test."""
    from urllib.parse import parse_qs, urlsplit

    from pathfinder import auth

    def make(number: int, name: str):
        client = browser()
        state = parse_qs(urlsplit(client.get("/auth/github").location).query)["state"][0]
        monkeypatch.setattr(
            auth, "ask_github", lambda url, form=None, token=None: {"id": number, "login": name} if token else {"access_token": "t"}
        )
        assert client.get(f"/auth/callback?code=c&state={state}").location.endswith("signin=done")
        return client

    return make
