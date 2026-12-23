from datetime import date, datetime, timezone

from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import JSON, Float, ForeignKey, Index, String, Text, UniqueConstraint, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)
migrate = Migrate()


def now() -> datetime:
    """UTC without a timezone attached, which SQLite and Postgres store alike."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds") + "Z"


@event.listens_for(Engine, "connect")
def enforce_foreign_keys(connection, _record):
    if type(connection).__module__.startswith("sqlite3"):
        connection.execute("PRAGMA foreign_keys=ON")


def owner() -> Mapped[int]:
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"))


class User(db.Model):
    """No email, password or token is ever stored."""

    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    provider_id: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    created: Mapped[datetime] = mapped_column(default=now)


class Run(db.Model):
    """The recipe for a run, not a recording: the browser replays it."""

    __tablename__ = "runs"
    __table_args__ = (UniqueConstraint("user_id", "client_id"), Index("runs_by_user", "user_id", "created"))
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    # Made by the browser, so sending the same run twice stores it once.
    client_id: Mapped[str] = mapped_column(String(36))
    title: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(String(120))
    code: Mapped[str] = mapped_column(Text)
    created: Mapped[datetime] = mapped_column(default=now)


class SavedMap(db.Model):
    __tablename__ = "maps"
    __table_args__ = (Index("maps_by_user", "user_id", "updated"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = owner()
    name: Mapped[str] = mapped_column(String(60))
    code: Mapped[str] = mapped_column(Text)
    updated: Mapped[datetime] = mapped_column(default=now, onupdate=now)


class DailyMap(db.Model):
    __tablename__ = "daily_maps"
    day: Mapped[date] = mapped_column(primary_key=True)
    map: Mapped[dict] = mapped_column(JSON)
    best: Mapped[float] = mapped_column(Float)


class DailyEntry(db.Model):
    __tablename__ = "daily_entries"
    __table_args__ = (UniqueConstraint("day", "user_id"), Index("daily_ranking", "day", "cost", "created"))
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(ForeignKey("daily_maps.day", ondelete="CASCADE"))
    user_id: Mapped[int] = owner()
    cost: Mapped[float] = mapped_column(Float)
    path: Mapped[list] = mapped_column(JSON)
    created: Mapped[datetime] = mapped_column(default=now)
