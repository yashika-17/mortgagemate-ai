"""Sprint 9: e-mail addresses, the outbox, retries, never sending twice, reminders and the signed webhook.

No test sends a real e-mail: mailers are fakes, a folder under tmp_path, or a fake SMTP class.
Every store test runs on every backend (memory, SQLite, and PostgreSQL in CI) through `new_store`.
"""

import json
import smtplib
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.mailer import (
    DEFAULT_ALLOWED_DOMAINS,
    FileMailer,
    OutgoingEmail,
    SendError,
    SmtpMailer,
    allowed_domains_from_environment,
    build_message,
    mailer_from_environment,
    recipient_problem,
)
from app.main import create_app
from app.models import Borrower, InvalidBorrowerError, is_valid_email
from app.outbox import MAX_ATTEMPTS, enqueue_for_draft, iso, process_outbox, retry_delay
from app.reminders import MAX_MESSAGES, REMIND_AFTER_DAYS, due_reminders, run_reminders
from app.store import (
    BorrowerNotFoundError,
    MessageDraft,
    OutboxItem,
    OutboxItemNotFoundError,
    OutboxItemNotRetryableError,
)
from app.webhooks import MAX_AGE_SECONDS, sign, signature_problem
from app.worker import OutboxWorker

DOMAINS = DEFAULT_ALLOWED_DOMAINS
NOW = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
GOOD_BODY = "Hello Zelda,\n\nPlease send your latest pay stub.\n\nThank you"


def person(borrower_id="B-1", email="zelda@example.test", docs=(), **changes) -> Borrower:
    return Borrower(borrower_id, "Zelda Quartz", 5000.0, 5000.0, 900.0, list(docs), email=email, **changes)


def new_draft(borrower_id="B-1", body=GOOD_BODY, **changes) -> MessageDraft:
    return MessageDraft(borrower_id=borrower_id, subject="A few items", body=body, original_body=body, written_by="template", gaps=[], **changes)


def approved_draft(store, borrower_id="B-1", body=GOOD_BODY, **changes) -> MessageDraft:
    """A draft that a person has approved (what the outbox starts from)."""
    draft = store.save_draft(new_draft(borrower_id, body, **changes))
    return store.decide_draft(draft.draft_id, "approved", "Reviewer")


class FakeMailer:
    """Records what it was asked to send. `script` is a list of outcomes, used in order: None = success, or an exception."""

    def __init__(self, *script):
        self.script, self.sent = list(script), []

    def send(self, email: OutgoingEmail) -> None:
        outcome = self.script.pop(0) if self.script else None
        if outcome is not None:
            raise outcome
        self.sent.append(email)


def queued(store, **changes) -> OutboxItem:
    item = OutboxItem(draft_id="d-1", borrower_id="B-1", to_address="zelda@example.test", subject="s", body=GOOD_BODY,
                      next_attempt_at=iso(NOW), **changes)  # fmt: skip
    return store.enqueue_outbox(item)[0]


# ---- e-mail addresses ------------------------------------------------------
@pytest.mark.parametrize("address", ["a@example.com", "first.last+tag@sub.example.org", "x_y@example.test"])
def test_valid_addresses(address):
    assert is_valid_email(address)


@pytest.mark.parametrize(
    "address",
    ["", "no-at-sign", "a@b", "a b@example.com", "a@example.com\r\nBcc: boss@example.com", "a@example.com\n", "@example.com",
     "a@@example.com", "a@example..", "x" * 250 + "@example.com", None, 5],
)  # fmt: skip
def test_invalid_addresses(address):
    assert not is_valid_email(address)


def test_borrower_refuses_a_bad_email_but_allows_none():
    assert person(email="").email == ""
    with pytest.raises(InvalidBorrowerError):
        person(email="a@example.com\r\nBcc: x@example.com")


def test_email_survives_the_store(new_store):
    store = new_store()
    store.add(person(email="zelda@example.org"))
    assert store.get("B-1").email == "zelda@example.org"


# ---- the allow-list and the mailers -----------------------------------------
def test_only_safe_domains_by_default():
    assert recipient_problem("a@example.com", DOMAINS) is None
    assert recipient_problem("A@EXAMPLE.COM", DOMAINS) is None
    assert "allow-list" in recipient_problem("someone@gmail.com", DOMAINS)
    assert "allow-list" in recipient_problem("a@example.com.evil.io", DOMAINS)
    assert "no e-mail address" in recipient_problem("", DOMAINS)
    assert "not valid" in recipient_problem("nonsense", DOMAINS)


def test_real_mail_mode_allows_any_valid_address_unless_the_owner_narrows_it(monkeypatch):
    monkeypatch.delenv("MORTGAGEMATE_ALLOWED_DOMAINS", raising=False)
    monkeypatch.setenv("MORTGAGEMATE_MAIL", "smtp")
    assert allowed_domains_from_environment() is None
    assert recipient_problem("someone@gmail.com", None) is None
    assert "not valid" in recipient_problem("nonsense", None)  # still must be a real-looking address
    assert "no e-mail address" in recipient_problem("", None)
    monkeypatch.setenv("MORTGAGEMATE_ALLOWED_DOMAINS", "bank.com, Gmail.com")
    assert allowed_domains_from_environment() == frozenset({"bank.com", "gmail.com"})
    assert recipient_problem("a@bank.com", frozenset({"bank.com"})) is None
    assert recipient_problem("a@evil.com", frozenset({"bank.com"})) is not None


def test_file_mode_still_refuses_real_domains(monkeypatch):
    monkeypatch.delenv("MORTGAGEMATE_MAIL", raising=False)
    monkeypatch.delenv("MORTGAGEMATE_ALLOWED_DOMAINS", raising=False)
    assert allowed_domains_from_environment() == DEFAULT_ALLOWED_DOMAINS


