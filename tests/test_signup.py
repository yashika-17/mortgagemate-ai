"""Sprint 12: anyone can sign up, but a self-signed-up "member" sees ONLY their own files and never sends real e-mail."""

import pytest
from fastapi.testclient import TestClient

from app.auth import Auth
from app.main import MEMBER_BORROWER_LIMIT, SIGNUPS_PER_HOUR, create_app
from app.models import Borrower
from app.outbox import enqueue_for_draft
from app.store import MessageDraft

GOOD = "correct horse battery"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 200
BODY = "Hello Zelda,\n\nPlease send your latest pay stub.\n\nThank you"


class SpyMailer:
    def __init__(self):
        self.sent = []

    def send(self, email):
        self.sent.append(email)


def fake_ocr(_png: bytes) -> str:
    return ""


@pytest.fixture
def world(new_store):
    store = new_store()
    mailer = SpyMailer()
    Auth(store).create_user("boss@example.test", "Boss", "admin", GOOD)
    Auth(store).create_user("rev@example.test", "Rita Reviewer", "reviewer", GOOD)
    store.add(Borrower("SAMPLE-1", "Shared Sample", 5000.0, 5000.0, 1000.0, email="shared@example.test"))
    app = create_app(store=store, auth=True, mailer=mailer, ocr=fake_ocr, allowed_domains=None, frontend_dir=None)
    return app, store, mailer


def signup(app, email="ann@example.test", name="Ann", password=GOOD) -> TestClient:
    client = TestClient(app)
    response = client.post("/auth/signup", json={"email": email, "name": name, "password": password})
    assert response.status_code == 201, response.text
    return client


def login(app, email, password=GOOD) -> TestClient:
    client = TestClient(app)
    assert client.post("/auth/login", json={"email": email, "password": password}).status_code == 200
    return client


def new_file(client, name="Mia Test", email="") -> str:
    response = client.post("/borrowers", json={"borrower_id": "x", "name": name, "stated_monthly_income": 5000, "documented_monthly_income": 5000, "monthly_debt_payments": 1000, "email": email})
    assert response.status_code == 201, response.text
    return response.json()["borrower_id"]


# ---- signing up -------------------------------------------------------------------
def test_sign_up_creates_a_member_and_logs_them_in(world):
    app, store, _ = world
    client = signup(app)
    me = client.get("/auth/me").json()["user"]
    assert me["role"] == "member" and me["email"] == "ann@example.test"
    assert store.get_user_by_email("ann@example.test").password_hash != GOOD
    # and they can log in again later, like on any website
    client.post("/auth/logout")
    assert client.get("/auth/me").status_code == 401
    assert login(app, "ann@example.test").get("/auth/me").status_code == 200


def test_nobody_can_choose_their_own_role_at_sign_up(world):
    app, _, _ = world
    response = TestClient(app).post("/auth/signup", json={"email": "evil@example.test", "name": "Eve", "password": GOOD, "role": "admin"})
    assert response.status_code == 422


@pytest.mark.parametrize("body, status", [
    ({"email": "not-an-email", "name": "A", "password": GOOD}, 422),
    ({"email": "a@example.test", "name": " ", "password": GOOD}, 422),
    ({"email": "a@example.test", "name": "A", "password": "short"}, 422),
])
def test_bad_sign_ups_are_refused(world, body, status):
    app, store, _ = world
    before = len(store.list_users())
    assert TestClient(app).post("/auth/signup", json=body).status_code == status
    assert len(store.list_users()) == before


def test_an_e_mail_can_only_sign_up_once_ignoring_capitals(world):
    app, _, _ = world
    signup(app, "ann@example.test")
    again = TestClient(app).post("/auth/signup", json={"email": "ANN@example.test", "name": "Other", "password": GOOD})
    assert again.status_code == 409
    assert TestClient(app).post("/auth/signup", json={"email": "boss@example.test", "name": "Hijack", "password": GOOD}).status_code == 409


def test_sign_up_can_be_switched_off(new_store):
    app = create_app(store=new_store(), auth=True, allow_signup=False, frontend_dir=None)
    assert TestClient(app).post("/auth/signup", json={"email": "a@example.test", "name": "A", "password": GOOD}).status_code == 403


def test_bots_cannot_create_unlimited_accounts(world):
    app, _, _ = world
    for number in range(SIGNUPS_PER_HOUR):
        assert TestClient(app).post("/auth/signup", json={"email": f"bot{number}@example.test", "name": "Bot", "password": GOOD}).status_code == 201
    assert TestClient(app).post("/auth/signup", json={"email": "one-too-many@example.test", "name": "Bot", "password": GOOD}).status_code == 429


