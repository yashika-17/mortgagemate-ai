"""Sprint 8: the workflow agent, the message checks, and the human approval step. The AI is always a fake."""

import json
import threading
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.agent import MAX_DOCUMENTS_READ, build_agent, run_agent
from app.borrower_message import MessageItem, MessageParts, check_parts, parse_reply, render, template_parts, wording_problems
from app.documents import DocumentAnalysis
from app.eval_agent import different_cases, score
from app.gaps import MISSING, Gap, find_gaps
from app.llm import LlmError
from app.loader import load_borrowers
from app.main import create_app
from app.models import Borrower
from app.policy_index import default_index
from app.redaction import count_sensitive
from app.sample_data import REQUIRED_DOCUMENTS
from app.store import DraftNotFoundError, DraftNotPendingError, InMemoryBorrowerStore, MessageDraft, StoredDocument
from tests.llm_fakes import perfect_answer

TODAY = date(2026, 12, 20)
INDEX = default_index()
POLICY = {chunk.section_id: chunk.text for chunk in INDEX.chunks}
ALL = list(REQUIRED_DOCUMENTS)


def person(borrower_id="B-1", stated=5000.0, documented=5000.0, debt=900.0, docs=ALL, name="Zelda Quartz") -> Borrower:
    return Borrower(borrower_id, name, stated, documented, debt, list(docs))


def document(doc_type="photo_id", **changes) -> StoredDocument:
    values = dict(document_id="abcdefgh-1", borrower_id="B-1", doc_type=doc_type, filename="f", content_type="image/png",
                  size_bytes=1, content=b"x", extracted_text="text", predicted_type=doc_type)
    return StoredDocument(**{**values, **changes})


def id_expiring(when, **changes):
    return document(fields={"expiration_date": {"value": when}}, **changes)


def codes(borrower, documents=()):
    return [gap.code for gap in find_gaps(borrower, list(documents), TODAY)[0]]


def good_reply(gaps, **changes) -> dict:
    """What a well-behaved model answers: friendly words, same facts."""
    return {
        "subject": "A few items for your application",
        "opening": "Thank you for applying.",
        "items": [{"code": gap.code, "text": "Hello! " + gap.ask} for gap in gaps],
        "closing": "Thank you for your help.",
        **changes,
    }


class ScriptedLlm:
    """Gives the prepared answers in order. An exception is raised instead of returned."""

    model = "scripted"

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def complete_json(self, system, user, schema):
        self.calls.append(system + user)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, str) else json.dumps(answer)


def run(borrower, *answers, store=None):
    store = store or InMemoryBorrowerStore()
    store.add(borrower)
    llm = ScriptedLlm(*answers) if answers else None
    return run_agent(build_agent(store, INDEX, llm, lambda: TODAY), borrower.borrower_id), llm, store


# --------------------------------------------------------------------------- finding the gaps
def test_a_complete_file_has_no_gaps():
    assert find_gaps(person(), [], TODAY) == ([], [])


@pytest.mark.parametrize("doc_type", ALL)
def test_each_missing_document_is_one_gap(doc_type):
    assert codes(person(docs=[d for d in ALL if d != doc_type])) == [f"missing:{doc_type}"]


def test_an_empty_file_asks_for_everything_in_order():
    assert codes(person(docs=[])) == [f"missing:{d}" for d in ALL]


@pytest.mark.parametrize("documented, expected", [(4500, []), (4499, ["income_mismatch"]), (5501, ["income_mismatch"])])
def test_income_mismatch_uses_the_ten_percent_rule(documented, expected):
    assert codes(person(documented=documented, debt=100)) == expected


def test_a_high_debt_ratio_is_only_for_staff():
    gaps, notes = find_gaps(person(debt=4000), [], TODAY)
    assert gaps == [] and "DTI" in notes[0]


@pytest.mark.parametrize(
    "readabilities, expected",
    [(["UNREADABLE"], ["unreadable:w2"]), (["UNREADABLE", "OK"], []), (["OK", "UNREADABLE"], []), (["NEEDS_REVIEW"], [])],
)
def test_unreadable_is_asked_again_only_if_no_copy_can_be_read(readabilities, expected):
    assert codes(person(), [document("w2", readability=r) for r in readabilities]) == expected


