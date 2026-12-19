"""Shared test setup. Pytest loads this file automatically.

`new_store` is a fixture that runs every test that uses it ONCE PER STORAGE BACKEND:
    memory    the plain dictionary store
    sqlite    the database store on a temporary SQLite file
    postgres  the database store on a real PostgreSQL server (only when the
              TEST_DATABASE_URL environment variable is set; GitHub Actions sets it)

So one test function proves that all backends behave the same.
"""

import itertools
import os

import pytest

from app.db import make_engine
from app.orm import Base
from app.sql_store import SqlBorrowerStore
from app.store import InMemoryBorrowerStore

POSTGRES_URL = os.environ.get("TEST_DATABASE_URL")
BACKENDS = ["memory", "sqlite"] + (["postgres"] if POSTGRES_URL else [])


@pytest.fixture(params=BACKENDS)
def new_store(request, tmp_path):
    """A function that returns a brand-new EMPTY store for the backend under test."""
    kind = request.param
    counter = itertools.count()
    engines = []

    def factory():
        if kind == "memory":
            return InMemoryBorrowerStore()
        if kind == "sqlite":
            # one separate file per store, so two stores in one test never share data
            engine = make_engine(f"sqlite:///{tmp_path / f'test{next(counter)}.db'}")
        else:
            engine = make_engine(POSTGRES_URL)
            Base.metadata.drop_all(engine)  # start from a clean database every time
        Base.metadata.create_all(engine)
        engines.append(engine)
        return SqlBorrowerStore(engine)

    yield factory

    for engine in engines:
        if kind == "postgres":
            Base.metadata.drop_all(engine)
        engine.dispose()
