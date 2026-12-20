"""Sprint 10: staff logins, roles, sessions, and "nothing works without a login". Store tests run on every backend."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth import (
    COOKIE_NAME,
    LOCK_MINUTES,
    MAX_FAILED_LOGINS,
    MIN_PASSWORD_LENGTH,
    SESSION_HOURS,
    Auth,
    AuthError,
    hash_password,
    iso,
    password_problem,
    token_hash,
    verify_password,
)
from app.main import PUBLIC_PATHS, create_app
from app.models import Borrower
from app.store import DuplicateUserError, StaffSession, StaffUser, UserNotFoundError

NOW = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
GOOD = "correct horse battery"


# ---- passwords ---------------------------------------------------------------
def test_hash_is_salted_and_verifies_only_the_right_password():
    first, second = hash_password(GOOD), hash_password(GOOD)
    assert first != second  # a fresh random salt every time
    assert GOOD not in first and first.startswith("scrypt$")
    assert verify_password(GOOD, first) and verify_password(GOOD, second)
    assert not verify_password(GOOD + "x", first) and not verify_password("", first)


@pytest.mark.parametrize("stored", ["", "garbage", "scrypt$zz$zz", "md5$aa$bb", "scrypt$00$", "a$b$c$d"])
def test_a_damaged_stored_hash_never_logs_anyone_in(stored):
    assert verify_password(GOOD, stored) is False


@pytest.mark.parametrize(
    "password, ok",
    [("short", False), ("x" * (MIN_PASSWORD_LENGTH - 1), False), ("aaaaaaaaaaaa", False), ("a@b.com-a@b.com"[:0] + "me@example.test", False),
     (GOOD, True), ("x" * 201, False)],
)  # fmt: skip
def test_password_rules(password, ok):
    assert (password_problem(password, "me@example.test") is None) is ok


# ---- accounts and login, on every backend -------------------------------------
def make(new_store):
    store = new_store()
    return store, Auth(store)


def test_create_user_checks_everything(new_store):
    store, auth = make(new_store)
    user = auth.create_user("  Sam@Example.Test ", "Sam", "reviewer", GOOD)
    assert user.email == "sam@example.test" and user.password_hash != GOOD
    for bad in [("nonsense", "Sam", "reviewer", GOOD), ("a@example.test", " ", "reviewer", GOOD),
                ("a@example.test", "Sam", "superuser", GOOD), ("a@example.test", "Sam", "admin", "short")]:  # fmt: skip
        with pytest.raises(ValueError):
            auth.create_user(*bad)
    with pytest.raises(DuplicateUserError):
        auth.create_user("SAM@example.test", "Other Sam", "admin", GOOD)  # the e-mail is the same ignoring capitals
    assert len(store.list_users()) == 1


def test_login_and_logout(new_store):
    store, auth = make(new_store)
    auth.create_user("sam@example.test", "Sam", "reviewer", GOOD)
    result = auth.login("SAM@example.test", GOOD, NOW)
    assert result.user.name == "Sam" and len(result.token) > 30
    assert auth.user_for_token(result.token, NOW).email == "sam@example.test"
    assert store.get_session(token_hash(result.token)) is not None
    assert store.get_session(result.token) is None  # the database holds only the HASH of the token
    auth.logout(result.token)
    assert auth.user_for_token(result.token, NOW) is None
    auth.logout(None)
    auth.logout("never existed")


def test_wrong_logins_give_the_same_message(new_store):
    store, auth = make(new_store)
    auth.create_user("sam@example.test", "Sam", "reviewer", GOOD)
    messages = set()
    for email, password in [("sam@example.test", "wrong-password"), ("nobody@example.test", GOOD), ("", "")]:
        with pytest.raises(AuthError) as error:
            auth.login(email, password, NOW)
        messages.add(str(error.value))
    assert messages == {"wrong e-mail or password"}  # nothing reveals which part was wrong


def test_five_wrong_passwords_lock_the_account_for_fifteen_minutes(new_store):
    store, auth = make(new_store)
    auth.create_user("sam@example.test", "Sam", "reviewer", GOOD)
    for _ in range(MAX_FAILED_LOGINS):
        with pytest.raises(AuthError):
            auth.login("sam@example.test", "wrong-password", NOW)
    with pytest.raises(AuthError, match="locked"):
        auth.login("sam@example.test", GOOD, NOW + timedelta(minutes=1))  # even the RIGHT password is refused now
    assert auth.login("sam@example.test", GOOD, NOW + timedelta(minutes=LOCK_MINUTES + 1)).user.name == "Sam"
    assert store.get_user_by_email("sam@example.test").failed_logins == 0


def test_a_good_login_resets_the_failure_count(new_store):
    store, auth = make(new_store)
    auth.create_user("sam@example.test", "Sam", "reviewer", GOOD)
    for _ in range(MAX_FAILED_LOGINS - 1):
        with pytest.raises(AuthError):
            auth.login("sam@example.test", "wrong-password", NOW)
    auth.login("sam@example.test", GOOD, NOW)
    for _ in range(MAX_FAILED_LOGINS - 1):
        with pytest.raises(AuthError):
            auth.login("sam@example.test", "wrong-password", NOW)
    assert auth.login("sam@example.test", GOOD, NOW).user.name == "Sam"  # four + four wrong, but never five in a row


def test_a_deactivated_user_cannot_log_in_and_loses_their_sessions(new_store):
    store, auth = make(new_store)
    user = auth.create_user("sam@example.test", "Sam", "reviewer", GOOD)
    token = auth.login("sam@example.test", GOOD, NOW).token
    auth.set_active(user.user_id, False)
    assert auth.user_for_token(token, NOW) is None
    with pytest.raises(AuthError):
        auth.login("sam@example.test", GOOD, NOW)
    auth.set_active(user.user_id, True)
    assert auth.login("sam@example.test", GOOD, NOW).user.name == "Sam"


def test_sessions_expire(new_store):
    store, auth = make(new_store)
    auth.create_user("sam@example.test", "Sam", "reviewer", GOOD)
    token = auth.login("sam@example.test", GOOD, NOW).token
    assert auth.user_for_token(token, NOW + timedelta(hours=SESSION_HOURS - 1))
    assert auth.user_for_token(token, NOW + timedelta(hours=SESSION_HOURS, seconds=1)) is None
    assert store.purge_sessions(iso(NOW + timedelta(days=1))) == 1


def test_changing_the_password_ends_every_session(new_store):
    store, auth = make(new_store)
    user = auth.create_user("sam@example.test", "Sam", "reviewer", GOOD)
    first, second = auth.login("sam@example.test", GOOD, NOW).token, auth.login("sam@example.test", GOOD, NOW).token
    with pytest.raises(AuthError):
        auth.change_password(user, "not-the-old-one", "a brand new password")
    with pytest.raises(ValueError):
        auth.change_password(user, GOOD, "short")
    auth.change_password(user, GOOD, "a brand new password")
    assert auth.user_for_token(first, NOW) is None and auth.user_for_token(second, NOW) is None
    with pytest.raises(AuthError):
        auth.login("sam@example.test", GOOD, NOW)
    assert auth.login("sam@example.test", "a brand new password", NOW)


def test_store_rules_for_users(new_store):
    store = new_store()
    with pytest.raises(UserNotFoundError):
        store.update_user("nope", active=False)
    with pytest.raises(UserNotFoundError):
        store.create_session(StaffSession("h", "nope", "2999-01-01T00:00:00+00:00"))
    with pytest.raises(UserNotFoundError):
        store.count_failed_login("nope")
    user = store.add_user(StaffUser("a@example.test", "A", "admin", "hash"))
    with pytest.raises(ValueError):
        store.update_user(user.user_id, email="other@example.test")  # the e-mail cannot be changed this way
    assert store.get_user("nope") is None and store.get_user_by_email("nope@example.test") is None


# ---- over HTTP ------------------------------------------------------------------
@pytest.fixture
def web(new_store):
    store = new_store()
    auth = Auth(store)
    auth.create_user("boss@example.test", "Bea Boss", "admin", GOOD)
    auth.create_user("sam@example.test", "Sam Reviewer", "reviewer", GOOD)
    store.add(Borrower("B-1", "Zelda Quartz", 5000.0, 5000.0, 900.0, [], email="zelda@example.test"))
    app = create_app(store=store, auth=True, webhook_secret="s", allowed_domains=frozenset({"example.test"}), cors_origins=["http://localhost:5173"], frontend_dir=None)  # fmt: skip
    return app, store


def login_as(app, email="sam@example.test", password=GOOD) -> TestClient:
    client = TestClient(app)
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return client


def test_every_endpoint_refuses_a_visitor_who_is_not_logged_in(web):
    """Walks the API's own list of routes, so a NEW endpoint added later is covered automatically."""
    app, store = web
    anonymous = TestClient(app)
    checked = 0
    for route in app.routes:
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", None)
        if not methods or path in ("/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc") or path in PUBLIC_PATHS:
            continue
        for method in methods - {"HEAD", "OPTIONS"}:
            url = path.replace("{borrower_id}", "B-1").replace("{document_id}", "x").replace("{draft_id}", "x").replace("{outbox_id}", "x").replace("{user_id}", "x")  # fmt: skip
            response = anonymous.request(method, url, json={})
            assert response.status_code == 401, f"{method} {path} answered {response.status_code} without a login"
            checked += 1
    assert checked >= 30  # the walk really covered the API


