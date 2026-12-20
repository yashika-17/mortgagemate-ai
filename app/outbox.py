"""The outbox: approved messages become e-mails, with retries and without ever sending twice (Sprint 9).

THE PROBLEM.  "Send an e-mail" can fail halfway: the mail server is down, the program is stopped, two
workers run at once, a person clicks twice. Sending too little loses a message; sending too much e-mails a
borrower twice. So sending is never done inside the click that approves. Instead:

    approve  ->  one row in the OUTBOX (the database allows only one per draft)  ->  a worker sends it

Each outbox item moves through these states (see OutboxItem in store.py):

    queued --claim--> sending --ok--> sent
                         |--temporary problem--> queued (again after a growing pause; 1 min, 2, 4 ...)
                         |--permanent problem, or 5 tries used up--> failed (a person looks)
                         '--program died mid-send--> uncertain (a person checks the inbox; never auto-retried)

WHY "uncertain" AND NOT "just retry"?  If the program dies between the mail server saying "ok" and us
writing "sent", we cannot know whether the message left. Retrying risks a duplicate; not retrying risks a
missing message. For a message to a borrower we choose "at most once" and let a person decide.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.borrower_message import wording_problems
from app.mailer import OutgoingEmail, SendError, recipient_problem
from app.store import MessageDraft, OutboxItem

MAX_ATTEMPTS = 5
FIRST_RETRY_SECONDS = 60
MAX_RETRY_SECONDS = 3600
STUCK_AFTER_SECONDS = 600   # "sending" for more than 10 minutes = the program died


def iso(moment: datetime) -> str:
    """Same text format as utc_now() in store.py, so that times compare correctly as plain text."""
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def retry_delay(attempts_so_far: int) -> timedelta:
    """1 min after the first failure, then 2, 4, 8 ... capped at one hour."""
    return timedelta(seconds=min(FIRST_RETRY_SECONDS * 2 ** (attempts_so_far - 1), MAX_RETRY_SECONDS))


def enqueue_for_draft(store, draft: MessageDraft, allowed_domains: frozenset[str] | None, now: datetime | None = None) -> tuple[OutboxItem, bool]:
    """Put an approved draft in the outbox. Safe to call twice: the second call changes nothing."""
    if draft.status != "approved":
        raise ValueError(f"only an approved draft can be sent, this one is {draft.status}")
    borrower = store.get(draft.borrower_id)
    owner = store.get_user(borrower.owner_id) if borrower.owner_id else None
    item = OutboxItem(
        draft_id=draft.draft_id,
        borrower_id=draft.borrower_id,
        to_address=borrower.email,
        subject=draft.subject,
        body=draft.body,
        next_attempt_at=iso(now or datetime.now(timezone.utc)),
    )
    if owner is not None and owner.role == "member":
        # Someone who signed up by themselves has not proved they own any address, so we never e-mail for them
        # (otherwise anyone could make this system e-mail a stranger). They see the message here instead.
        item.status, item.last_error = "preview", "Demo account: this is what would be sent. Nothing was e-mailed."
        return store.enqueue_outbox(item)
    problem = recipient_problem(borrower.email, allowed_domains)
    if problem:
        # Still recorded (so staff see it in the outbox), but never attempted. Fixing the address and
        # pressing "retry" puts it in the queue.
        item.status, item.last_error = "failed", problem
    return store.enqueue_outbox(item)


@dataclass
class OutboxRun:
    sent: int = 0
    retry_later: int = 0
    failed: int = 0
    uncertain: int = 0       # items found stuck in "sending" during this pass
    newly_queued: int = 0    # approved drafts that had no outbox item yet (the program stopped after approving)


def process_outbox(store, mailer, allowed_domains: frozenset[str] | None, now: datetime | None = None, limit: int = 20) -> OutboxRun:
    """One pass of the worker. Safe to run as often as you like, and from several workers at once."""
    now = now or datetime.now(timezone.utc)
    run = OutboxRun()

    # 1. A previous pass may have died mid-send. Those items go to a person, not back in the queue.
    run.uncertain = store.mark_stuck_outbox(iso(now - timedelta(seconds=STUCK_AFTER_SECONDS)))

    # 2. An approval that was saved but never queued (power cut between the two steps) is queued now.
    for draft in store.list_drafts("approved"):
        _, created = enqueue_for_draft(store, draft, allowed_domains, now)
        run.newly_queued += created

    # 3. Send what is due.
    for item in store.claim_outbox(iso(now), limit):
        _send_one(store, mailer, item, allowed_domains, now, run)
    return run


def _send_one(store, mailer, item: OutboxItem, allowed_domains, now: datetime, run: OutboxRun) -> None:
    # Last-line checks, repeated at the moment of sending (an address or text may have been changed since).
    problem = recipient_problem(item.to_address, allowed_domains)
    if problem is None:
        wording = wording_problems(item.body)
        problem = f"the message wording is not allowed: {'; '.join(wording)}" if wording else None
    if problem:
        store.finish_outbox(item.outbox_id, "failed", iso(now), problem)
        run.failed += 1
        return

    try:
        mailer.send(OutgoingEmail(item.draft_id, item.to_address, item.subject, item.body))
    except SendError as error:
        if error.transient and item.attempts < MAX_ATTEMPTS:
            store.finish_outbox(item.outbox_id, "queued", iso(now), str(error), iso(now + retry_delay(item.attempts)))
            run.retry_later += 1
        else:
            reason = str(error) if not error.transient else f"gave up after {item.attempts} tries: {error}"
            store.finish_outbox(item.outbox_id, "failed", iso(now), reason)
            run.failed += 1
        return
    except Exception as error:  # a bug in a mailer must not stop the other messages, or kill the worker
        store.finish_outbox(item.outbox_id, "failed", iso(now), f"unexpected error: {type(error).__name__}")
        run.failed += 1
        return

    store.finish_outbox(item.outbox_id, "sent", iso(now))
    run.sent += 1
