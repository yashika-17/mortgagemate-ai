"""Sprint 12b: what a web host needs: odd database addresses, and a first admin made from settings."""

import pytest

from app.auth import Auth, bootstrap_admin
from app.db import normalize_url

GOOD = "correct horse battery"


@pytest.mark.parametrize("given, expected", [
    ("postgres://u:p@host:5432/db", "postgresql+psycopg://u:p@host:5432/db"),
    ("postgresql://u:p@host/db?sslmode=require", "postgresql+psycopg://u:p@host/db?sslmode=require"),
    ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),   # already right: untouched
    ("sqlite:///x.db", "sqlite:///x.db"),
    ("sqlite://", "sqlite://"),
])  # fmt: skip
def test_hosted_database_addresses_are_understood(given, expected):
    assert normalize_url(given) == expected


def test_the_first_admin_is_made_from_settings(new_store):
    store = new_store()
    user = bootstrap_admin(store, "Owner@Example.Test", GOOD, "The Owner")
    assert user.role == "admin" and user.email == "owner@example.test" and user.name == "The Owner"
    assert Auth(store).login("owner@example.test", GOOD).user.role == "admin"
    assert user.password_hash != GOOD  # stored scrambled, like every password


def test_starting_again_changes_nothing_and_never_resets_a_password(new_store):
    store = new_store()
    bootstrap_admin(store, "owner@example.test", GOOD)
    Auth(store).change_password(store.get_user_by_email("owner@example.test"), GOOD, "a brand new password")
    assert bootstrap_admin(store, "owner@example.test", GOOD) is None  # a restart must not undo the change
    assert len(store.list_users()) == 1
    Auth(store).login("owner@example.test", "a brand new password")


@pytest.mark.parametrize("email, password", [(None, GOOD), ("owner@example.test", None), ("", ""), (None, None)])
def test_missing_settings_do_nothing(new_store, email, password):
    store = new_store()
    assert bootstrap_admin(store, email, password) is None and store.list_users() == []


@pytest.mark.parametrize("email, password", [("not-an-email", GOOD), ("owner@example.test", "short")])
def test_bad_settings_stop_the_server_loudly(new_store, email, password):
    with pytest.raises(ValueError):
        bootstrap_admin(new_store(), email, password)
