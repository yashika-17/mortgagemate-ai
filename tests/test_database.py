"""Tests that are about the database itself: restarts, migrations, constraints.

These always use SQLite (a temporary file), so they run anywhere. The same migration is
also applied to a real PostgreSQL server in the GitHub Actions workflow.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import make_engine
from app.main import create_app
from app.models import Borrower
from app.orm import Base, BorrowerRow, DocumentRow
from app.sql_store import SqlBorrowerStore

ROOT = Path(__file__).resolve().parent.parent


def alembic_config(url: str) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False  # keep pytest's own log capture intact
    return config


@pytest.fixture
def db_url(tmp_path):
    return f"sqlite:///{tmp_path / 'app.db'}"


# ---- data survives a restart ---------------------------------------------
def test_data_survives_a_restart(db_url):
    # "Server run 1": create the tables, add a borrower and a file.
    engine = make_engine(db_url)
    Base.metadata.create_all(engine)
    app_one = TestClient(create_app(store=SqlBorrowerStore(engine)))
    app_one.post("/borrowers", json={
        "borrower_id": "KEEP-1", "name": "Persistent Person",
        "stated_monthly_income": 5000, "documented_monthly_income": 5000, "monthly_debt_payments": 900,
    })
    app_one.post("/borrowers/KEEP-1/documents", data={"doc_type": "w2"},
                 files={"file": ("w2.pdf", b"%PDF-1.4 data", "application/pdf")})
    engine.dispose()  # "the server stops": every connection is closed

    # "Server run 2": a brand-new engine, store and app on the SAME file.
    engine2 = make_engine(db_url)
    app_two = TestClient(create_app(store=SqlBorrowerStore(engine2)))
    assert app_two.get("/borrowers/KEEP-1").json()["name"] == "Persistent Person"
    assert app_two.get("/borrowers/KEEP-1").json()["uploaded_documents"] == ["w2"]
    assert app_two.get("/borrowers/KEEP-1/documents").json()[0]["size_bytes"] == len(b"%PDF-1.4 data")
    engine2.dispose()


def test_seeding_twice_does_not_duplicate_borrowers(db_url):
    engine = make_engine(db_url)
    Base.metadata.create_all(engine)
    store = SqlBorrowerStore(engine)
    create_app(seed=True, store=store)
    create_app(seed=True, store=store)  # a second "server start" against the same database
    assert len(store.all()) == 120
    engine.dispose()


# ---- migrations (Alembic) ----------------------------------------------------
def test_migration_creates_the_tables(db_url):
    command.upgrade(alembic_config(db_url), "head")
    engine = make_engine(db_url)
    assert {"borrowers", "documents", "alembic_version"} <= set(inspect(engine).get_table_names())
    engine.dispose()


def test_migration_matches_the_python_table_descriptions(db_url):
    # If someone edits app/orm.py and forgets to write a migration, this fails.
    command.upgrade(alembic_config(db_url), "head")
    engine = make_engine(db_url)
    with engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    engine.dispose()
    assert differences == []


def test_migration_can_be_undone(db_url):
    config = alembic_config(db_url)
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    engine = make_engine(db_url)
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    engine.dispose()


def test_migration_is_safe_to_run_twice(db_url):
    config = alembic_config(db_url)
    command.upgrade(config, "head")
    command.upgrade(config, "head")  # nothing left to do, must not fail


def test_migrated_database_works_with_the_store(db_url):
    command.upgrade(alembic_config(db_url), "head")
    engine = make_engine(db_url)
    store = SqlBorrowerStore(engine)
    store.add(Borrower("M-1", "Migrated", 1.0, 1.0, 1.0, []))
    assert store.get("M-1").name == "Migrated"
    engine.dispose()


# ---- the database enforces the rules itself -------------------------------------
@pytest.fixture
def engine(db_url):
    engine = make_engine(db_url)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def row(borrower_id="X"):
    return BorrowerRow(borrower_id=borrower_id, name="n", stated_monthly_income=1.0,
                       documented_monthly_income=1.0, monthly_debt_payments=1.0, uploaded_documents=[])


def test_database_refuses_duplicate_borrower_ids(engine):
    with pytest.raises(IntegrityError):
        with Session(engine) as session, session.begin():
            session.add_all([row("DUP"), row("DUP")])


def test_database_refuses_a_document_for_a_borrower_that_does_not_exist(engine):
    with pytest.raises(IntegrityError):
        with Session(engine) as session, session.begin():
            session.add(DocumentRow(document_id="d1", borrower_pk=9999, doc_type="w2", filename="f",
                                    content_type="application/pdf", size_bytes=1, content=b"x"))


def test_database_refuses_missing_required_values(engine):
    with pytest.raises(IntegrityError):
        with Session(engine) as session, session.begin():
            session.execute(text("INSERT INTO borrowers (borrower_id) VALUES ('ONLY-ID')"))


def test_deleting_a_borrower_deletes_their_documents(engine):
    store = SqlBorrowerStore(engine)
    store.add(Borrower("DEL", "n", 1.0, 1.0, 1.0, []))
    store.add_document("DEL", "w2", "f.pdf", "application/pdf", b"%PDF-x")
    with Session(engine) as session, session.begin():
        session.delete(session.scalar(select(BorrowerRow).where(BorrowerRow.borrower_id == "DEL")))
    with Session(engine) as session:
        assert session.scalars(select(DocumentRow)).all() == []


def test_rolled_back_transaction_leaves_no_trace(engine):
    with pytest.raises(RuntimeError):
        with Session(engine) as session, session.begin():
            session.add(row("GHOST"))
            session.flush()
            raise RuntimeError("something went wrong half way")
    assert SqlBorrowerStore(engine).all() == []


# ---- importing the app must never touch a database -----------------------------
def test_importing_the_app_module_does_not_connect_to_the_database(tmp_path):
    # Found by GitHub Actions: with DATABASE_URL pointing at a database that has no tables
    # yet, merely importing app.main used to crash. We run a fresh Python process so the
    # module is imported for the first time, exactly like the real server would.
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path / 'empty.db'}"}
    result = subprocess.run([sys.executable, "-c", "import app.main"], cwd=ROOT, env=env,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "empty.db").exists()  # not even an empty database file was created


def test_server_app_is_built_on_first_use_and_then_reused(tmp_path):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path / 'lazy.db'}"}
    script = (
        "from sqlalchemy import create_engine; from app.orm import Base;"
        f"Base.metadata.create_all(create_engine('sqlite:///{(tmp_path / 'lazy.db').as_posix()}'));"
        "import app.main as m; a = m.app; assert a is m.app; print(len(a.routes) > 5)"
    )
    result = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "True"