def test_the_public_paths_work_without_a_login(web):
    app, _ = web
    anonymous = TestClient(app)
    assert anonymous.get("/health").status_code == 200
    assert anonymous.post("/webhooks/documents", json={}).status_code == 401  # reached the webhook, which wants a signature


def test_login_sets_a_safe_cookie_and_works(web):
    app, _ = web
    client = TestClient(app)
    bad = client.post("/auth/login", json={"email": "sam@example.test", "password": "nope"})
    assert bad.status_code == 401 and bad.json()["detail"] == "wrong e-mail or password"
    ok = client.post("/auth/login", json={"email": "sam@example.test", "password": GOOD})
    cookie = ok.headers["set-cookie"].lower()
    assert ok.json()["name"] == "Sam Reviewer" and "password" not in ok.text
    assert "httponly" in cookie and "samesite=lax" in cookie and COOKIE_NAME in cookie
    assert client.get("/borrowers/B-1").status_code == 200
    assert client.get("/auth/me").json() == {"auth_enabled": True, "user": ok.json()}
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/borrowers/B-1").status_code == 401


def test_a_forged_or_old_cookie_is_refused(web):
    app, _ = web
    client = TestClient(app)
    client.cookies.set(COOKIE_NAME, "made-up-by-an-attacker")
    assert client.get("/borrowers/B-1").status_code == 401