def test_operator_can_add_a_domain_on_purpose(monkeypatch):
    monkeypatch.setenv("MORTGAGEMATE_ALLOWED_DOMAINS", " My-Test.dev , ,other.test")
    domains = allowed_domains_from_environment()
    assert {"my-test.dev", "other.test"} <= domains and DEFAULT_ALLOWED_DOMAINS <= domains
    assert recipient_problem("a@my-test.dev", domains) is None


def test_file_mailer_writes_one_file_and_a_repeat_overwrites_it(tmp_path):
    mailer = FileMailer(tmp_path / "inbox")
    email = OutgoingEmail("draft-1", "zelda@example.test", "Hello", GOOD_BODY)
    mailer.send(email)
    mailer.send(email)
    files = list((tmp_path / "inbox").glob("*.eml"))
    assert [f.name for f in files] == ["draft-1.eml"]
    text = files[0].read_text()
    assert "To: zelda@example.test" in text and "Please send your latest pay stub." in text
    assert "Message-ID: <draft-1@example.test>" in text


@pytest.mark.parametrize("field", ["to_address", "subject"])
def test_header_injection_is_refused(field, tmp_path):
    values = {"message_id": "d", "to_address": "a@example.test", "subject": "Hi", "body": "x"}
    values[field] += "\r\nBcc: someone@example.com"
    with pytest.raises(SendError) as error:
        FileMailer(tmp_path).send(OutgoingEmail(**values))
    assert not error.value.transient
    assert not list(tmp_path.glob("*"))


def test_overlong_subject_is_refused():
    with pytest.raises(SendError):
        build_message(OutgoingEmail("d", "a@example.test", "x" * 201, "b"), "me@example.test")


