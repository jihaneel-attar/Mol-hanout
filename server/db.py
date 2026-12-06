"""SQLite access.

Rule for this codebase: SQL text is always a constant string and every value
is passed separately as a `?` parameter. Never build SQL with f-strings, `%`
or `+` on user data. That is what prevents SQL injection.
"""
from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from flask import Flask, current_app, g

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5, isolation_level=None)  # autocommit; explicit transactions below
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect(current_app.config["APP"].database_path)
    return g.db


class transaction:
    """`with transaction(conn):` - BEGIN IMMEDIATE ... COMMIT, ROLLBACK on error."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def __enter__(self) -> sqlite3.Connection:
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type, exc, tb) -> None:
        self.conn.execute("ROLLBACK" if exc_type else "COMMIT")


def _close_db(_exc: BaseException | None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_app(app: Flask) -> None:
    cfg = app.config["APP"]
    is_new = not cfg.database_path.exists()
    conn = connect(cfg.database_path)
    try:
        init_schema(conn)
        if is_new and cfg.auto_seed:
            from .seed_data import seed  # local import: seed_data imports this module

            if seed(conn):
                logging.getLogger("mol_hanout").info("Seeded demo data into %s", cfg.database_path)
    finally:
        conn.close()
    app.teardown_appcontext(_close_db)
