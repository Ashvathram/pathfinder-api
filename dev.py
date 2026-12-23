"""Run the API on this computer: python dev.py"""
import os
import secrets

from dotenv import load_dotenv
from flask_migrate import upgrade

from pathfinder import ROOT, create_app


def local_secret() -> str:
    """A random key kept in the ignored instance folder, so sign-ins survive restarts."""
    path = ROOT / "instance" / "dev-secret"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        path.write_text(secrets.token_hex(32))
    return path.read_text().strip()


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    # DATABASE_URL is the live database, so it is ignored here: the test account must never reach it.
    os.environ["DATABASE_URL"] = os.environ.get("DEV_DATABASE_URL", "")
    app = create_app({"SECRET_KEY": local_secret(), "PUBLIC_URL": "http://localhost:5173", "DEV_LOGIN": True})
    with app.app_context():
        upgrade()
    app.run(host="127.0.0.1", port=5001)