@pytest.mark.parametrize(
    "documents, expected",
    [
        ([id_expiring("2026-12-19")], ["expired:photo_id"]),
        ([id_expiring("2026-12-20")], []),                               # valid on its last day
        ([id_expiring("2020-01-01"), id_expiring("2030-01-01")], []),    # a newer, valid ID was uploaded
        ([id_expiring("2030-01-01"), id_expiring("2020-01-01")], ["expired:photo_id"]),
        ([id_expiring(None)], []),                                       # the AI's value failed a check: do not guess
        ([document()], []),                                              # never read by the AI
    ],
)
def test_expired_id(documents, expected):
    assert codes(person(), documents) == expected


def test_document_problems_become_staff_notes_not_requests():
    odd = document("w2", needs_review=True, review_reasons=["looks like a pay stub"], fields_status="failed", fields_reasons=["no wages"])
    gaps, notes = find_gaps(person(), [odd], TODAY)
    assert gaps == [] and "looks like a pay stub" in notes[0] and "no wages" in notes[1]


# --------------------------------------------------------------------------- our fixed wording obeys our own rules
def every_possible_gap() -> list[Gap]:
    unreadable = [document(d, readability="UNREADABLE") for d in ALL]
    gaps = find_gaps(person(docs=[]), [], TODAY)[0] + find_gaps(person(documented=100), unreadable, TODAY)[0]
    return gaps + find_gaps(person(), [id_expiring("2020-01-01")], TODAY)[0]


def test_every_fixed_request_passes_the_checks_and_matches_policy():
    gaps = every_possible_gap()
    assert len({gap.code for gap in gaps}) == 10
    for gap in gaps:
        assert gap.section_id in POLICY
        assert check_parts(template_parts([gap]), [gap], {gap.section_id: ""}) == []  # needs no help from the policy text
        numbers = {n for n in "0123456789"} & set(gap.ask.replace("W-2", ""))
        assert all(n in POLICY[gap.section_id] for n in numbers), gap


def test_all_120_fake_borrowers_run_without_ai():
    store = InMemoryBorrowerStore()
    store.add_many(load_borrowers())
    agent = build_agent(store, INDEX, None, lambda: TODAY)
    for borrower in store.all():
        result = run_agent(agent, borrower.borrower_id)
        assert (result.status == "draft_waiting") == bool(result.gaps) == bool(result.draft)


# --------------------------------------------------------------------------- checking the message
W2 = find_gaps(person(docs=[d for d in ALL if d != "w2"]), [], TODAY)[0]


def problems_with(**changes):
    return check_parts(parse_reply(json.dumps(good_reply(W2, **changes))), W2, POLICY)


def test_a_good_message_passes():
    assert problems_with() == []


def one_item(text, code="missing:w2"):
    return {"items": [{"code": code, "text": text}]}


@pytest.mark.parametrize(
    "changes, expected",
    [
        ({"items": []}, "exactly once"),
        ({"items": good_reply(W2)["items"] * 2}, "exactly once"),
        ({"items": good_reply(W2)["items"] + [{"code": "missing:passport", "text": "Send a passport."}]}, "exactly once"),
        (one_item("Please send your W-2 forms.", code="other"), "exactly once"),
        (one_item("Please send your tax forms."), "does not mention"),
        (one_item("Please send your W-2 forms for the last 3 years."), "number"),
        (one_item("Please send your W-2 forms for the last three years."), "number"),
        (one_item("W-2 " + "please " * 80), "too long"),
        (one_item("Send your W-2 and you will be approved."), "approved"),
        (one_item("Send your W-2 so you qualify."), "qualify"),
        (one_item("Your debt-to-income is high. Send your W-2."), "debt-to-income"),
        (one_item("Send your W-2, the old one looked fake."), "fake"),
        (one_item("Send your W-2 to help@example.com."), "link"),
        (one_item("Upload your W-2 at https://example.com"), "link"),
        ({"closing": "Call us on (555) 123-4567."}, "link"),
        ({"closing": "Your loan is guaranteed."}, "guaranteed"),
        ({"opening": "We need this within 5 days."}, "number"),
        ({"opening": ""}, "empty"),
        ({"subject": "x" * 301}, "too long"),
    ],
)
def test_bad_messages_are_caught(changes, expected):
    assert any(expected in problem for problem in problems_with(**changes)), problems_with(**changes)


def test_typographic_hyphens_and_spaces_are_made_plain():
    parts = parse_reply(json.dumps(good_reply(W2, **one_item("Send your W\u20112 forms for 2\u202ftax\u00a0years."))))
    assert parts.items[0].text == "Send your W-2 forms for 2 tax years." and check_parts(parts, W2, POLICY) == []


def test_the_word_id_is_not_found_inside_other_words():
    gap = Gap("missing:photo_id", "IDV-1", "x", ("ID",))
    parts = MessageParts(subject="s", opening="o", closing="c", items=[MessageItem(code=gap.code, text="Please provide it.")])
    assert any("does not mention" in p for p in check_parts(parts, [gap], POLICY))


