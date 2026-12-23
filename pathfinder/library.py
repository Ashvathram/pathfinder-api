"""Run history and named maps."""
from datetime import datetime, timezone

from flask import Blueprint, abort, jsonify
from sqlalchemy import func

from . import checks
from .auth import current_user, signed_in
from .models import Run, SavedMap, User, db, iso, now

bp = Blueprint("library", __name__)

KEEP_RUNS = 50
MAX_MAPS = 100


def lock_user():
    """Take turns per person, so two tabs can't slip past a limit together."""
    db.session.execute(db.select(User.id).filter_by(id=current_user().id).with_for_update())


def show_run(run: Run) -> dict:
    return {"id": run.client_id, "title": run.title, "detail": run.detail, "code": run.code, "at": iso(run.created)}


def show_map(saved: SavedMap) -> dict:
    return {"id": saved.id, "name": saved.name, "code": saved.code, "updated": iso(saved.updated)}


def my_runs():
    return db.select(Run).filter_by(user_id=current_user().id).order_by(Run.created.desc(), Run.id.desc())


def when(value) -> datetime:
    """The browser's clock, but never in the future."""
    try:
        moment = datetime.fromisoformat(value).astimezone(timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError, OverflowError):
        return now()
    return min(moment, now())


@bp.get("/runs")
@signed_in
def list_runs():
    return jsonify(runs=[show_run(run) for run in db.session.scalars(my_runs().limit(KEEP_RUNS))])


@bp.post("/runs")
@signed_in
def add_runs():
    runs = checks.body().get("runs")
    if not isinstance(runs, list) or not 1 <= len(runs) <= KEEP_RUNS or not all(isinstance(r, dict) for r in runs):
        abort(400, f"Send between 1 and {KEEP_RUNS} runs.")
    lock_user()
    user_id = current_user().id
    known = set(db.session.scalars(db.select(Run.client_id).filter_by(user_id=user_id)))
    for data in runs:
        client_id = checks.text(data, "id", 36)
        if client_id in known:
            continue
        known.add(client_id)
        db.session.add(
            Run(
                user_id=user_id,
                client_id=client_id,
                title=checks.text(data, "title", 60),
                detail=checks.text(data, "detail", 120, required=False),
                code=checks.code(data),
                created=when(data.get("at")),
            )
        )
    db.session.flush()
    for old in db.session.scalars(my_runs().offset(KEEP_RUNS)).all():
        db.session.delete(old)
    db.session.commit()
    return list_runs()


@bp.delete("/runs")
@signed_in
def clear_runs():
    db.session.execute(db.delete(Run).filter_by(user_id=current_user().id))
    db.session.commit()
    return jsonify(runs=[])


@bp.delete("/runs/<client_id>")
@signed_in
def delete_run(client_id: str):
    db.session.execute(db.delete(Run).filter_by(user_id=current_user().id, client_id=client_id))
    db.session.commit()
    return list_runs()


def my_map(map_id: int) -> SavedMap:
    saved = db.session.scalar(db.select(SavedMap).filter_by(id=map_id, user_id=current_user().id))
    # Someone else's map looks exactly like one that doesn't exist.
    return saved or abort(404, "That map no longer exists.")


@bp.get("/maps")
@signed_in
def list_maps():
    query = db.select(SavedMap).filter_by(user_id=current_user().id).order_by(SavedMap.updated.desc(), SavedMap.id.desc())
    return jsonify(maps=[show_map(saved) for saved in db.session.scalars(query)])


@bp.post("/maps")
@signed_in
def add_map():
    data = checks.body()
    lock_user()
    count = db.session.scalar(db.select(func.count(SavedMap.id)).filter_by(user_id=current_user().id))
    if count >= MAX_MAPS:
        abort(409, f"You can keep {MAX_MAPS} maps. Delete one to make room.")
    saved = SavedMap(user_id=current_user().id, name=checks.text(data, "name", 60), code=checks.code(data))
    db.session.add(saved)
    db.session.commit()
    return jsonify(show_map(saved)), 201


@bp.patch("/maps/<int:map_id>")
@signed_in
def rename_map(map_id: int):
    saved = my_map(map_id)
    saved.name = checks.text(checks.body(), "name", 60)
    db.session.commit()
    return jsonify(show_map(saved))


@bp.delete("/maps/<int:map_id>")
@signed_in
def delete_map(map_id: int):
    db.session.delete(my_map(map_id))
    db.session.commit()
    return jsonify(ok=True)