def test_the_approval_records_the_logged_in_name_not_a_typed_one(web):
    app, store = web
    client = login_as(app)
    draft_id = client.post("/borrowers/B-1/agent/run").json()["draft"]["draft_id"]
    done = client.post(f"/drafts/{draft_id}/approve", json={"reviewer": "Somebody Else"})
    assert done.status_code == 200 and done.json()["decided_by"] == "Sam Reviewer"
    second = client.post("/borrowers/B-1/agent/run").json()["draft"]["draft_id"]
    assert client.post(f"/drafts/{second}/reject", json={"reason": "not needed"}).json()["decided_by"] == "Sam Reviewer"


def test_without_logins_a_reviewer_name_is_still_required(new_store):
    store = new_store()
    store.add(Borrower("B-1", "Zelda Quartz", 5000.0, 5000.0, 900.0, []))
    client = TestClient(create_app(store=store, frontend_dir=None))
    draft_id = client.post("/borrowers/B-1/agent/run").json()["draft"]["draft_id"]
    assert client.post(f"/drafts/{draft_id}/approve", json={}).status_code == 422
    assert client.post(f"/drafts/{draft_id}/approve", json={"reviewer": "Typed Name"}).json()["decided_by"] == "Typed Name"
    assert client.get("/auth/me").json()["auth_enabled"] is False


def test_only_an_admin_manages_users(web):
    app, store = web
    reviewer, admin = login_as(app), login_as(app, "boss@example.test")
    body = {"email": "new@example.test", "name": "New", "role": "reviewer", "password": GOOD}
    assert reviewer.get("/users").status_code == 403 and reviewer.post("/users", json=body).status_code == 403
    assert admin.post("/users", json=body).status_code == 201
    assert admin.post("/users", json=body).status_code == 409
    assert admin.post("/users", json={**body, "email": "x@example.test", "password": "short"}).status_code == 422
    assert admin.post("/users", json={**body, "email": "x@example.test", "role": "root"}).status_code == 422
    listed = admin.get("/users").json()
    assert {u["email"] for u in listed} == {"boss@example.test", "sam@example.test", "new@example.test"}
    assert all("password" not in str(u) for u in listed)
    assert login_as(app, "new@example.test").get("/borrowers/B-1").status_code == 200


def test_an_admin_can_deactivate_others_but_not_themselves(web):
    app, store = web
    admin, sam = login_as(app, "boss@example.test"), login_as(app)
    sam_id = sam.get("/auth/me").json()["user"]["user_id"]
    boss_id = admin.get("/auth/me").json()["user"]["user_id"]
    assert admin.patch(f"/users/{boss_id}", json={"active": False}).status_code == 409
    assert admin.patch(f"/users/{sam_id}", json={"active": False}).json()["active"] is False
    assert sam.get("/borrowers/B-1").status_code == 401  # their open browser stops working at once
    assert admin.patch("/users/nope", json={"active": False}).status_code == 404
    assert admin.patch(f"/users/{sam_id}", json={"active": True, "password_hash": "x"}).status_code == 422  # nothing else can be sneaked in


