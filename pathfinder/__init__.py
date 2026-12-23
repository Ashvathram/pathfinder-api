"""PathFinder's API, which also serves the built web app in production."""
import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from .models import db, migrate

ROOT = Path(__file__).resolve().parent.parent
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _database_url(url: str) -> str:
    """Hosts hand out postgres:// addresses; SQLAlchemy wants the driver named."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__, static_folder=None, instance_path=str(ROOT / "instance"))
    # A setting left blank, as in .env.example, counts as not set.
    env = {key: value for key, value in os.environ.items() if value.strip()}
    app.config.update(
        SECRET_KEY=env.get("SECRET_KEY"),
        SQLALCHEMY_DATABASE_URI=_database_url(env.get("DATABASE_URL", "sqlite:///pathfinder.db")),
        # Hosted databases sleep when idle; check a connection still works before using it.
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        PUBLIC_URL=env.get("PUBLIC_URL", ""),
        GITHUB_CLIENT_ID=env.get("GITHUB_CLIENT_ID"),
        GITHUB_CLIENT_SECRET=env.get("GITHUB_CLIENT_SECRET"),
        WEB_DIST=env.get("WEB_DIST", str(ROOT.parent / "pathfinder-frontend" / "dist")),
        DEV_LOGIN=False,
        MAX_CONTENT_LENGTH=1024 * 1024,
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    )
    app.config.update(overrides or {})

    # Refuse to start half-configured, rather than fall back to something guessable.
    missing = [key for key in ("SECRET_KEY", "PUBLIC_URL") if not app.config[key]]
    if missing:
        raise RuntimeError(f"Set {' and '.join(missing)} before starting. See .env.example.")
    if len(app.config["SECRET_KEY"]) < 32:
        raise RuntimeError("SECRET_KEY must be at least 32 characters.")
    public = urlsplit(app.config["PUBLIC_URL"])
    local = public.hostname in LOCAL_HOSTS
    if public.scheme != "https" and not local:
        raise RuntimeError("PUBLIC_URL must start with https://.")
    if app.config["DEV_LOGIN"] and not local:
        raise RuntimeError("The test sign-in only works on this computer.")

    secure = public.scheme == "https"
    app.config.update(
        PUBLIC_URL=app.config["PUBLIC_URL"].rstrip("/"),
        SESSION_COOKIE_NAME="__Host-pathfinder" if secure else "pathfinder",
        SESSION_COOKIE_SECURE=secure,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )

    db.init_app(app)
    migrate.init_app(app, db, directory=str(ROOT / "migrations"), render_as_batch=True)

    from . import account, auth, daily, library

    for module in (auth, account, library, daily):
        app.register_blueprint(module.bp, url_prefix="/api")

    @app.before_request
    def same_site_only():
        # Other sites can't add this header without a permission this server never gives.
        if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("X-PathFinder") != "1":
            return jsonify(error="This request did not come from PathFinder."), 403

    @app.after_request
    def protect(response):
        headers = response.headers
        headers["X-Content-Type-Options"] = "nosniff"
        headers["Referrer-Policy"] = "same-origin"
        headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; font-src 'self' data:; media-src 'self' blob:; "
            "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        )
        if secure:
            headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.path.startswith("/api/"):
            headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(HTTPException)
    def as_json(error: HTTPException):
        if not request.path.startswith("/api/"):
            return error
        return jsonify(error=error.description), error.code

    @app.get("/api/health")
    def health():
        return jsonify(ok=True)

    @app.get("/")
    @app.get("/<path:path>")
    def web(path: str = "index.html"):
        response = send_from_directory(app.config["WEB_DIST"], path)
        # Built files carry a hash in their name, so they never change.
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
        )
        return response

    return app
