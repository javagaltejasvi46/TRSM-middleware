"""Small SQLite repositories for immutable plans, run outcomes and ordered events."""
from contextlib import contextmanager, closing
import sqlite3

from ..config import settings


@contextmanager
def connection():
    with closing(sqlite3.connect(settings.DATABASE_PATH, timeout=15)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS trsm_plans(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS trsm_runs(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS trsm_events(id TEXT PRIMARY KEY, run TEXT NOT NULL, body TEXT NOT NULL)")
        db.execute("CREATE INDEX IF NOT EXISTS trsm_events_run ON trsm_events(run)")
        db.execute("CREATE TABLE IF NOT EXISTS trsm_tool_results(event_id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        yield db
