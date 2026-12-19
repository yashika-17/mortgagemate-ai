"""Alembic's entry point: how migrations find our database and our table descriptions.

A MIGRATION is a small versioned script that changes the database structure
(create a table, add a column...). Running `alembic upgrade head` applies every
script that has not run yet, in order, so every copy of the database (your laptop,
the test server, production) ends up with the identical structure.
"""

from logging.config import fileConfig

from alembic import context

from app.db import get_database_url, make_engine
from app.orm import Base

config = context.config

# Set up logging from alembic.ini, unless the caller (our tests) switched it off.
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

# The table descriptions in app/orm.py. Alembic compares them with the real database
# to detect what changed ("autogenerate").
target_metadata = Base.metadata


def _url() -> str:
    # A URL given by the caller wins; otherwise read DATABASE_URL from the environment.
    return config.get_main_option("sqlalchemy.url") or get_database_url()


def run_migrations_offline() -> None:
    """Write the SQL out as text instead of running it (`alembic upgrade head --sql`)."""
    context.configure(
        url=_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Connect to the database and run the migrations for real."""
    connectable = config.attributes.get("connection")  # tests can hand in a ready connection
    if connectable is None:
        engine = make_engine(_url())
        with engine.connect() as connection:
            _run(connection)
        engine.dispose()
    else:
        _run(connectable)


def _run(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
