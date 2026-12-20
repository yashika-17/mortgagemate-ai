"""Storage for borrowers and their documents.

There are two interchangeable "stores" with the SAME methods:

    InMemoryBorrowerStore  (this file)       a Python dictionary: fast, vanishes on restart
    SqlBorrowerStore       (app/sql_store.py) a real database: survives restarts

The API (main.py) only calls the methods, so it does not know or care which one it has.
tests/test_store_contract.py runs the same tests against both, to prove they behave alike.
"""

import copy
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.documents import DocumentAnalysis
from app.models import Borrower


class DuplicateBorrowerError(Exception):
    """A borrower with this id already exists."""


class BorrowerNotFoundError(Exception):
    """No borrower has this id."""


class DocumentNotFoundError(Exception):
    """This borrower has no document with this id."""


class DraftNotFoundError(Exception):
    """No message draft has this id."""


class DraftNotPendingError(Exception):
    """This draft was already approved, rejected or replaced, so it cannot be decided again."""


class OutboxItemNotFoundError(Exception):
    """No outbox item has this id."""


class OutboxItemNotRetryableError(Exception):
    """Only a "failed" or "uncertain" item can be put back in the queue by hand."""


class DuplicateUserError(Exception):
    """A staff member with this e-mail address already exists."""


class UserNotFoundError(Exception):
    """No staff member has this id."""