# ---- data separation ----------------------------------------------------------------
def test_a_member_sees_only_their_own_files(world):
    app, _, _ = world
    ann, bob = signup(app, "ann@example.test", "Ann"), signup(app, "bob@example.test", "Bob")
    ann_file = new_file(ann, "Ann's applicant")
    bob_file = new_file(bob, "Bob's applicant")
    assert [b["borrower_id"] for b in ann.get("/borrowers").json()["items"]] == [ann_file]
    assert [b["borrower_id"] for b in bob.get("/borrowers").json()["items"]] == [bob_file]
    assert ann.get("/borrowers?q=Bob").json()["total"] == 0  # search cannot find other people's files
    assert ann.get("/dashboard").json()["borrowers"] == 1


def test_a_member_cannot_open_anybody_elses_file_by_guessing_the_id(world):
    app, _, _ = world
    ann, bob = signup(app, "ann@example.test", "Ann"), signup(app, "bob@example.test", "Bob")
    bobs = new_file(bob)
    doc = bob.post(f"/borrowers/{bobs}/documents", data={"doc_type": "photo_id"}, files={"file": ("id.png", PNG, "image/png")}).json()
    draft_id = bob.post(f"/borrowers/{bobs}/agent/run").json()["draft"]["draft_id"]
    base = f"/borrowers/{bobs}"
    doc_url = f"{base}/documents/{doc['document_id']}"

    # every way in answers 404 ("does not exist"), the same as for a file that really does not exist
    for method, url in [("get", base), ("get", f"{base}/review"), ("get", f"{base}/documents"), ("get", f"{doc_url}/file"),
                        ("get", f"{doc_url}/text"), ("get", f"{doc_url}/fields"), ("get", f"{doc_url}/extract/preview"),
                        ("post", f"{doc_url}/extract"), ("delete", doc_url), ("post", f"{base}/agent/run"),
                        ("get", f"/drafts/{draft_id}"), ("post", f"/drafts/{draft_id}/approve"), ("post", f"/drafts/{draft_id}/reject")]:
        body = {"json": {"reason": "x"}} if url.endswith("reject") else {"json": {}} if url.endswith("approve") else {}
        response = getattr(ann, method)(url, **body)
        assert response.status_code == 404, (method, url, response.status_code)
    assert ann.post(f"{base}/documents", data={"doc_type": "photo_id"}, files={"file": ("id.png", PNG, "image/png")}).status_code == 404
    # ...and nothing was changed by those attempts
    assert bob.get(f"{doc_url}/file").content == PNG
    assert bob.get(f"/drafts/{draft_id}").json()["status"] == "pending"


def test_drafts_and_the_outbox_are_private_too(world):
    app, _, _ = world
    ann, bob = signup(app, "ann@example.test", "Ann"), signup(app, "bob@example.test", "Bob")
    bobs = new_file(bob)
    draft_id = bob.post(f"/borrowers/{bobs}/agent/run").json()["draft"]["draft_id"]
    bob.post(f"/drafts/{draft_id}/approve", json={})
    assert ann.get("/drafts").json() == [] and len(bob.get("/drafts").json()) == 1
    assert ann.get("/outbox").json() == [] and len(bob.get("/outbox").json()) == 1
    outbox_id = bob.get("/outbox").json()[0]["outbox_id"]
    assert ann.get(f"/outbox/{outbox_id}").status_code == 404
    assert ann.get("/dashboard").json()["drafts_pending"] == 0
    assert ann.get("/summary").json()["total"] == 0


def test_a_member_never_sees_shared_sample_data_but_staff_see_everything(world):
    app, _, _ = world
    ann = signup(app)
    new_file(ann)
    assert ann.get("/borrowers/SAMPLE-1").status_code == 404
    for email in ("boss@example.test", "rev@example.test"):
        staff = login(app, email)
        ids = [b["borrower_id"] for b in staff.get("/borrowers").json()["items"]]
        assert "SAMPLE-1" in ids and len(ids) == 2


def test_a_member_cannot_borrow_a_file_by_choosing_its_id(world):
    app, _, _ = world
    ann = signup(app)
    response = ann.post("/borrowers", json={"borrower_id": "SAMPLE-1", "name": "Clash", "stated_monthly_income": 1, "documented_monthly_income": 1, "monthly_debt_payments": 0})
    assert response.status_code == 201 and response.json()["borrower_id"] != "SAMPLE-1"  # ids are made by the server
    assert login(app, "boss@example.test").get("/borrowers/SAMPLE-1").json()["name"] == "Shared Sample"


