from flask import Blueprint, current_app, jsonify, session

from .auth import current_user, github_ready, signed_in
from .models import db

bp = Blueprint("account", __name__)


@bp.get("/me")
def me():
    user = current_user()
    return jsonify(
        user={"name": user.name} if user else None,
        signIn={"github": github_ready(), "test": current_app.config["DEV_LOGIN"]},
    )


@bp.delete("/me")
@signed_in
def delete_account():
    # Runs, maps and daily entries go with it.
    db.session.delete(current_user())
    db.session.commit()
    session.clear()
    return jsonify(ok=True)
