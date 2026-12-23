import base64
import hashlib
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

import pytest

from pathfinder import auth, create_app
from pathfinder.models import DailyEntry, Run, SavedMap, User, db

from .conftest import CODE

GOOD = {"SECRET_KEY": "x" * 40, "PUBLIC_URL": "https://example.com", "SQLALCHEMY_DATABASE_URI": "sqlite://"}


def begin(client):
    return {k: v[0] for k, v in parse_qs(urlsplit(client.get("/auth/github").location).query).items()}


def test_signing_in_and_out(person):
    ada = person(7, "ada")
    assert ada.get("/me").json["user"] == {"name": "ada"}
    assert ada.post("/auth/signout").status_code == 200
    assert ada.get("/me").json["user"] is None


def test_github_is_asked_for_nothing_extra_and_proof_matches(browser, monkeypatch):
    client = browser()
    query = begin(client)
    assert "scope" not in query
    assert query["redirect_uri"] == "http://localhost:5173/api/auth/callback"
    sent = []

    def github(url, form=None, token=None):
        sent.append(form)
        return {"id": 1, "login": "a"} if token else {"access_token": "t"}

    monkeypatch.setattr(auth, "ask_github", github)
    client.get(f"/auth/callback?code=c&state={query['state']}")
    digest = hashlib.sha256(sent[0]["code_verifier"].encode()).digest()
    assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == query["code_challenge"]


def test_a_renamed_github_account_keeps_its_data(person):
    person(7, "ada").post("/maps", {"name": "Home", "code": CODE})
    again = person(7, "ada-l")
    assert again.get("/me").json["user"]["name"] == "ada-l"
    assert len(again.get("/maps").json["maps"]) == 1


@pytest.mark.parametrize("query", ["code=c&state=wrong", "code=c", "state="])
def test_forged_callbacks_are_refused(browser, monkeypatch, query):
    client = browser()
    begin(client)
    monkeypatch.setattr(auth, "ask_github", lambda *a, **k: pytest.fail("GitHub should not be asked"))
    assert client.get(f"/auth/callback?{query}").location.endswith("signin=expired")
    assert client.get("/me").json["user"] is None


def test_a_state_works_once(browser, monkeypatch):
    client = browser()
    state = begin(client)["state"]
    monkeypatch.setattr(auth, "ask_github", lambda *a, **k: {})
    assert client.get(f"/auth/callback?code=c&state={state}").location.endswith("signin=failed")
    assert client.get(f"/auth/callback?code=c&state={state}").location.endswith("signin=expired")


def test_cancelling_and_github_being_down(browser, monkeypatch):
    client = browser()
    assert client.get(f"/auth/callback?error=access_denied&state={begin(client)['state']}").location.endswith("signin=cancelled")

    def down(*_args, **_kwargs):
        raise URLError("down")

    monkeypatch.setattr(auth, "ask_github", down)
    assert client.get(f"/auth/callback?code=c&state={begin(client)['state']}").location.endswith("signin=failed")


def test_other_sites_cannot_send_changes(person):
    ada = person(1, "ada")
    refused = ada.http.post("/api/maps", json={"name": "x", "code": CODE})
    assert refused.status_code == 403
    assert "Access-Control-Allow-Origin" not in refused.headers


def test_deleting_an_account_removes_everything(app, person):
    ada, bob = person(1, "ada"), person(2, "bob")
    for client in (ada, bob):
        client.post("/maps", {"name": "Home", "code": CODE})
        client.post("/runs", {"runs": [{"id": "r", "title": "A*", "code": CODE}]})
        daily = client.get("/daily").json
        from pathfinder.daily import cheapest, unpack

        assert client.post("/daily", {"day": daily["day"], "path": cheapest(*unpack(daily["map"]))[1]}).status_code == 201
    assert ada.delete("/me").status_code == 200
    assert ada.get("/maps").status_code == 401
    with app.app_context():
        for model in (User, Run, SavedMap, DailyEntry):
            assert db.session.scalar(db.select(db.func.count()).select_from(model)) == 1
    assert bob.get("/daily").json["players"] == 1


def test_everything_personal_needs_signing_in(browser):
    guest = browser()
    calls = [("get", "/runs"), ("post", "/runs"), ("delete", "/runs"), ("delete", "/runs/x"), ("get", "/maps"),
             ("post", "/maps"), ("patch", "/maps/1"), ("delete", "/maps/1"), ("delete", "/me")]
    for method, path in calls:
        assert getattr(guest, method)(path, {}).status_code == 401, path


def test_the_test_account_is_off_unless_asked_for(browser):
    assert browser().post("/auth/test").status_code == 404
    with pytest.raises(RuntimeError):
        create_app({**GOOD, "DEV_LOGIN": True})


@pytest.mark.parametrize("bad", [{"SECRET_KEY": None}, {"SECRET_KEY": "short"}, {"PUBLIC_URL": ""}, {"PUBLIC_URL": "http://example.com"}])
def test_it_will_not_start_half_configured(bad):
    with pytest.raises(RuntimeError):
        create_app({**GOOD, **bad})


def test_cookies_are_locked_down_in_production():
    config = create_app(GOOD).config
    assert config["SESSION_COOKIE_SECURE"] and config["SESSION_COOKIE_HTTPONLY"]
    assert config["SESSION_COOKIE_SAMESITE"] == "Lax"


def test_it_serves_the_web_app_and_nothing_outside_it(app, tmp_path):
    (tmp_path / "index.html").write_text("<p>PathFinder")
    client = app.test_client()
    page = client.get("/")
    assert b"PathFinder" in page.data and "default-src 'self'" in page.headers["Content-Security-Policy"]
    assert client.get("/../wsgi.py").status_code == 404
    assert client.get("/%2e%2e/wsgi.py").status_code == 404
    assert client.get("/api/nope").status_code == 404


def test_blank_settings_count_as_unset(monkeypatch):
    for key in ("DATABASE_URL", "WEB_DIST", "GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET"):
        monkeypatch.setenv(key, "")
    config = create_app({"SECRET_KEY": "x" * 40, "PUBLIC_URL": "https://example.com"}).config
    assert config["SQLALCHEMY_DATABASE_URI"] == "sqlite:///pathfinder.db"
    assert config["WEB_DIST"] and config["GITHUB_CLIENT_ID"] is None
