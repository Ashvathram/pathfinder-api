"""Sign-in with GitHub. It confirms who someone is; PathFinder asks for no other access."""
import base64
import hashlib
import json
import secrets
from functools import wraps
from hmac import compare_digest
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import Blueprint, abort, current_app, g, jsonify, redirect, request, session

from .models import User, db

bp = Blueprint("auth", __name__)

AUTHORIZE = "https://github.com/login/oauth/authorize"
TOKEN = "https://github.com/login/oauth/access_token"
PROFILE = "https://api.github.com/user"


def current_user() -> User | None:
    if "user" not in g:
        user_id = session.get("user")
        g.user = db.session.get(User, user_id) if user_id is not None else None
    return g.user


def signed_in(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            abort(401, "Sign in first.")
        return view(*args, **kwargs)

    return wrapped


def sign_in(provider_id: str, name: str) -> User:
    user = db.session.scalar(db.select(User).filter_by(provider_id=provider_id))
    if user is None:
        user = User(provider_id=provider_id, name=name)
        db.session.add(user)
    user.name = name
    db.session.commit()
    # Start afresh, so nothing from before sign-in carries over.
    session.clear()
    session.permanent = True
    session["user"] = user.id
    g.user = user
    return user


def ask_github(url: str, form: dict | None = None, token: str | None = None) -> dict:
    headers = {"Accept": "application/json", "User-Agent": "PathFinder"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = urlencode(form).encode() if form else None
    with urlopen(Request(url, data=data, headers=headers), timeout=10) as response:
        return json.load(response)


def github_ready() -> bool:
    return bool(current_app.config["GITHUB_CLIENT_ID"] and current_app.config["GITHUB_CLIENT_SECRET"])


def callback_url() -> str:
    return current_app.config["PUBLIC_URL"] + "/api/auth/callback"


@bp.get("/auth/github")
def begin():
    if not github_ready():
        abort(503, "GitHub sign-in is not set up yet.")
    session["state"] = secrets.token_urlsafe(32)
    session["verifier"] = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(session["verifier"].encode()).digest()).rstrip(b"=").decode()
    query = urlencode(
        {
            "client_id": current_app.config["GITHUB_CLIENT_ID"],
            "redirect_uri": callback_url(),
            "state": session["state"],
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return redirect(f"{AUTHORIZE}?{query}")


@bp.get("/auth/callback")
def callback():
    home = current_app.config["PUBLIC_URL"]
    state, verifier = session.pop("state", None), session.pop("verifier", None)
    if not state or not compare_digest(state, request.args.get("state", "")):
        return redirect(f"{home}/?signin=expired")
    if "code" not in request.args:
        return redirect(f"{home}/?signin=cancelled")
    try:
        answer = ask_github(
            TOKEN,
            {
                "client_id": current_app.config["GITHUB_CLIENT_ID"],
                "client_secret": current_app.config["GITHUB_CLIENT_SECRET"],
                "code": request.args["code"],
                "redirect_uri": callback_url(),
                "code_verifier": verifier,
            },
        )
        # The token is used once, here, and then forgotten.
        profile = ask_github(PROFILE, token=answer["access_token"])
        github_id, name = int(profile["id"]), str(profile["login"])[:60]
    except (URLError, OSError, KeyError, TypeError, ValueError) as error:
        current_app.logger.warning("GitHub sign-in failed: %s", type(error).__name__)
        return redirect(f"{home}/?signin=failed")
    sign_in(f"github:{github_id}", name)
    return redirect(f"{home}/?signin=done")


@bp.post("/auth/test")
def test_sign_in():
    """A stand-in account for trying things out before GitHub is set up."""
    if not current_app.config["DEV_LOGIN"]:
        abort(404)
    return jsonify(name=sign_in("test:1", "test-user").name)


@bp.post("/auth/signout")
def sign_out():
    session.clear()
    return jsonify(ok=True)
