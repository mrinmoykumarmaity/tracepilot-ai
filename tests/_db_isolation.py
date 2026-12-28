"""Shared SQLAlchemy DB isolation helper for unittest modules.

Properly disposes any previous engine, clears settings cache, and rebinds
`app.db.engine` and `app.db.SessionLocal` (including references already imported
inside route modules) to a fresh per-module temporary SQLite database.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker


def configure_isolated_test_db(label: str = "test") -> Path:
    """Create and bind a fresh isolated SQLite DB + upload dir for one test module."""
    tmp_dir = Path(tempfile.mkdtemp(prefix=f"tp_{label}_"))
    db_file = tmp_dir / f"{label}.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    os.environ["DATABASE_URL"] = db_url
    os.environ["PRIVATE_STORAGE_DIR"] = str(tmp_dir / "uploads")

    from app.config import get_settings
    get_settings.cache_clear()

    import app.db as db_mod
    import app.seed as seed_mod

    # Dispose previous engine cleanly to avoid leaked connections or stale DB state
    try:
        db_mod.engine.dispose()
    except Exception:
        pass

    new_engine = create_engine(
        db_url,
        connect_args={"check_same_thread": False, "timeout": 30},
        future=True,
    )

    @event.listens_for(new_engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA busy_timeout=30000;")
        cursor.close()

    new_session_local = sessionmaker(bind=new_engine, autoflush=False, autocommit=False, expire_on_commit=False)

    db_mod.engine = new_engine
    db_mod.SessionLocal = new_session_local
    seed_mod.SessionLocal = new_session_local

    # Rebind Base metadata onto new engine
    from app import models  # noqa: F401
    db_mod.Base.metadata.create_all(bind=new_engine)
    return tmp_dir