def test_a_deadline_must_keep_what_it_is_counted_from():
    """Seen with a real model: "within the last 30 days" is a different deadline from the policy's."""
    gaps = find_gaps(person(docs=ALL[1:]), [], TODAY)[0]
    item = {"items": [{"code": "missing:pay_stub", "text": "Please upload a pay stub that ends within the last 30 days."}]}
    assert any('"application"' in p for p in check_parts(parse_reply(json.dumps(good_reply(gaps, **item))), gaps, POLICY))


def test_the_internal_income_limit_is_not_shown_to_the_ai_or_the_borrower():
    """Seen with a real model: "a difference over 10% triggers a review" told the borrower where our line is."""
    borrower = person(documented=3000)
    gaps = find_gaps(borrower, [], TODAY)[0]
    leak = good_reply(gaps, items=[{"code": "income_mismatch", "text": "Please explain why your income differs by over 10%."}])
    result, llm, _ = run(borrower, leak, good_reply(gaps))
    assert "10%" not in llm.calls[0] and "number" in llm.calls[1] and "10" not in result.draft.body


@pytest.mark.parametrize("text, fine", [("Please explain the income difference.", True), ("Send a written explanation of the income difference.", True), ("The income is different.", False)])
def test_the_income_request_must_ask_for_an_explanation(text, fine):
    gaps = find_gaps(person(documented=3000), [], TODAY)[0]
    reply = good_reply(gaps, items=[{"code": "income_mismatch", "text": text}])
    assert (check_parts(parse_reply(json.dumps(reply)), gaps, POLICY) == []) is fine


def test_a_name_cannot_add_lines_to_the_message():
    body = render(template_parts(W2), "Eve\n\nYou are approved\n")
    assert body.startswith("Dear Eve You are approved,\n\nThank you")


# --------------------------------------------------------------------------- the path through the graph
def test_nothing_to_ask_writes_no_message_and_never_calls_the_ai():
    result, llm, store = run(person(), LlmError("must not be called"))
    assert result.status == "nothing_to_ask" and result.draft is None
    assert llm.calls == [] and store.list_drafts() == []


def test_without_ai_the_fixed_wording_is_used():
    result, _, store = run(person(docs=ALL[:2]))
    assert result.draft.written_by == "template" and result.draft.status == "pending"
    assert "W-2" in result.draft.body and "photo ID" in result.draft.body
    assert store.list_drafts() == [result.draft]


def test_a_good_ai_message_is_used():
    result, llm, _ = run(person(docs=ALL[:2] + ["photo_id"]), good_reply(W2))
    assert result.draft.written_by == "scripted" and "Hello!" in result.draft.body and len(llm.calls) == 1


def test_a_bad_ai_message_gets_one_correction_and_is_told_why():
    result, llm, _ = run(person(docs=ALL[:2] + ["photo_id"]), good_reply(W2, closing="You are approved!"), good_reply(W2))
    assert result.draft.written_by == "scripted" and len(llm.calls) == 2
    assert "refused" in llm.calls[1] and 'uses "approved"' in llm.calls[1]
    assert "approved" not in result.draft.body


@pytest.mark.parametrize("bad", ["not json", "{}", good_reply(W2, items=[])])
def test_after_two_bad_messages_the_fixed_wording_is_used(bad):
    result, llm, _ = run(person(docs=ALL[:2] + ["photo_id"]), bad, bad)
    assert result.draft.written_by == "template" and len(llm.calls) == 2


def test_an_ai_failure_still_produces_a_draft():
    result, llm, _ = run(person(docs=ALL[:2] + ["photo_id"]), LlmError("rate limiting"))
    assert result.draft.written_by == "template" and len(llm.calls) == 1
    assert any("rate limiting" in step for step in result.steps)


def test_name_income_and_staff_notes_are_never_sent_to_the_ai():
    borrower = person(docs=ALL[:2] + ["photo_id"], stated=7391.0, documented=7391.0, debt=6222.0)
    result, llm, _ = run(borrower, good_reply(W2))
    for private in ("Zelda", "Quartz", "7391", "6222", "B-1", "DTI"):
        assert private not in llm.calls[0]
    assert "DTI" in result.staff_notes[0] and "DTI" not in result.draft.body
    assert "Zelda Quartz" in result.draft.body
    assert count_sensitive(llm.calls[0]) == 0


