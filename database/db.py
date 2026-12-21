"""Engine and session handling (plain SQLAlchemy 2.0)."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, scoped_session, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


SessionLocal = scoped_session(sessionmaker(expire_on_commit=False))
_engine = None


def init_db(url: str):
    """Create the engine, bind the session factory and create tables."""
    global _engine
    kwargs: dict = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url or url in ("sqlite://", "sqlite:///"):
            kwargs["poolclass"] = StaticPool
        else:
            db_path = url.replace("sqlite:///", "", 1)
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    if _engine is not None:
        SessionLocal.remove()
        _engine.dispose()
    _engine = create_engine(url, **kwargs)

    if url.startswith("sqlite"):
        @event.listens_for(_engine, "connect")
        def _fk_on(dbapi_conn, _record):  # enforce ON DELETE CASCADE in SQLite
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    SessionLocal.configure(bind=_engine)
    from database import models  # noqa: F401  (register tables)

    Base.metadata.create_all(_engine)
    return _engine


def get_session():
    return SessionLocal()


def remove_session(_exc=None):
    SessionLocal.remove()