def utc_now() -> str:
    """The current time as text, in UTC ("2026-12-20T15:04:05+00:00"), the same on every database."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class MessageDraft:
    """A message the agent wrote for a borrower (Sprint 8). Nothing is sent while it is "pending".

    status:  pending -> approved | rejected   decided by a person, exactly once
             pending -> superseded            the agent ran again, so this one is out of date
    """

    borrower_id: str
    subject: str
    body: str                  # what will be sent if approved (a person may have edited it)
    original_body: str         # what the agent wrote, kept so edits stay visible
    written_by: str            # the model's name, or "template"
    gaps: list[dict]           # what the message asks for, and the policy section behind each item
    staff_notes: list[str] = field(default_factory=list)  # for staff only, never in the message
    draft_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    status: str = "pending"
    created_at: str = field(default_factory=utc_now)
    decided_by: str = ""
    decided_at: str = ""
    decision_reason: str = ""


@dataclass
class OutboxItem:
    """An approved message on its way out (Sprint 9).

    status:  queued -> sending -> sent
                         |  -> queued (again, later)   a temporary problem: try again after a pause
                         |  -> failed                   a permanent problem, or too many tries
                         '-- -> uncertain               the program stopped mid-send: we do NOT know if it left
    `uncertain` is never retried automatically, because sending twice is worse than a person checking.
    """

    draft_id: str
    borrower_id: str
    to_address: str
    subject: str
    body: str
    status: str = "queued"
    attempts: int = 0
    next_attempt_at: str = field(default_factory=utc_now)  # not before this time
    claimed_at: str = ""
    last_error: str = ""
    outbox_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(default_factory=utc_now)
    sent_at: str = ""


@dataclass
class StaffUser:
    """A person who may log in (Sprint 10). role: "reviewer" (checks files, approves messages) or "admin" (also manages people)."""

    email: str
    name: str
    role: str
    password_hash: str
    user_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    active: bool = True
    failed_logins: int = 0
    locked_until: str = ""
    created_at: str = field(default_factory=utc_now)


@dataclass
class StaffSession:
    token_hash: str
    user_id: str
    expires_at: str
    created_at: str = field(default_factory=utc_now)


USER_FIELDS_THAT_CAN_CHANGE = {"name", "role", "password_hash", "active", "failed_logins", "locked_until"}


@dataclass
class StoredDocument:
    """One uploaded file plus facts about it. `content` is the raw file bytes."""

    document_id: str
    borrower_id: str
    doc_type: str      # "pay_stub", "w2", ...
    filename: str
    content_type: str  # "application/pdf", "image/png", ...
    size_bytes: int
    content: bytes     # the raw file, kept so it can be re-read later (e.g. by a better OCR)

    # What the document pipeline found (Sprint 5). The defaults mean "not analysed yet".
    extracted_text: str = ""
    extraction_method: str = "none"   # "text_layer", "ocr", "mixed" or "none"
    page_count: int = 0
    predicted_type: str = "unknown"   # what the classifier thinks it is
    confidence: float = 0.0
    needs_review: bool = False        # true = a human should look at this file
    review_reasons: list[str] = field(default_factory=list)

    # What the LLM field extraction found (Sprint 6).
    fields_status: str = "not_run"    # "not_run", "ok", "needs_review" or "failed"
    fields: dict | None = None        # field name -> {value, confidence, evidence, grounded, claimed_value}
    fields_reasons: list[str] = field(default_factory=list)
    fields_model: str = ""

    # Sprint 6.5: "OK", "NEEDS_REVIEW" or "UNREADABLE", and the measurements behind it.
    readability: str = "OK"
    quality: dict = field(default_factory=dict)


class InMemoryBorrowerStore:
    def __init__(self) -> None:
        self._borrowers: dict[str, Borrower] = {}
        self._documents: dict[str, list[StoredDocument]] = {}
        self._drafts: dict[str, MessageDraft] = {}  # draft id -> draft, oldest first
        self._outbox: dict[str, OutboxItem] = {}    # outbox id -> item, oldest first
        self._events: set[str] = set()              # webhook event ids already handled
        self._users: dict[str, StaffUser] = {}      # user id -> user
        self._sessions: dict[str, StaffSession] = {}  # token hash -> session
        # Web servers handle several requests at once. Without a lock, two requests could
        # both see "id is free" and both insert it. The lock lets one at a time through.
        self._lock = threading.Lock()

    def add(self, borrower: Borrower) -> Borrower:
        return self.add_many([borrower])[0]

    def add_many(self, borrowers: list[Borrower]) -> list[Borrower]:
        """Add all of them, or none: if any id is a duplicate, nothing is added."""
        with self._lock:
            ids = [b.borrower_id for b in borrowers]
            for borrower_id in ids:
                if borrower_id in self._borrowers:
                    raise DuplicateBorrowerError(borrower_id)
            if len(set(ids)) != len(ids):
                raise DuplicateBorrowerError("duplicate id inside the batch")
            for borrower in borrowers:
                # Store a COPY, so changing the object you passed in later cannot
                # secretly change what is stored (a real database behaves this way too).
                self._borrowers[borrower.borrower_id] = copy.deepcopy(borrower)
                self._documents[borrower.borrower_id] = []
            return [copy.deepcopy(b) for b in borrowers]

    def get(self, borrower_id: str) -> Borrower:
        with self._lock:
            try:
                return copy.deepcopy(self._borrowers[borrower_id])
            except KeyError:  # a dictionary raises KeyError when the key is missing
                raise BorrowerNotFoundError(borrower_id) from None

    def all(self) -> list[Borrower]:
        with self._lock:
            return [copy.deepcopy(b) for b in self._borrowers.values()]

    def add_document(
        self,
        borrower_id: str,
        doc_type: str,
        filename: str,
        content_type: str,
        content: bytes,
        analysis: DocumentAnalysis | None = None,
    ) -> StoredDocument:
        analysis = analysis or DocumentAnalysis()
        with self._lock:
            borrower = self._borrowers.get(borrower_id)
            if borrower is None:
                raise BorrowerNotFoundError(borrower_id)
            document = StoredDocument(
                document_id=str(uuid.uuid4()),  # a random unique id like "3f2b8c1e-..."
                borrower_id=borrower_id,
                doc_type=doc_type,
                filename=filename,
                content_type=content_type,
                size_bytes=len(content),
                content=content,
                extracted_text=analysis.extracted_text,
                extraction_method=analysis.extraction_method,
                page_count=analysis.page_count,
                predicted_type=analysis.predicted_type,
                confidence=analysis.confidence,
                needs_review=analysis.needs_review,
                review_reasons=list(analysis.review_reasons),
                readability=analysis.readability,
                quality=copy.deepcopy(analysis.quality),
            )
            self._documents[borrower_id].append(document)
            # The rules look at borrower.uploaded_documents, so keep that list in sync.
            if doc_type not in borrower.uploaded_documents:
                borrower.uploaded_documents.append(doc_type)
            return copy.deepcopy(document)

    def save_extraction(self, borrower_id: str, document_id: str, result) -> StoredDocument:
        """Store an ExtractionResult on a document (replacing any earlier one)."""
        with self._lock:
            if borrower_id not in self._borrowers:
                raise BorrowerNotFoundError(borrower_id)
            for document in self._documents[borrower_id]:
                if document.document_id == document_id:
                    document.fields_status = result.status
                    document.fields = copy.deepcopy(result.fields_as_dict())
                    document.fields_reasons = list(result.reasons)
                    document.fields_model = result.model
                    return copy.deepcopy(document)
            raise DocumentNotFoundError(document_id)

    def delete_document(self, borrower_id: str, document_id: str) -> None:
        """Remove a document completely: the file, its extracted text and its extracted fields.

        If it was the last stored document of its type, that type is also taken off the borrower's
        uploaded_documents list (the rules would otherwise think the paper is still on file).
        """
        with self._lock:
            borrower = self._borrowers.get(borrower_id)
            if borrower is None:
                raise BorrowerNotFoundError(borrower_id)
            documents = self._documents[borrower_id]
            target = next((d for d in documents if d.document_id == document_id), None)
            if target is None:
                raise DocumentNotFoundError(document_id)
            documents.remove(target)
            if not any(d.doc_type == target.doc_type for d in documents):
                borrower.uploaded_documents = [t for t in borrower.uploaded_documents if t != target.doc_type]

    def documents_for(self, borrower_id: str) -> list[StoredDocument]:
        with self._lock:
            if borrower_id not in self._borrowers:
                raise BorrowerNotFoundError(borrower_id)
            return copy.deepcopy(self._documents[borrower_id])

    def count_flagged_documents(self, borrower_ids: set[str] | None = None) -> int:
        """How many documents need a person's look (not clearly readable, or the AI's values are doubtful).
        `borrower_ids` limits the count to those files (None = all). One call, so a dashboard needs no loop."""
        with self._lock:
            return sum(
                1
                for borrower_id, documents in self._documents.items()
                if borrower_ids is None or borrower_id in borrower_ids
                for d in documents
                if d.needs_review or d.readability != "OK" or d.fields_status in ("needs_review", "failed")
            )

    # ---- message drafts (Sprint 8) ----
    def _supersede(self, borrower_id: str) -> None:
        for draft in self._drafts.values():
            if draft.borrower_id == borrower_id and draft.status == "pending":
                draft.status = "superseded"

    def save_draft(self, draft: MessageDraft) -> MessageDraft:
        """Store a new pending draft. An older pending one for the same borrower becomes "superseded"."""
        with self._lock:
            if draft.borrower_id not in self._borrowers:
                raise BorrowerNotFoundError(draft.borrower_id)
            self._supersede(draft.borrower_id)
            self._drafts[draft.draft_id] = copy.deepcopy(draft)
            return copy.deepcopy(draft)

    def supersede_drafts(self, borrower_id: str) -> None:
        """Retire the pending draft: the file no longer needs a message."""
        with self._lock:
            self._supersede(borrower_id)

    def get_draft(self, draft_id: str) -> MessageDraft:
        with self._lock:
            if draft_id not in self._drafts:
                raise DraftNotFoundError(draft_id)
            return copy.deepcopy(self._drafts[draft_id])

    def list_drafts(self, status: str | None = None, borrower_id: str | None = None) -> list[MessageDraft]:
        with self._lock:
            return [
                copy.deepcopy(draft)
                for draft in self._drafts.values()
                if status in (None, draft.status) and borrower_id in (None, draft.borrower_id)
            ]

    def decide_draft(self, draft_id: str, status: str, decided_by: str, reason: str = "", body: str | None = None) -> MessageDraft:
        """Approve or reject a draft, but only if it is still pending: two clicks can never both win."""
        with self._lock:
            draft = self._drafts.get(draft_id)
            if draft is None:
                raise DraftNotFoundError(draft_id)
            if draft.status != "pending":
                raise DraftNotPendingError(draft.status)
            draft.status, draft.decided_by, draft.decision_reason = status, decided_by, reason
            draft.decided_at = utc_now()
            if body is not None:
                draft.body = body
            return copy.deepcopy(draft)

    # ---- the outbox (Sprint 9) ----
    def enqueue_outbox(self, item: OutboxItem) -> tuple[OutboxItem, bool]:
        """Queue a message. One per draft: asking again returns the existing item and False."""
        with self._lock:
            if item.borrower_id not in self._borrowers:
                raise BorrowerNotFoundError(item.borrower_id)
            for existing in self._outbox.values():
                if existing.draft_id == item.draft_id:
                    return copy.deepcopy(existing), False
            self._outbox[item.outbox_id] = copy.deepcopy(item)
            return copy.deepcopy(item), True

    def get_outbox(self, outbox_id: str) -> OutboxItem:
        with self._lock:
            if outbox_id not in self._outbox:
                raise OutboxItemNotFoundError(outbox_id)
            return copy.deepcopy(self._outbox[outbox_id])

    def list_outbox(self, status: str | None = None, borrower_id: str | None = None) -> list[OutboxItem]:
        with self._lock:
            return [
                copy.deepcopy(item)
                for item in self._outbox.values()
                if status in (None, item.status) and borrower_id in (None, item.borrower_id)
            ]

    def claim_outbox(self, now: str, limit: int = 20) -> list[OutboxItem]:
        """Take the queued items that are due, marking each "sending" so no other worker takes it too."""
        with self._lock:
            claimed = []
            for item in self._outbox.values():
                if len(claimed) >= limit:
                    break
                if item.status == "queued" and item.next_attempt_at <= now:
                    item.status, item.claimed_at, item.attempts = "sending", now, item.attempts + 1
                    claimed.append(copy.deepcopy(item))
            return claimed

    def finish_outbox(self, outbox_id: str, status: str, now: str, error: str = "", retry_at: str = "") -> bool:
        """Record the result of a send. Only an item that is "sending" can be finished; False = it was not."""
        with self._lock:
            item = self._outbox.get(outbox_id)
            if item is None or item.status != "sending":
                return False
            item.status, item.last_error = status, error
            if status == "sent":
                item.sent_at = now
            if status == "queued":
                item.next_attempt_at = retry_at
            return True

    def mark_stuck_outbox(self, claimed_before: str) -> int:
        """Items that have said "sending" for too long: the program probably died mid-send. -> "uncertain"."""
        with self._lock:
            count = 0
            for item in self._outbox.values():
                if item.status == "sending" and item.claimed_at < claimed_before:
                    item.status = "uncertain"
                    item.last_error = "the program stopped while sending: check the test inbox before sending again"
                    count += 1
            return count

    def requeue_outbox(self, outbox_id: str, now: str, to_address: str | None = None) -> OutboxItem:
        """A person puts a "failed" or "uncertain" item back in the queue (optionally with a corrected address)."""
        with self._lock:
            item = self._outbox.get(outbox_id)
            if item is None:
                raise OutboxItemNotFoundError(outbox_id)
            if item.status not in ("failed", "uncertain"):
                raise OutboxItemNotRetryableError(item.status)
            item.status, item.attempts, item.next_attempt_at, item.last_error = "queued", 0, now, ""
            if to_address is not None:
                item.to_address = to_address
            return copy.deepcopy(item)

    # ---- incoming webhook events (Sprint 9) ----
    def record_event(self, event_id: str) -> bool:
        """True the first time this event id is seen, False for every repeat."""
        with self._lock:
            if event_id in self._events:
                return False
            self._events.add(event_id)
            return True

    def forget_event(self, event_id: str) -> None:
        """Undo record_event, so that the sender's retry of a FAILED event is handled instead of ignored."""
        with self._lock:
            self._events.discard(event_id)

    # ---- staff accounts and sessions (Sprint 10) ----
    def add_user(self, user: StaffUser) -> StaffUser:
        with self._lock:
            if any(u.email == user.email for u in self._users.values()):
                raise DuplicateUserError(user.email)
            self._users[user.user_id] = copy.deepcopy(user)
            return copy.deepcopy(user)

    def get_user(self, user_id: str) -> StaffUser | None:
        with self._lock:
            return copy.deepcopy(self._users.get(user_id))

    def get_user_by_email(self, email: str) -> StaffUser | None:
        with self._lock:
            return next((copy.deepcopy(u) for u in self._users.values() if u.email == email), None)

    def list_users(self) -> list[StaffUser]:
        with self._lock:
            return [copy.deepcopy(u) for u in self._users.values()]

    def update_user(self, user_id: str, **changes) -> StaffUser:
        if not set(changes) <= USER_FIELDS_THAT_CAN_CHANGE:
            raise ValueError(f"cannot change {set(changes) - USER_FIELDS_THAT_CAN_CHANGE}")
        with self._lock:
            user = self._users.get(user_id)
            if user is None:
                raise UserNotFoundError(user_id)
            for name, value in changes.items():
                setattr(user, name, value)
            return copy.deepcopy(user)

    def count_failed_login(self, user_id: str) -> int:
        """Add one to the user's failed-login counter and return the new number (one step, so no two are lost)."""
        with self._lock:
            user = self._users.get(user_id)
            if user is None:
                raise UserNotFoundError(user_id)
            user.failed_logins += 1
            return user.failed_logins

    def create_session(self, session: StaffSession) -> None:
        with self._lock:
            if session.user_id not in self._users:
                raise UserNotFoundError(session.user_id)
            self._sessions[session.token_hash] = copy.deepcopy(session)

    def get_session(self, token_hash: str) -> StaffSession | None:
        with self._lock:
            return copy.deepcopy(self._sessions.get(token_hash))

    def delete_session(self, token_hash: str) -> None:
        with self._lock:
            self._sessions.pop(token_hash, None)

    def delete_user_sessions(self, user_id: str) -> None:
        with self._lock:
            for key in [k for k, v in self._sessions.items() if v.user_id == user_id]:
                del self._sessions[key]

    def purge_sessions(self, now: str) -> int:
        with self._lock:
            old = [k for k, v in self._sessions.items() if v.expires_at <= now]
            for key in old:
                del self._sessions[key]
            return len(old)


# Older name, kept so any earlier code that says `BorrowerStore` still works.
BorrowerStore = InMemoryBorrowerStore