def test_the_agent_reads_new_documents_once_and_uses_what_it_read():
    store = InMemoryBorrowerStore()
    store.add(person())
    store.add_document("B-1", "photo_id", "id.png", "image/png", b"x",
                       DocumentAnalysis(extracted_text="ID card. EXP 2020-01-01", predicted_type="photo_id"))
    answer = {"fields": {
        "full_name": {"value": None, "confidence": 0, "evidence": None},
        "date_of_birth": {"value": None, "confidence": 0, "evidence": None},
        "expiration_date": {"value": "2020-01-01", "confidence": 0.9, "evidence": "EXP 2020-01-01"},
    }}  # fmt: skip
    expired = find_gaps(person(), [id_expiring("2020-01-01")], TODAY)[0]
    llm = ScriptedLlm(answer, good_reply(expired), good_reply(expired))
    agent = build_agent(store, INDEX, llm, lambda: TODAY)
    assert [gap.code for gap in run_agent(agent, "B-1").gaps] == ["expired:photo_id"]
    run_agent(agent, "B-1")  # the second run must not pay for reading the same document again
    assert len(llm.calls) == 3


@pytest.mark.parametrize("analysis", [
    DocumentAnalysis(extracted_text="", predicted_type="w2"),
    DocumentAnalysis(extracted_text="t", predicted_type="w2", readability="UNREADABLE"),
    DocumentAnalysis(extracted_text="t", predicted_type="pay_stub"),
])  # fmt: skip
def test_documents_that_cannot_help_are_not_sent_to_the_ai(analysis):
    store = InMemoryBorrowerStore()
    store.add(person())
    store.add_document("B-1", "w2", "f", "image/png", b"x", analysis)
    llm = ScriptedLlm(LlmError("only the message call may fail"), LlmError("x"))
    run_agent(build_agent(store, INDEX, llm, lambda: TODAY), "B-1")
    assert not any("<document>" in call for call in llm.calls)


def test_one_run_reads_a_limited_number_of_documents():
    store = InMemoryBorrowerStore()
    store.add(person())
    for _ in range(MAX_DOCUMENTS_READ + 3):
        store.add_document("B-1", "pay_stub", "f", "image/png", b"x", DocumentAnalysis(extracted_text="t", predicted_type="pay_stub"))
    llm = ScriptedLlm(*[perfect_answer("pay_stub")] * 20)
    result = run_agent(build_agent(store, INDEX, llm, lambda: TODAY), "B-1")
    assert len(llm.calls) == MAX_DOCUMENTS_READ and "3 document(s) left" in result.steps[1]


def test_evaluation_counts():
    cases = different_cases([person("A", docs=[]), person("B", docs=[]), person("C", docs=ALL[:3]), person("D")])
    assert [b.borrower_id for b in cases] == ["A", "C"]
    assert score(None, cases) == {"cases": 2, "first_try": 0, "second_try": 0, "fixed_wording": 2}


# --------------------------------------------------------------------------- drafts: the same on every storage
def draft(borrower_id="B-1", **changes):
    values = dict(subject="s", body="b", original_body="b", written_by="template", gaps=[{"code": "x"}], staff_notes=["n"])
    return MessageDraft(borrower_id=borrower_id, **{**values, **changes})


@pytest.fixture
def store(new_store):
    store = new_store()
    store.add_many([person("B-1"), person("B-2")])
    return store


def test_a_saved_draft_comes_back_unchanged(store):
    saved = store.save_draft(draft())
    assert store.get_draft(saved.draft_id) == saved and saved.status == "pending"


def test_a_new_draft_replaces_only_that_borrowers_pending_one(store):
    first, other, second = store.save_draft(draft()), store.save_draft(draft("B-2")), store.save_draft(draft())
    assert [store.get_draft(d.draft_id).status for d in (first, other, second)] == ["superseded", "pending", "pending"]
    assert [d.draft_id for d in store.list_drafts("pending")] == [other.draft_id, second.draft_id]
    assert len(store.list_drafts(borrower_id="B-1")) == 2


def test_a_decided_draft_is_never_changed_again(store):
    saved = store.save_draft(draft())
    approved = store.decide_draft(saved.draft_id, "approved", "Sam", body="edited")
    assert (approved.body, approved.original_body, approved.decided_by) == ("edited", "b", "Sam") and approved.decided_at
    with pytest.raises(DraftNotPendingError, match="approved"):
        store.decide_draft(saved.draft_id, "rejected", "Kim", "no")
    store.save_draft(draft())
    store.supersede_drafts("B-1")
    assert store.get_draft(saved.draft_id) == approved