def test_file_mailer_disk_problem_is_temporary(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where a folder should be")
    with pytest.raises(SendError) as error:
        FileMailer(blocker / "inbox").send(OutgoingEmail("d", "a@example.test", "s", "b"))
    assert error.value.transient


class FakeSmtp:
    """Stands in for smtplib.SMTP. Class attributes choose what happens."""

    raises = None
    delivered = []
    events = []

    def __init__(self, host, port, timeout=None):
        FakeSmtp.events.append(type(self).__name__)
        if FakeSmtp.raises and isinstance(FakeSmtp.raises, OSError):
            raise FakeSmtp.raises

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        FakeSmtp.events.append("starttls" if context is not None else "starttls-without-checks")

    def login(self, user, password):
        FakeSmtp.events.append(f"login:{user}")

    def send_message(self, message):
        if FakeSmtp.raises and not isinstance(FakeSmtp.raises, OSError):
            raise FakeSmtp.raises
        FakeSmtp.delivered.append(message)


@pytest.fixture
def fake_smtp(monkeypatch):
    FakeSmtp.raises, FakeSmtp.delivered, FakeSmtp.events = None, [], []
    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    monkeypatch.setattr(smtplib, "SMTP_SSL", type("FakeSmtpSsl", (FakeSmtp,), {}))
    return FakeSmtp


EMAIL = OutgoingEmail("d-1", "zelda@example.test", "Hello", GOOD_BODY)


def test_smtp_delivers_encrypted_before_logging_in(fake_smtp):
    SmtpMailer("localhost", 587, username="u@example.test", password="p").send(EMAIL)
    assert len(fake_smtp.delivered) == 1
    assert fake_smtp.events == ["FakeSmtp", "starttls", "login:u@example.test"]  # encryption starts BEFORE the password is sent
    assert fake_smtp.delivered[0]["From"] == "u@example.test"  # From defaults to the account that logs in


def test_smtp_ssl_mode_and_bad_security_value(fake_smtp):
    SmtpMailer("localhost", 465, username="u", password="p", security="ssl").send(EMAIL)
    assert fake_smtp.events[0] == "FakeSmtpSsl" and "starttls" not in fake_smtp.events
    with pytest.raises(ValueError):
        SmtpMailer("localhost", security="plaintext-please")


def test_smtp_sender_can_be_set_separately(fake_smtp):
    SmtpMailer("localhost", username="login@example.test", password="p", sender="Loans <loans@example.test>").send(EMAIL)
    assert fake_smtp.delivered[0]["From"] == "Loans <loans@example.test>"


@pytest.mark.parametrize(
    "problem, transient",
    [
        (OSError("connection refused"), True),
        (smtplib.SMTPServerDisconnected("gone"), True),
        (smtplib.SMTPResponseException(451, b"try later"), True),
        (smtplib.SMTPResponseException(550, b"no such user"), False),
        (smtplib.SMTPRecipientsRefused({"a": (550, b"no")}), False),
        (smtplib.SMTPAuthenticationError(535, b"bad password"), False),
    ],
)  # fmt: skip
def test_smtp_errors_are_sorted_into_temporary_and_permanent(fake_smtp, problem, transient):
    fake_smtp.raises = problem
    with pytest.raises(SendError) as error:
        SmtpMailer("localhost").send(EMAIL)
    assert error.value.transient is transient


def test_mailer_from_environment(monkeypatch, tmp_path):
    monkeypatch.delenv("MORTGAGEMATE_MAIL", raising=False)
    monkeypatch.setenv("MORTGAGEMATE_TEST_INBOX", str(tmp_path))
    assert isinstance(mailer_from_environment(), FileMailer)
    monkeypatch.setenv("MORTGAGEMATE_MAIL", "smtp")
    with pytest.raises(ValueError, match="HOST"):
        mailer_from_environment()
    monkeypatch.setenv("MORTGAGEMATE_SMTP_HOST", "localhost")
    monkeypatch.setenv("MORTGAGEMATE_SMTP_PORT", "1025")
    assert mailer_from_environment().port == 1025
    assert mailer_from_environment().security == "starttls"
    monkeypatch.setenv("MORTGAGEMATE_SMTP_PORT", "465")
    assert mailer_from_environment().security == "ssl"
    monkeypatch.setenv("MORTGAGEMATE_SMTP_USER", "me@example.test")
    with pytest.raises(ValueError, match="PASSWORD"):
        mailer_from_environment()
    monkeypatch.setenv("MORTGAGEMATE_MAIL", "carrier-pigeon")
    with pytest.raises(ValueError):
        mailer_from_environment()


# ---- the store: the outbox rules, on every backend ---------------------------
def test_enqueue_is_idempotent(new_store):
    store = new_store()
    store.add(person())
    first, created_first = store.enqueue_outbox(OutboxItem("d-1", "B-1", "a@example.test", "s", "b"))
    second, created_second = store.enqueue_outbox(OutboxItem("d-1", "B-1", "a@example.test", "s", "b"))
    assert (created_first, created_second) == (True, False)
    assert second.outbox_id == first.outbox_id
    assert len(store.list_outbox()) == 1


def test_enqueue_for_unknown_borrower_fails(new_store):
    with pytest.raises(BorrowerNotFoundError):
        new_store().enqueue_outbox(OutboxItem("d-1", "NOPE", "a@example.test", "s", "b"))


def test_two_enqueues_at_once_make_one_item(new_store):
    store = new_store()
    store.add(person())
    results, barrier = [], threading.Barrier(8)

    def enqueue():
        barrier.wait()
        results.append(store.enqueue_outbox(OutboxItem("d-1", "B-1", "a@example.test", "s", "b"))[1])

    threads = [threading.Thread(target=enqueue) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count(True) == 1 and len(store.list_outbox()) == 1


def test_claim_takes_only_due_queued_items_and_only_once(new_store):
    store = new_store()
    store.add(person())
    item = queued(store)
    store.enqueue_outbox(OutboxItem("d-later", "B-1", "a@example.test", "s", "b", next_attempt_at=iso(NOW + timedelta(hours=1))))
    first = store.claim_outbox(iso(NOW))
    assert [c.outbox_id for c in first] == [item.outbox_id]
    assert first[0].status == "sending" and first[0].attempts == 1
    assert store.claim_outbox(iso(NOW)) == []  # already taken
    assert len(store.claim_outbox(iso(NOW + timedelta(hours=2)))) == 1  # the later one is due by then


def test_claim_respects_the_limit(new_store):
    store = new_store()
    store.add(person())
    for n in range(5):
        store.enqueue_outbox(OutboxItem(f"d-{n}", "B-1", "a@example.test", "s", "b", next_attempt_at=iso(NOW)))
    assert len(store.claim_outbox(iso(NOW), limit=2)) == 2
    assert len(store.claim_outbox(iso(NOW), limit=10)) == 3


def test_ten_workers_claiming_at_once_never_share_an_item(new_store):
    store = new_store()
    store.add(person())
    for n in range(6):
        store.enqueue_outbox(OutboxItem(f"d-{n}", "B-1", "a@example.test", "s", "b", next_attempt_at=iso(NOW)))
    taken, barrier = [], threading.Barrier(10)

    def worker():
        barrier.wait()
        taken.extend(c.outbox_id for c in store.claim_outbox(iso(NOW)))

    threads = [threading.Thread(target=worker) for _ in range(10)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(taken) == 6 and len(set(taken)) == 6  # every item exactly once


def test_only_a_sending_item_can_be_finished(new_store):
    store = new_store()
    store.add(person())
    item = queued(store)
    assert not store.finish_outbox(item.outbox_id, "sent", iso(NOW))  # still "queued"
    store.claim_outbox(iso(NOW))
    assert store.finish_outbox(item.outbox_id, "sent", iso(NOW))
    assert not store.finish_outbox(item.outbox_id, "failed", iso(NOW), "late")  # a decided item stays decided
    done = store.get_outbox(item.outbox_id)
    assert done.status == "sent" and done.sent_at == iso(NOW)


def test_finish_with_retry_sets_the_next_time(new_store):
    store = new_store()
    store.add(person())
    item = queued(store)
    store.claim_outbox(iso(NOW))
    store.finish_outbox(item.outbox_id, "queued", iso(NOW), "busy", iso(NOW + timedelta(minutes=1)))
    again = store.get_outbox(item.outbox_id)
    assert (again.status, again.last_error, again.next_attempt_at) == ("queued", "busy", iso(NOW + timedelta(minutes=1)))
    assert store.claim_outbox(iso(NOW)) == []
    assert len(store.claim_outbox(iso(NOW + timedelta(minutes=2)))) == 1


def test_stuck_sending_items_become_uncertain(new_store):
    store = new_store()
    store.add(person())
    item = queued(store)
    store.claim_outbox(iso(NOW))
    assert store.mark_stuck_outbox(iso(NOW - timedelta(minutes=10))) == 0  # claimed after the cutoff
    assert store.mark_stuck_outbox(iso(NOW + timedelta(minutes=10))) == 1
    stuck = store.get_outbox(item.outbox_id)
    assert stuck.status == "uncertain" and "check" in stuck.last_error
    assert store.claim_outbox(iso(NOW + timedelta(days=1))) == []  # never picked up again by itself


def test_requeue_only_from_failed_or_uncertain(new_store):
    store = new_store()
    store.add(person())
    item = queued(store)
    with pytest.raises(OutboxItemNotRetryableError):
        store.requeue_outbox(item.outbox_id, iso(NOW))  # queued
    store.claim_outbox(iso(NOW))
    with pytest.raises(OutboxItemNotRetryableError):
        store.requeue_outbox(item.outbox_id, iso(NOW))  # sending
    store.finish_outbox(item.outbox_id, "failed", iso(NOW), "no")
    again = store.requeue_outbox(item.outbox_id, iso(NOW), "new@example.test")
    assert (again.status, again.attempts, again.to_address, again.last_error) == ("queued", 0, "new@example.test", "")
    with pytest.raises(OutboxItemNotFoundError):
        store.requeue_outbox("nope", iso(NOW))
    with pytest.raises(OutboxItemNotFoundError):
        store.get_outbox("nope")


def test_list_outbox_filters(new_store):
    store = new_store()
    store.add(person())
    store.add(person("B-2", email=""))
    store.enqueue_outbox(OutboxItem("d-1", "B-1", "a@example.test", "s", "b"))
    store.enqueue_outbox(OutboxItem("d-2", "B-2", "", "s", "b", status="failed"))
    assert len(store.list_outbox()) == 2
    assert [i.borrower_id for i in store.list_outbox("failed")] == ["B-2"]
    assert [i.borrower_id for i in store.list_outbox(borrower_id="B-1")] == ["B-1"]


def test_event_ids_are_remembered_and_can_be_forgotten(new_store):
    store = new_store()
    assert store.record_event("evt-1") is True
    assert store.record_event("evt-1") is False
    store.forget_event("evt-1")
    assert store.record_event("evt-1") is True
    store.forget_event("never-seen")  # harmless


def test_ten_deliveries_of_one_event_count_once(new_store):
    store = new_store()
    results, barrier = [], threading.Barrier(10)

    def deliver():
        barrier.wait()
        results.append(store.record_event("evt-9"))

    threads = [threading.Thread(target=deliver) for _ in range(10)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count(True) == 1


# ---- the worker pass: retries and never sending twice -----------------------
def test_an_approved_draft_is_sent_once(new_store):
    store, mailer = new_store(), FakeMailer()
    store.add(person())
    draft = approved_draft(store)
    enqueue_for_draft(store, draft, DOMAINS, NOW)
    run = process_outbox(store, mailer, DOMAINS, NOW)
    assert run.sent == 1 and len(mailer.sent) == 1
    email = mailer.sent[0]
    assert (email.message_id, email.to_address, email.body) == (draft.draft_id, "zelda@example.test", GOOD_BODY)
    # Running the worker again, and again, sends nothing more.
    for _ in range(3):
        again = process_outbox(store, mailer, DOMAINS, NOW + timedelta(days=1))
        assert again.sent == 0
    assert len(mailer.sent) == 1
    assert store.list_outbox()[0].status == "sent"


def test_enqueuing_twice_still_sends_once(new_store):
    store, mailer = new_store(), FakeMailer()
    store.add(person())
    draft = approved_draft(store)
    for _ in range(3):
        enqueue_for_draft(store, draft, DOMAINS, NOW)
    process_outbox(store, mailer, DOMAINS, NOW)
    assert len(mailer.sent) == 1 and len(store.list_outbox()) == 1


def test_only_approved_drafts_can_be_queued(new_store):
    store = new_store()
    store.add(person())
    pending = store.save_draft(new_draft())
    with pytest.raises(ValueError):
        enqueue_for_draft(store, pending, DOMAINS, NOW)


def test_pending_rejected_and_superseded_drafts_are_never_sent(new_store):
    store, mailer = new_store(), FakeMailer()
    store.add(person())
    store.add(person("B-2", email="b2@example.test"))
    store.add(person("B-3", email="b3@example.test"))
    store.save_draft(new_draft("B-1"))  # stays pending
    rejected = store.save_draft(new_draft("B-2"))
    store.decide_draft(rejected.draft_id, "rejected", "R", "no")
    store.save_draft(new_draft("B-3"))
    store.save_draft(new_draft("B-3"))  # the first becomes superseded
    run = process_outbox(store, mailer, DOMAINS, NOW)
    assert run.sent == 0 and run.newly_queued == 0 and mailer.sent == [] and store.list_outbox() == []


def test_the_edited_text_is_what_is_sent(new_store):
    store, mailer = new_store(), FakeMailer()
    store.add(person())
    draft = store.save_draft(new_draft())
    store.decide_draft(draft.draft_id, "approved", "R", body="Hello Zelda, a person changed this text.")
    process_outbox(store, mailer, DOMAINS, NOW)
    assert mailer.sent[0].body == "Hello Zelda, a person changed this text."


def test_an_approval_that_was_never_queued_is_queued_by_the_worker(new_store):
    """The program stopped between 'approved' and 'queued'. The next pass repairs it."""
    store, mailer = new_store(), FakeMailer()
    store.add(person())
    approved_draft(store)  # note: no enqueue_for_draft call
    assert store.list_outbox() == []
    run = process_outbox(store, mailer, DOMAINS, NOW)
    assert (run.newly_queued, run.sent) == (1, 1)


def test_a_temporary_failure_is_retried_with_growing_pauses(new_store):
    store = new_store()
    mailer = FakeMailer(SendError("busy", True), SendError("busy", True))  # third try works
    store.add(person())
    enqueue_for_draft(store, approved_draft(store), DOMAINS, NOW)

    first = process_outbox(store, mailer, DOMAINS, NOW)
    item = store.list_outbox()[0]
    assert first.retry_later == 1 and item.status == "queued" and item.attempts == 1
    assert item.next_attempt_at == iso(NOW + timedelta(minutes=1)) and item.last_error == "busy"

    assert process_outbox(store, mailer, DOMAINS, NOW + timedelta(seconds=30)).sent == 0  # too early: not tried
    assert len(mailer.script) == 1  # the fake was not even asked

    second = process_outbox(store, mailer, DOMAINS, NOW + timedelta(minutes=1))
    item = store.list_outbox()[0]
    assert second.retry_later == 1 and item.attempts == 2
    assert item.next_attempt_at == iso(NOW + timedelta(minutes=1) + timedelta(minutes=2))

    third = process_outbox(store, mailer, DOMAINS, NOW + timedelta(minutes=10))
    assert third.sent == 1 and store.list_outbox()[0].status == "sent" and len(mailer.sent) == 1


def test_the_pause_doubles_and_is_capped():
    assert [retry_delay(n).total_seconds() for n in (1, 2, 3, 4, 5, 6, 7, 8)] == [60, 120, 240, 480, 960, 1920, 3600, 3600]


def test_giving_up_after_the_maximum_number_of_tries(new_store):
    store = new_store()
    mailer = FakeMailer(*[SendError("down", True)] * 10)
    store.add(person())
    enqueue_for_draft(store, approved_draft(store), DOMAINS, NOW)
    when = NOW
    for _ in range(MAX_ATTEMPTS):
        process_outbox(store, mailer, DOMAINS, when)
        when += timedelta(hours=2)
    item = store.list_outbox()[0]
    assert item.status == "failed" and item.attempts == MAX_ATTEMPTS and "gave up" in item.last_error
    process_outbox(store, mailer, DOMAINS, when + timedelta(days=5))
    assert len(mailer.script) == 10 - MAX_ATTEMPTS  # no further attempts


def test_a_permanent_failure_is_not_retried(new_store):
    store, mailer = new_store(), FakeMailer(SendError("no such mailbox", False))
    store.add(person())
    enqueue_for_draft(store, approved_draft(store), DOMAINS, NOW)
    run = process_outbox(store, mailer, DOMAINS, NOW)
    item = store.list_outbox()[0]
    assert run.failed == 1 and item.status == "failed" and item.attempts == 1 and item.last_error == "no such mailbox"
    assert process_outbox(store, mailer, DOMAINS, NOW + timedelta(days=1)).failed == 0


def test_a_crash_in_the_mailer_does_not_stop_the_other_messages(new_store):
    store, mailer = new_store(), FakeMailer(RuntimeError("bug"))
    for n in (1, 2):
        store.add(person(f"B-{n}", email=f"b{n}@example.test"))
        enqueue_for_draft(store, approved_draft(store, f"B-{n}"), DOMAINS, NOW)
    run = process_outbox(store, mailer, DOMAINS, NOW)
    assert (run.failed, run.sent) == (1, 1)
    assert "RuntimeError" in store.list_outbox("failed")[0].last_error


def test_a_message_found_stuck_after_a_crash_is_never_sent_again_by_itself(new_store):
    """Simulates the program dying after claiming an item: it said "sending" and then nothing."""
    store, mailer = new_store(), FakeMailer()
    store.add(person())
    enqueue_for_draft(store, approved_draft(store), DOMAINS, NOW)
    assert len(store.claim_outbox(iso(NOW))) == 1  # ... and then the program dies here
    assert process_outbox(store, mailer, DOMAINS, NOW + timedelta(minutes=5)).uncertain == 0  # maybe still working
    run = process_outbox(store, mailer, DOMAINS, NOW + timedelta(minutes=11))
    assert run.uncertain == 1 and run.sent == 0 and mailer.sent == []
    assert store.list_outbox()[0].status == "uncertain"
    assert process_outbox(store, mailer, DOMAINS, NOW + timedelta(days=3)).sent == 0 and mailer.sent == []
    # A person checks the inbox, finds nothing, and puts it back on purpose.
    store.requeue_outbox(store.list_outbox()[0].outbox_id, iso(NOW + timedelta(days=3)))
    assert process_outbox(store, mailer, DOMAINS, NOW + timedelta(days=3)).sent == 1 and len(mailer.sent) == 1


def test_with_any_recipient_allowed_a_real_looking_address_is_sent(new_store):
    store, mailer = new_store(), FakeMailer()
    store.add(person(email="real.person@gmail.com"))
    enqueue_for_draft(store, approved_draft(store), None, NOW)
    assert process_outbox(store, mailer, None, NOW).sent == 1
    assert mailer.sent[0].to_address == "real.person@gmail.com"


def test_mail_status_endpoint_shows_the_setup_but_never_the_password(new_store):
    smtp = SmtpMailer("smtp.example.test", 587, username="me@example.test", password="super-secret-pw")
    client = TestClient(create_app(store=new_store(), mailer=smtp, allowed_domains=None))
    status = client.get("/mail/status").json()
    assert status["sending"] == "real e-mail (SMTP)" and status["from"] == "me@example.test"
    assert status["any_recipient_allowed"] is True and "super-secret-pw" not in client.get("/mail/status").text
    off = TestClient(create_app(store=new_store())).get("/mail/status").json()
    assert off["sending"] == "off"


def test_send_test_command(monkeypatch, capsys, fake_smtp):
    from app import send_test

    monkeypatch.setattr(send_test, "load_llm_settings", lambda: None)
    monkeypatch.delenv("MORTGAGEMATE_MAIL", raising=False)
    assert send_test.main(["x", "a@example.test"]) == 1 and "only write a file" in capsys.readouterr().out
    monkeypatch.setenv("MORTGAGEMATE_MAIL", "smtp")
    monkeypatch.setenv("MORTGAGEMATE_SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("MORTGAGEMATE_SMTP_USER", "me@example.test")
    monkeypatch.setenv("MORTGAGEMATE_SMTP_PASSWORD", "pw")
    assert send_test.main(["x", "a@example.test"]) == 0 and "sent from me@example.test" in capsys.readouterr().out
    fake_smtp.raises = smtplib.SMTPAuthenticationError(535, b"bad password")
    assert send_test.main(["x", "a@example.test"]) == 1 and "permanent" in capsys.readouterr().out
    assert send_test.main(["x"]) == 2


def test_a_borrower_without_an_address_is_recorded_as_failed_and_nothing_is_sent(new_store):
    store, mailer = new_store(), FakeMailer()
    store.add(person(email=""))
    item, _ = enqueue_for_draft(store, approved_draft(store), DOMAINS, NOW)
    assert item.status == "failed" and "no e-mail address" in item.last_error
    process_outbox(store, mailer, DOMAINS, NOW)
    assert mailer.sent == []


def test_an_address_outside_the_allow_list_is_never_mailed(new_store):
    store, mailer = new_store(), FakeMailer()
    store.add(person(email="real.person@gmail.com"))
    item, _ = enqueue_for_draft(store, approved_draft(store), DOMAINS, NOW)
    assert item.status == "failed" and "allow-list" in item.last_error
    process_outbox(store, mailer, DOMAINS, NOW)
    assert mailer.sent == []


def test_the_allow_list_is_checked_again_at_the_moment_of_sending(new_store):
    """Even a row that is already queued (queued before the list shrank, or edited in the database) is stopped."""
    store, mailer = new_store(), FakeMailer()
    store.add(person())
    enqueue_for_draft(store, approved_draft(store), DOMAINS, NOW)
    run = process_outbox(store, mailer, frozenset({"example.com"}), NOW)  # example.test no longer allowed
    assert run.failed == 1 and mailer.sent == [] and "allow-list" in store.list_outbox()[0].last_error


def test_forbidden_wording_is_stopped_at_the_moment_of_sending(new_store):
    store, mailer = new_store(), FakeMailer()
    store.add(person())
    store.enqueue_outbox(OutboxItem("d-1", "B-1", "zelda@example.test", "s", "You are approved for the loan!", next_attempt_at=iso(NOW)))
    run = process_outbox(store, mailer, DOMAINS, NOW)
    assert run.failed == 1 and mailer.sent == [] and "wording" in store.list_outbox()[0].last_error


# ---- reminders --------------------------------------------------------------
def sent_message(store, borrower_id="B-1", sent_at=NOW):
    """Make a message that was approved and sent at `sent_at`."""
    draft = approved_draft(store, borrower_id, created_at=iso(sent_at - timedelta(minutes=1)))  # written before it was sent
    item, _ = store.enqueue_outbox(OutboxItem(draft.draft_id, borrower_id, "zelda@example.test", "s", GOOD_BODY, next_attempt_at=iso(sent_at)))
    store.claim_outbox(iso(sent_at))
    store.finish_outbox(item.outbox_id, "sent", iso(sent_at))
    return draft


LATER = NOW + timedelta(days=REMIND_AFTER_DAYS, minutes=1)


def test_a_reminder_is_due_after_three_days_while_documents_are_missing(new_store):
    store = new_store()
    store.add(person())  # no documents on file: there are gaps
    sent_message(store)
    assert due_reminders(store, NOW + timedelta(days=2)) == []
    assert due_reminders(store, LATER) == ["B-1"]


def test_no_reminder_when_there_is_nothing_left_to_ask(new_store):
    from app.gaps import find_gaps
    from app.sample_data import REQUIRED_DOCUMENTS

    store = new_store()
    complete = person(docs=REQUIRED_DOCUMENTS)
    store.add(complete)
    sent_message(store)
    has_gaps = bool(find_gaps(complete, [], LATER.date())[0])
    assert (due_reminders(store, LATER) == ["B-1"]) is has_gaps


def test_no_reminder_while_a_person_is_already_dealing_with_the_file(new_store):
    store = new_store()
    store.add(person())
    sent_message(store, sent_at=datetime.now(timezone.utc) - timedelta(days=10))
    store.save_draft(new_draft())  # a pending draft, newer than the send: a person already has it on their list
    assert due_reminders(store) == []


def test_no_reminder_after_a_person_rejected_the_follow_up(new_store):
    store = new_store()
    store.add(person())
    sent_message(store, sent_at=datetime.now(timezone.utc) - timedelta(days=10))
    draft = store.save_draft(new_draft())
    store.decide_draft(draft.draft_id, "rejected", "R", "do not nag")
    assert due_reminders(store) == []


def test_reminders_stop_after_the_maximum_number_of_messages(new_store):
    store = new_store()
    store.add(person())
    for n in range(MAX_MESSAGES):
        sent_message(store, sent_at=NOW + timedelta(minutes=n))
    assert due_reminders(store, NOW + timedelta(days=30)) == []


def test_nothing_is_due_without_a_sent_message(new_store):
    store = new_store()
    store.add(person())
    approved_draft(store)  # approved but never sent
    assert due_reminders(store, LATER) == []


def test_running_reminders_writes_a_pending_draft_and_sends_nothing(new_store):
    from app.agent import build_agent
    from app.policy_index import default_index

    store, mailer = new_store(), FakeMailer()
    store.add(person())
    long_ago = datetime.now(timezone.utc) - timedelta(days=10)
    sent_message(store, sent_at=long_ago)
    agent = build_agent(store, default_index(), None)
    assert run_reminders(store, agent) == ["B-1"]
    pending = store.list_drafts("pending")
    assert len(pending) == 1 and pending[0].borrower_id == "B-1"
    process_outbox(store, mailer, DOMAINS)
    assert mailer.sent == []  # a reminder waits for a person like every other message
    assert due_reminders(store) == []  # and it is not drafted a second time


# ---- the webhook signature --------------------------------------------------
SECRET = "test-secret-not-real"
BODY = b'{"event_id": "e-1", "borrower_id": "B-1"}'


def test_a_correct_signature_is_accepted():
    now = 1_700_000_000
    assert signature_problem(SECRET, str(now), sign(SECRET, str(now), BODY), BODY, now) is None


@pytest.mark.parametrize(
    "mutate, expected",
    [
        (lambda t, s, b: (t, s, b + b" "), "does not match"),                       # body changed
        (lambda t, s, b: (t, s[:-1] + ("0" if s[-1] != "0" else "1"), b), "does not match"),  # signature changed
        (lambda t, s, b: (t, "", b), "missing"),
        (lambda t, s, b: (None, s, b), "missing"),
        (lambda t, s, b: ("abc", s, b), "not a number"),
        (lambda t, s, b: ("nan", s, b), "too old"),
        (lambda t, s, b: (str(int(t) - MAX_AGE_SECONDS - 5), s, b), "too old"),    # a replayed recording
        (lambda t, s, b: (str(int(t) + MAX_AGE_SECONDS + 5), s, b), "too old"),    # from the future
    ],
)  # fmt: skip
def test_bad_signatures_are_refused(mutate, expected):
    now = 1_700_000_000
    timestamp, signature, body = mutate(str(now), sign(SECRET, str(now), BODY), BODY)
    assert expected in signature_problem(SECRET, timestamp, signature, body, now)


def test_a_signature_made_with_another_secret_is_refused():
    now = 1_700_000_000
    assert signature_problem(SECRET, str(now), sign("other", str(now), BODY), BODY, now)


# ---- the HTTP API, end to end -------------------------------------------------
@pytest.fixture
def web(new_store, tmp_path):
    """An app with a real store, a folder as the test inbox, and a webhook secret."""
    store = new_store()
    store.add(person(email="zelda@example.test"))
    mailer = FileMailer(tmp_path / "inbox")
    app = create_app(store=store, mailer=mailer, webhook_secret=SECRET, allowed_domains=DOMAINS)
    return TestClient(app), store, tmp_path / "inbox"


def signed(client, body: dict, secret=SECRET, timestamp=None):
    raw = json.dumps(body).encode()
    timestamp = str(int(time.time()) if timestamp is None else timestamp)
    return client.post("/webhooks/documents", content=raw, headers={"X-Timestamp": timestamp, "X-Signature": sign(secret, timestamp, raw)})


def test_full_path_agent_approve_send_and_no_second_send(web):
    client, store, inbox = web
    run = client.post("/borrowers/B-1/agent/run").json()
    assert run["status"] == "draft_waiting"
    draft_id = run["draft"]["draft_id"]

    assert client.get("/outbox").json() == []  # nothing queued before a person approves
    approved = client.post(f"/drafts/{draft_id}/approve", json={"reviewer": "Sam"})
    assert approved.status_code == 200
    items = client.get("/outbox").json()
    assert len(items) == 1 and items[0]["status"] == "queued" and items[0]["to_address"] == "zelda@example.test"
    assert not inbox.exists()  # approving sent nothing by itself

    assert client.post("/outbox/process").json()["sent"] == 1
    files = list(inbox.glob("*.eml"))
    assert [f.stem for f in files] == [draft_id]
    assert "Zelda" in files[0].read_text()
    assert client.get("/outbox").json()[0]["status"] == "sent"

    # A second approval click is refused, and processing again sends nothing.
    assert client.post(f"/drafts/{draft_id}/approve", json={"reviewer": "Sam"}).status_code == 409
    assert client.post("/outbox/process").json()["sent"] == 0
    assert len(list(inbox.glob("*.eml"))) == 1 and len(client.get("/outbox").json()) == 1


def test_staff_only_notes_never_reach_the_email(web):
    client, store, inbox = web
    run = client.post("/borrowers/B-1/agent/run").json()
    notes = run["staff_notes"]
    client.post(f"/drafts/{run['draft']['draft_id']}/approve", json={"reviewer": "Sam"})
    client.post("/outbox/process")
    text = next(inbox.glob("*.eml")).read_text()
    assert all(note not in text for note in notes)


def test_rejecting_a_draft_sends_nothing(web):
    client, store, inbox = web
    run = client.post("/borrowers/B-1/agent/run").json()
    client.post(f"/drafts/{run['draft']['draft_id']}/reject", json={"reviewer": "Sam", "reason": "not needed"})
    assert client.get("/outbox").json() == []
    assert client.post("/outbox/process").json()["sent"] == 0 and not inbox.exists()


def test_two_people_approving_at_once_send_one_email(web):
    client, store, inbox = web
    draft_id = client.post("/borrowers/B-1/agent/run").json()["draft"]["draft_id"]
    codes, barrier = [], threading.Barrier(6)

    def approve():
        barrier.wait()
        codes.append(client.post(f"/drafts/{draft_id}/approve", json={"reviewer": "Sam"}).status_code)

    threads = [threading.Thread(target=approve) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(codes) == [200] + [409] * 5
    client.post("/outbox/process")
    assert len(list(inbox.glob("*.eml"))) == 1


def test_process_is_503_without_a_mailer_but_messages_wait_safely(new_store):
    store = new_store()
    store.add(person())
    client = TestClient(create_app(store=store, allowed_domains=DOMAINS))
    draft_id = client.post("/borrowers/B-1/agent/run").json()["draft"]["draft_id"]
    assert client.post(f"/drafts/{draft_id}/approve", json={"reviewer": "Sam"}).status_code == 200
    assert client.post("/outbox/process").status_code == 503
    assert client.get("/outbox").json()[0]["status"] == "queued"


def test_a_borrower_without_an_email_shows_a_clear_reason_and_can_be_fixed(new_store, tmp_path):
    store = new_store()
    store.add(person(email=""))
    client = TestClient(create_app(store=store, mailer=FileMailer(tmp_path), allowed_domains=DOMAINS))
    draft_id = client.post("/borrowers/B-1/agent/run").json()["draft"]["draft_id"]
    client.post(f"/drafts/{draft_id}/approve", json={"reviewer": "Sam"})
    item = client.get("/outbox").json()[0]
    assert item["status"] == "failed" and "no e-mail address" in item["last_error"]

    assert client.post(f"/outbox/{item['outbox_id']}/retry").status_code == 422  # still no address
    assert client.post(f"/outbox/{item['outbox_id']}/retry", json={"to_address": "real@gmail.com"}).status_code == 422
    fixed = client.post(f"/outbox/{item['outbox_id']}/retry", json={"to_address": "zelda@example.test"})
    assert fixed.status_code == 200 and fixed.json()["status"] == "queued"
    assert client.post("/outbox/process").json()["sent"] == 1
    assert len(list(tmp_path.glob("*.eml"))) == 1
    assert client.post(f"/outbox/{item['outbox_id']}/retry", json={"to_address": "zelda@example.test"}).status_code == 409  # already sent
    assert client.post("/outbox/unknown/retry", json={"to_address": "zelda@example.test"}).status_code == 404
    assert client.get("/outbox/unknown").status_code == 404


def test_the_borrower_email_can_be_set_through_the_api(new_store):
    client = TestClient(create_app(store=new_store()))
    payload = {"borrower_id": "N-1", "name": "New Person", "stated_monthly_income": 5000, "documented_monthly_income": 5000,
               "monthly_debt_payments": 900, "email": "new@example.test"}  # fmt: skip
    assert client.post("/borrowers", json=payload).json()["email"] == "new@example.test"
    bad = client.post("/borrowers", json={**payload, "borrower_id": "N-2", "email": "x@example.test\r\nBcc: y@example.test"})
    assert bad.status_code == 422


def test_the_ai_is_never_told_the_email_address(new_store, tmp_path):
    from app.gaps import find_gaps
    from tests.test_agent import ScriptedLlm, good_reply

    store = new_store()
    store.add(person(email="secret.address@example.test"))
    gaps, _ = find_gaps(store.get("B-1"), [], datetime.now().date())
    llm = ScriptedLlm(good_reply(gaps))
    client = TestClient(create_app(store=store, llm=llm, mailer=FileMailer(tmp_path), allowed_domains=DOMAINS))
    assert client.post("/borrowers/B-1/agent/run").status_code == 200
    assert llm.calls and all("secret.address" not in call and "Zelda" not in call for call in llm.calls)


# ---- the webhook over HTTP ------------------------------------------------------
def test_webhook_runs_the_agent_once_and_acknowledges_repeats(web):
    client, store, inbox = web
    first = signed(client, {"event_id": "e-1", "borrower_id": "B-1"})
    assert first.status_code == 200 and first.json() == {"status": "handled", "agent_status": "draft_waiting"}
    assert len(store.list_drafts("pending")) == 1
    draft_id = store.list_drafts("pending")[0].draft_id
    repeat = signed(client, {"event_id": "e-1", "borrower_id": "B-1"})
    assert repeat.json() == {"status": "duplicate", "agent_status": None}
    assert [d.draft_id for d in store.list_drafts("pending")] == [draft_id]  # the draft was not replaced
    assert not inbox.exists()  # a webhook drafts, it never sends


def test_webhook_refuses_forgeries(web):
    client, store, _ = web
    body = {"event_id": "e-1", "borrower_id": "B-1"}
    assert signed(client, body, secret="wrong").status_code == 401
    assert signed(client, body, timestamp=int(time.time()) - 3600).status_code == 401  # a replayed old call
    assert client.post("/webhooks/documents", json=body).status_code == 401  # unsigned
    raw = json.dumps(body).encode()
    ts = str(int(time.time()))
    tampered = client.post("/webhooks/documents", content=raw.replace(b"B-1", b"B-9"), headers={"X-Timestamp": ts, "X-Signature": sign(SECRET, ts, raw)})
    assert tampered.status_code == 401
    assert store.list_drafts() == [] and store.record_event("e-1") is True  # nothing happened, nothing remembered


def test_webhook_needs_a_secret(new_store):
    client = TestClient(create_app(store=new_store()))
    assert client.post("/webhooks/documents", json={}).status_code == 503


def test_webhook_bad_bodies_and_unknown_borrowers(web):
    client, store, _ = web
    assert signed(client, {"event_id": "e-1", "borrower_id": "NOPE"}).status_code == 404
    assert store.record_event("e-1") is True  # the failed call did not use up the event id
    store.forget_event("e-1")
    raw, ts = b"not json", str(int(time.time()))
    bad = client.post("/webhooks/documents", content=raw, headers={"X-Timestamp": ts, "X-Signature": sign(SECRET, ts, raw)})
    assert bad.status_code == 422
    assert signed(client, {"event_id": "", "borrower_id": "B-1"}).status_code == 422
    big = b'{"event_id": "' + b"x" * 20_000 + b'"}'
    assert client.post("/webhooks/documents", content=big, headers={"X-Timestamp": ts, "X-Signature": sign(SECRET, ts, big)}).status_code == 413


def test_a_failed_event_can_be_retried_by_the_sender(new_store, monkeypatch):
    import app.main as main

    store = new_store()
    store.add(person())
    client = TestClient(create_app(store=store, webhook_secret=SECRET, allowed_domains=DOMAINS), raise_server_exceptions=False)
    real = main.run_agent

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(main, "run_agent", boom)
    assert signed(client, {"event_id": "e-7", "borrower_id": "B-1"}).status_code == 500
    monkeypatch.setattr(main, "run_agent", real)
    retry = signed(client, {"event_id": "e-7", "borrower_id": "B-1"})  # same event id: handled now, not ignored
    assert retry.json()["status"] == "handled"


# ---- reminders over HTTP ------------------------------------------------------
def test_reminders_endpoint(new_store):
    store = new_store()
    store.add(person())
    client = TestClient(create_app(store=store, allowed_domains=DOMAINS))
    assert client.post("/reminders/run").json()["drafted"] == []
    sent_message(store, sent_at=datetime.now(timezone.utc) - timedelta(days=5))
    assert client.post("/reminders/run").json()["drafted"] == ["B-1"]
    assert client.post("/reminders/run").json()["drafted"] == []  # already has a pending draft now


# ---- the background worker -----------------------------------------------------
def wait_until(check, seconds=10):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return False


def test_the_background_worker_sends_while_the_server_runs(new_store, tmp_path):
    store = new_store()
    store.add(person())
    mailer = FileMailer(tmp_path / "inbox")
    with TestClient(create_app(store=store, mailer=mailer, allowed_domains=DOMAINS, worker_interval=0.05)) as client:
        draft_id = client.post("/borrowers/B-1/agent/run").json()["draft"]["draft_id"]
        client.post(f"/drafts/{draft_id}/approve", json={"reviewer": "Sam"})
        assert wait_until(lambda: client.get("/outbox").json()[0]["status"] == "sent")
    assert len(list((tmp_path / "inbox").glob("*.eml"))) == 1


def test_the_worker_survives_a_failing_pass_and_stops_cleanly(new_store):
    store = new_store()
    calls = []

    class Exploding:
        def send(self, email):
            calls.append(1)
            raise RuntimeError("boom")

    store.add(person())
    enqueue_for_draft(store, approved_draft(store), DOMAINS)
    worker = OutboxWorker(store, Exploding(), DOMAINS, 0.02)
    worker.start()
    assert wait_until(lambda: calls)
    worker.stop()
    assert not worker._thread.is_alive()
