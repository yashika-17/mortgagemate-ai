"""Reminders (Sprint 9): follow up when a borrower has not answered.

A reminder is NOT sent by itself. It is a fresh draft from the same workflow agent, waiting for a person's
approval like any other message. So the "AI never sends without a human" promise holds for reminders too.

A borrower is due a reminder when ALL of these are true:
  * a message was sent to them at least REMIND_AFTER_DAYS ago;
  * the file STILL has gaps (a borrower who sent everything gets nothing);
  * no person is already dealing with it: no draft newer than the last sent message (pending, approved
    or rejected: a rejection means "do not nag this person");
  * fewer than MAX_MESSAGES messages have gone out in total (the first message plus two reminders).
"""

from datetime import datetime, timedelta, timezone

from app.agent import run_agent
from app.gaps import find_gaps

REMIND_AFTER_DAYS = 3
MAX_MESSAGES = 3


def due_reminders(store, now: datetime | None = None) -> list[str]:
    """The ids of borrowers who should get a reminder draft now."""
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=REMIND_AFTER_DAYS)).isoformat(timespec="seconds")
    sent_by_borrower: dict[str, list] = {}
    for item in store.list_outbox("sent"):
        sent_by_borrower.setdefault(item.borrower_id, []).append(item)

    due = []
    for borrower_id, sent in sent_by_borrower.items():
        last = max(item.sent_at for item in sent)
        if len(sent) >= MAX_MESSAGES or last > cutoff:
            continue
        if any(draft.created_at > last for draft in store.list_drafts(borrower_id=borrower_id)):
            continue
        gaps, _ = find_gaps(store.get(borrower_id), store.documents_for(borrower_id), now.date())
        if gaps:
            due.append(borrower_id)
    return due


def run_reminders(store, agent, now: datetime | None = None) -> list[str]:
    """Run the agent for every borrower who is due. Returns the ids that got a new pending draft."""
    drafted = []
    for borrower_id in due_reminders(store, now):
        result = run_agent(agent, borrower_id)
        if result.draft is not None:
            drafted.append(borrower_id)
    return drafted
