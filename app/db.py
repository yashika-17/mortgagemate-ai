"""Connecting to the database.

A database URL says WHAT kind of database and WHERE it is:
    sqlite:///mortgagemate.db                                   a file on this computer
    postgresql+psycopg://user:password@localhost:5432/dbname    a PostgreSQL server

SQLAlchemy is the library that turns Python code into the right SQL for either one,
so the rest of our code does not care which database is underneath.
"""

import os

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.pool import StaticPool

# Used when DATABASE_URL is not set. A local file: no server needed.
DEFAULT_DATABASE_URL = "sqlite:///mortgagemate.db"


def get_database_url() -> str:
    """Read DATABASE_URL from the environment (never hard-code real passwords in code)."""
    return os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)


def normalize_url(url: str) -> str:
    """Hosting companies hand out "postgres://..." or "postgresql://...". We use the psycopg driver, which SQLAlchemy
    names "postgresql+psycopg://", so rewrite the front of the address (the rest is untouched)."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def make_engine(url: str) -> Engine:
    """Create the "engine": the object that owns the connections to the database."""
    url = normalize_url(url)
    options: dict = {}

    if url.startswith("sqlite"):
        # Our web server handles requests on several threads, so SQLite must allow that.
        options["connect_args"] = {"check_same_thread": False, "timeout": 30}
        if url in ("sqlite://", "sqlite:///:memory:"):
            # An in-memory SQLite database lives inside ONE connection, so every
            # request has to share that single connection.
            options["poolclass"] = StaticPool

    engine = create_engine(url, **options)

    if url.startswith("sqlite"):
        # SQLite ignores foreign keys unless told otherwise. PostgreSQL always enforces
        # them; this makes both behave the same.
        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys=ON")

    return engine