def test_changing_your_password_over_http(web):
    app, _ = web
    client = login_as(app)
    assert client.post("/auth/password", json={"old_password": "wrong", "new_password": "another good one"}).status_code == 403
    assert client.post("/auth/password", json={"old_password": GOOD, "new_password": "short"}).status_code == 422
    assert client.post("/auth/password", json={"old_password": GOOD, "new_password": "another good one"}).status_code == 204
    assert client.get("/borrowers/B-1").status_code == 401  # logged out everywhere
    assert login_as(app, password="another good one")


def test_security_headers_and_no_caching(web):
    app, _ = web
    client = login_as(app)
    response = client.get("/borrowers/B-1")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "SAMEORIGIN"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"


def test_cors_allows_only_the_listed_origin(web):
    app, _ = web
    client = TestClient(app)
    good = client.options("/borrowers", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert good.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert good.headers.get("access-control-allow-credentials") == "true"
    evil = client.options("/borrowers", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in evil.headers


def test_viewing_an_uploaded_file(web):
    app, store = web
    client = login_as(app)
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 200
    doc = client.post("/borrowers/B-1/documents", data={"doc_type": "photo_id"}, files={"file": ("../../my private name.png", png, "image/png")}).json()
    shown = client.get(f"/borrowers/B-1/documents/{doc['document_id']}/file")
    assert shown.status_code == 200 and shown.content == png and shown.headers["content-type"] == "image/png"
    assert "my private name" not in shown.headers["content-disposition"] and shown.headers["x-content-type-options"] == "nosniff"
    assert client.get("/borrowers/B-1/documents/nope/file").status_code == 404
    assert TestClient(app).get(f"/borrowers/B-1/documents/{doc['document_id']}/file").status_code == 401


def test_search_and_dashboard(web):
    app, store = web
    client = login_as(app)
    store.add(Borrower("B-2", "Omar Reyes", 4000.0, 4000.0, 3000.0, ["w2"], email="omar@example.test"))
    assert [b["borrower_id"] for b in client.get("/borrowers?q=quartz").json()["items"]] == ["B-1"]
    assert [b["borrower_id"] for b in client.get("/borrowers?q=OMAR@").json()["items"]] == ["B-2"]
    assert client.get("/borrowers?q=b-").json()["total"] == 2
    assert client.get("/borrowers?q=nobody").json()["total"] == 0
    client.post("/borrowers/B-1/agent/run")
    board = client.get("/dashboard").json()
    assert board["borrowers"] == 2 and board["drafts_pending"] == 1 and board["borrowers_flagged"] >= 1
    assert board["mail"] == "off" and board["outbox"] == {} and board["reminders_due"] == 0


def test_the_built_front_end_is_served_without_hiding_the_api(new_store, tmp_path):
    (tmp_path / "index.html").write_text("<html>the app</html>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "a.js").write_text("console.log(1)")
    store = new_store()
    store.add(Borrower("B-1", "Zelda Quartz", 5000.0, 5000.0, 900.0, []))
    client = TestClient(create_app(store=store, auth=True, frontend_dir=tmp_path))
    assert "the app" in client.get("/").text and client.get("/assets/a.js").status_code == 200
    assert client.get("/health").json() == {"status": "ok"}  # the API still answers first
    assert client.get("/borrowers/B-1").status_code == 401  # and is still protected
    assert client.get("/nothing-here").status_code == 404


def test_create_user_command(new_store, monkeypatch, capsys):
    from app import create_user

    store = new_store()
    monkeypatch.setattr(create_user, "store_from_environment", lambda: store)
    answers = iter([GOOD, GOOD, GOOD, GOOD, GOOD, "different", "short", "short"])
    monkeypatch.setattr(create_user.getpass, "getpass", lambda prompt="": next(answers))
    assert create_user.main(["x", "first@example.test", "First", "admin"]) == 0
    assert store.get_user_by_email("first@example.test").role == "admin"
    assert create_user.main(["x", "first@example.test", "First", "admin"]) == 1 and "already exists" in capsys.readouterr().out
    assert create_user.main(["x", "second@example.test", "Second", "admin"]) == 1 and "different" in capsys.readouterr().out
    assert create_user.main(["x", "third@example.test", "Third", "admin"]) == 1 and "at least" in capsys.readouterr().out
    assert create_user.main(["x", "bad"]) == 2


def test_an_inactive_account_is_refused_even_if_its_session_row_survived(new_store):
    """Second layer: deactivating by changing only the flag (no session clean-up) still locks the person out."""
    store, auth = make(new_store)
    user = auth.create_user("sam@example.test", "Sam", "reviewer", GOOD)
    token = auth.login("sam@example.test", GOOD, NOW).token
    store.update_user(user.user_id, active=False)
    assert auth.user_for_token(token, NOW) is None
