"""The dashboard used to ask the database about every borrower one by one (slow on a remote database).
It now counts in ONE query. These tests prove the count means exactly what it always meant, on every backend."""

from fastapi.testclient import TestClient

from app.auth import Auth
from app.documents import NEEDS_REVIEW, OK, UNREADABLE, DocumentAnalysis
from app.main import create_app
from app.models import Borrower


def person(borrower_id, **changes):
    return Borrower(borrower_id, "Person " + borrower_id, 5000.0, 5000.0, 1000.0, **changes)


def upload(store, borrower_id, readability=OK, needs_review=False):
    return store.add_document(borrower_id, "w2", "w2.pdf", "application/pdf", b"%PDF-x",
                              DocumentAnalysis(readability=readability, needs_review=needs_review))


class FakeExtraction:
    def __init__(self, status):
        self.status, self.model, self.reasons = status, "m", []

    def fields_as_dict(self):
        return {}


def test_counts_only_documents_that_need_a_look(new_store):
    store = new_store()
    store.add_many([person("B-1"), person("B-2"), person("B-3")])
    upload(store, "B-1")                                     # fine
    upload(store, "B-1", NEEDS_REVIEW, True)                 # blurry
    upload(store, "B-2", UNREADABLE, True)                   # unreadable
    doubtful = upload(store, "B-3")
    store.save_extraction("B-3", doubtful.document_id, FakeExtraction("needs_review"))  # the AI's values are doubtful
    failed = upload(store, "B-3")
    store.save_extraction("B-3", failed.document_id, FakeExtraction("failed"))
    good = upload(store, "B-3")
    store.save_extraction("B-3", good.document_id, FakeExtraction("ok"))                # fine
    assert store.count_flagged_documents() == 4
    assert store.count_flagged_documents({"B-1"}) == 1
    assert store.count_flagged_documents({"B-1", "B-2"}) == 2
    assert store.count_flagged_documents({"B-3"}) == 2
    assert store.count_flagged_documents(set()) == 0          # a person with no files sees zero
    assert store.count_flagged_documents({"B-404"}) == 0


def test_the_dashboard_shows_the_same_number_and_only_a_members_own(new_store):
    store = new_store()
    Auth(store).create_user("boss@example.test", "Boss", "admin", "correct horse battery")
    store.add(person("SAMPLE"))
    upload(store, "SAMPLE", UNREADABLE, True)
    app = create_app(store=store, auth=True, frontend_dir=None)
    ann = TestClient(app)
    assert ann.post("/auth/signup", json={"email": "ann@example.test", "name": "Ann", "password": "correct horse battery"}).status_code == 201
    mine = ann.post("/borrowers", json={"borrower_id": "x", "name": "Mine", "stated_monthly_income": 1, "documented_monthly_income": 1, "monthly_debt_payments": 0}).json()["borrower_id"]
    assert ann.get("/dashboard").json()["documents_needing_review"] == 0     # the shared sample's bad document is not hers
    upload(store, mine, NEEDS_REVIEW, True)
    assert ann.get("/dashboard").json()["documents_needing_review"] == 1
    boss = TestClient(app)
    boss.post("/auth/login", json={"email": "boss@example.test", "password": "correct horse battery"})
    assert boss.get("/dashboard").json()["documents_needing_review"] == 2   # staff see everyone's


# ---- the shared AI budget (a public site must not let strangers drain the model quota) ----
import pytest  # noqa: E402

from app.llm import BudgetedLlm, LlmError, with_budget  # noqa: E402


class CountingLlm:
    model = "fake"

    def __init__(self):
        self.calls = 0

    def complete_json(self, system, user, schema):
        self.calls += 1
        return "{}"


def test_the_budget_stops_calls_after_the_limit_and_refills_after_an_hour():
    now = [0.0]
    inner = CountingLlm()
    budgeted = BudgetedLlm(inner, per_hour=3, clock=lambda: now[0])
    for _ in range(3):
        budgeted.complete_json("s", "u", {})
    with pytest.raises(LlmError, match="hourly limit"):
        budgeted.complete_json("s", "u", {})
    assert inner.calls == 3                      # the refused call never reached the model service
    now[0] = 3601.0                              # an hour later the budget is back
    assert budgeted.complete_json("s", "u", {}) == "{}"
    assert budgeted.model == "fake"


def test_with_budget_defaults_and_switches(monkeypatch):
    inner = CountingLlm()
    monkeypatch.delenv("MORTGAGEMATE_LLM_PER_HOUR", raising=False)
    assert isinstance(with_budget(inner), BudgetedLlm)
    assert with_budget(None) is None                    # AI off stays off
    monkeypatch.setenv("MORTGAGEMATE_LLM_PER_HOUR", "0")
    assert with_budget(inner) is inner                  # 0 = no cap (private use)
    monkeypatch.setenv("MORTGAGEMATE_LLM_PER_HOUR", "garbage")
    assert isinstance(with_budget(inner), BudgetedLlm)  # a typo falls back to the safe default