def test_a_free_account_has_a_limit_on_files(world):
    app, _, _ = world
    ann = signup(app)
    for _ in range(MEMBER_BORROWER_LIMIT):
        new_file(ann)
    assert ann.post("/borrowers", json={"borrower_id": "x", "name": "N", "stated_monthly_income": 1, "documented_monthly_income": 1, "monthly_debt_payments": 0}).status_code == 409
    assert signup(app, "bob@example.test", "Bob").post("/borrowers", json={"borrower_id": "x", "name": "N", "stated_monthly_income": 1, "documented_monthly_income": 1, "monthly_debt_payments": 0}).status_code == 201


# ---- no real e-mail for members ------------------------------------------------------
def test_a_members_approved_message_is_a_preview_and_is_never_e_mailed(world):
    app, store, mailer = world
    ann = signup(app)
    victim = new_file(ann, email="someone.else@example.com")  # a stranger's address: the classic abuse
    draft_id = ann.post(f"/borrowers/{victim}/agent/run").json()["draft"]["draft_id"]
    assert ann.post(f"/drafts/{draft_id}/approve", json={}).status_code == 200
    item = ann.get("/outbox").json()[0]
    assert item["status"] == "preview" and "Nothing was e-mailed" in item["last_error"]
    assert ann.post("/outbox/process").status_code == 403  # members cannot run the sender
    from app.outbox import process_outbox
    process_outbox(store, mailer, None)  # even the background worker leaves it alone
    assert mailer.sent == []


def test_a_crash_between_approval_and_queueing_still_cannot_e_mail_for_a_member(world):
    """The worker re-queues approved drafts it finds; for a member that must still be a preview."""
    app, store, mailer = world
    ann = signup(app)
    file_id = new_file(ann, email="stranger@example.com")
    draft = store.decide_draft(store.save_draft(MessageDraft(borrower_id=file_id, subject="S", body=BODY, original_body=BODY, written_by="template", gaps=[])).draft_id, "approved", "Ann")
    from app.outbox import process_outbox
    process_outbox(store, mailer, None)
    assert mailer.sent == [] and store.list_outbox()[0].status == "preview" and store.list_outbox()[0].draft_id == draft.draft_id


def test_staff_messages_are_still_really_sent(world):
    app, store, mailer = world
    rita = login(app, "rev@example.test")
    send_to = rita.post("/borrowers", json={"borrower_id": "R-1", "name": "Zelda", "stated_monthly_income": 5000, "documented_monthly_income": 5000, "monthly_debt_payments": 1000, "email": "zelda@example.test"}).json()["borrower_id"]
    draft_id = rita.post(f"/borrowers/{send_to}/agent/run").json()["draft"]["draft_id"]
    rita.post(f"/drafts/{draft_id}/approve", json={})
    assert rita.post("/outbox/process").status_code == 200
    assert [m.to_address for m in mailer.sent] == ["zelda@example.test"]


# ---- what members may not do ------------------------------------------------------------
def test_members_are_kept_out_of_staff_and_admin_features(world):
    app, _, _ = world
    ann = signup(app)
    assert ann.get("/users").status_code == 403
    assert ann.post("/users", json={"email": "x@example.test", "name": "X", "role": "admin", "password": GOOD}).status_code == 403
    assert ann.post("/reminders/run").status_code == 403
    assert ann.patch("/users/anything", json={"role": "admin"}).status_code == 403
    status = ann.get("/mail/status").json()
    assert status["from"] is None and "preview" in status["sending"]  # the admin's mail account is not revealed
    assert "preview" not in login(app, "boss@example.test").get("/mail/status").json()["sending"]  # staff still get the real status


def test_an_admin_can_promote_a_member_and_cannot_demote_themselves(world):
    app, store, _ = world
    signup(app)
    boss = login(app, "boss@example.test")
    ann_id = store.get_user_by_email("ann@example.test").user_id
    boss_id = store.get_user_by_email("boss@example.test").user_id
    assert boss.patch(f"/users/{ann_id}", json={"role": "reviewer"}).json()["role"] == "reviewer"
    assert login(app, "ann@example.test").get("/borrowers/SAMPLE-1").status_code == 200  # now sees the shared files
    assert boss.patch(f"/users/{boss_id}", json={"role": "member"}).status_code == 409
    assert boss.patch(f"/users/{ann_id}", json={"role": "superuser"}).status_code == 422


def test_sign_up_is_the_only_new_open_door(world):
    """Anonymous visitors still get 401 everywhere except the public paths."""
    app, _, _ = world
    anonymous = TestClient(app)
    assert anonymous.get("/borrowers").status_code == 401
    assert anonymous.get("/dashboard").status_code == 401
    assert anonymous.post("/auth/signup", json={}).status_code == 422  # reachable, but validates