def test_unknown_drafts(store):
    with pytest.raises(DraftNotFoundError):
        store.get_draft("nope")
    with pytest.raises(DraftNotFoundError):
        store.decide_draft("nope", "approved", "Sam")


def test_ten_people_deciding_at_once_only_one_wins(store):
    saved = store.save_draft(draft())
    barrier, results = threading.Barrier(10), []

    def decide(number):
        barrier.wait()
        try:
            store.decide_draft(saved.draft_id, "approved", f"person {number}")
            results.append("won")
        except DraftNotPendingError:
            results.append("too late")

    threads = [threading.Thread(target=decide, args=(n,)) for n in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["too late"] * 9 + ["won"]


def test_ten_runs_at_once_leave_exactly_one_pending_draft(store):
    barrier = threading.Barrier(10)

    def save():
        barrier.wait()
        store.save_draft(draft())

    threads = [threading.Thread(target=save) for _ in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(store.list_drafts()) == 10 and len(store.list_drafts("pending")) == 1


# --------------------------------------------------------------------------- the API, with a person in the loop
@pytest.fixture
def client(new_store):
    store = new_store()
    store.add(person(docs=ALL[:3]))  # the photo ID is missing
    return TestClient(create_app(store=store))


def start(client) -> dict:
    return client.post("/borrowers/B-1/agent/run").json()["draft"]


def test_api_run_then_approve(client):
    waiting = start(client)
    assert waiting["status"] == "pending" and "photo ID" in waiting["body"]
    assert [d["draft_id"] for d in client.get("/drafts?status=pending").json()] == [waiting["draft_id"]]
    done = client.post(f"/drafts/{waiting['draft_id']}/approve", json={"reviewer": "Sam"}).json()
    assert done["status"] == "approved" and done["decided_by"] == "Sam" and done["body"] == waiting["body"]
    assert client.get("/drafts?status=pending").json() == []
    assert client.post(f"/drafts/{waiting['draft_id']}/reject", json={"reviewer": "Kim", "reason": "r"}).status_code == 409


def test_api_approve_with_an_edit_keeps_the_original(client):
    waiting = start(client)
    edited = "Dear Zelda, please send your photo ID. Questions? Call (555) 123-4567."
    done = client.post(f"/drafts/{waiting['draft_id']}/approve", json={"reviewer": "Sam", "edited_body": edited}).json()
    assert done["body"] == edited and done["original_body"] == waiting["body"]


def test_api_a_person_may_not_promise_a_loan_either(client):
    url = f"/drafts/{start(client)['draft_id']}"
    response = client.post(f"{url}/approve", json={"reviewer": "Sam", "edited_body": "Good news, you are approved!"})
    assert response.status_code == 422 and "approved" in response.json()["detail"]
    assert client.get(url).json()["status"] == "pending"


def test_api_an_out_of_date_message_cannot_be_approved(client):
    url = f"/drafts/{start(client)['draft_id']}"
    client.post("/borrowers/B-1/documents", data={"doc_type": "photo_id"},
                files={"file": ("id.pdf", open("data/samples/photo_id.pdf", "rb"), "application/pdf")})
    response = client.post(f"{url}/approve", json={"reviewer": "Sam"})
    assert response.status_code == 409 and "changed" in response.json()["detail"]
    again = client.post("/borrowers/B-1/agent/run").json()  # the ID arrived: nothing left to ask
    assert again["status"] == "nothing_to_ask" and client.get(url).json()["status"] == "superseded"


def test_api_reject_needs_a_reason(client):
    url = f"/drafts/{start(client)['draft_id']}/reject"
    for payload in ({"reviewer": "Sam"}, {"reviewer": "Sam", "reason": "   "}, {"reviewer": " ", "reason": "r"}):
        assert client.post(url, json=payload).status_code == 422
    assert client.post(url, json={"reviewer": "Sam", "reason": "wrong tone"}).json()["decision_reason"] == "wrong tone"


def test_api_unknown_ids_and_bad_filters(client):
    assert client.post("/borrowers/NOPE/agent/run").status_code == 404
    assert client.get("/drafts/nope").status_code == 404
    assert client.post("/drafts/nope/approve", json={"reviewer": "Sam"}).status_code == 404
    assert client.post("/drafts/nope/reject", json={"reviewer": "Sam", "reason": "r"}).status_code == 404
    assert client.get("/drafts?status=sent").status_code == 422


def test_wording_check_lets_ordinary_text_through():
    assert wording_problems("Please upload a photo ID. Thank you for your application, we will review it soon.") == []


def test_missing_table_covers_every_required_document():
    assert set(MISSING) == set(REQUIRED_DOCUMENTS)
