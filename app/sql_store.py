"""The database-backed store: same methods as InMemoryBorrowerStore, but data is kept
in a real database (SQLite on this computer, PostgreSQL in production).

Words you will see:
  * Session      a short conversation with the database. We open one per method call.
  * Transaction  a group of changes that either ALL succeed or ALL are undone. `begin()`
                 starts one; leaving the `with` block commits it; an error rolls it back.
  * select(...)  builds a SQL "SELECT" query from Python code.
"""

import copy
import threading
import uuid

from sqlalchemy import Engine, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.documents import DocumentAnalysis
from app.models import Borrower
from app.orm import BorrowerRow, DocumentRow, DraftRow, OutboxRow, SessionRow, UserRow, WebhookEventRow
from app.store import (
    BorrowerNotFoundError,
    DocumentNotFoundError,
    DraftNotFoundError,
    DraftNotPendingError,
    DuplicateBorrowerError,
    DuplicateUserError,
    StaffSession,
    StaffUser,
    UserNotFoundError,
    USER_FIELDS_THAT_CAN_CHANGE,
    MessageDraft,
    OutboxItem,
    OutboxItemNotFoundError,
    OutboxItemNotRetryableError,
    StoredDocument,
    utc_now,
)


def _to_borrower(row: BorrowerRow) -> Borrower:
    """Database row -> our Borrower object (which re-checks the data, as always)."""
    return Borrower(
        borrower_id=row.borrower_id,
        name=row.name,
        stated_monthly_income=row.stated_monthly_income,
        documented_monthly_income=row.documented_monthly_income,
        monthly_debt_payments=row.monthly_debt_payments,
        uploaded_documents=list(row.uploaded_documents),
        email=row.email,
        owner_id=row.owner_id,
    )


def _to_row(borrower: Borrower) -> BorrowerRow:
    return BorrowerRow(
        borrower_id=borrower.borrower_id,
        name=borrower.name,
        stated_monthly_income=borrower.stated_monthly_income,
        documented_monthly_income=borrower.documented_monthly_income,
        monthly_debt_payments=borrower.monthly_debt_payments,
        uploaded_documents=list(borrower.uploaded_documents),
        email=borrower.email,
        owner_id=borrower.owner_id,
    )


def _to_document(row: DocumentRow, borrower_id: str) -> StoredDocument:
    return StoredDocument(
        document_id=row.document_id,
        borrower_id=borrower_id,
        doc_type=row.doc_type,
        filename=row.filename,
        content_type=row.content_type,
        size_bytes=row.size_bytes,
        content=row.content,
        extracted_text=row.extracted_text,
        extraction_method=row.extraction_method,
        page_count=row.page_count,
        predicted_type=row.predicted_type,
        confidence=row.confidence,
        needs_review=row.needs_review,
        review_reasons=list(row.review_reasons),
        fields_status=row.fields_status,
        fields=copy.deepcopy(row.fields),
        fields_reasons=list(row.fields_reasons),
        fields_model=row.fields_model,
        readability=row.readability,
        quality=copy.deepcopy(row.quality),
    )


# The columns a draft has in both worlds (the borrower is linked differently in the database).
DRAFT_COLUMNS = (
    "draft_id", "status", "subject", "body", "original_body", "written_by", "gaps", "staff_notes",
    "created_at", "decided_by", "decided_at", "decision_reason",
)  # fmt: skip


def _to_draft(row: DraftRow) -> MessageDraft:
    values = {name: copy.deepcopy(getattr(row, name)) for name in DRAFT_COLUMNS}
    return MessageDraft(borrower_id=row.borrower.borrower_id, **values)


OUTBOX_COLUMNS = (
    "outbox_id", "draft_id", "to_address", "subject", "body", "status", "attempts", "next_attempt_at",
    "claimed_at", "last_error", "created_at", "sent_at",
)  # fmt: skip


def _to_outbox(row: OutboxRow) -> OutboxItem:
    values = {name: getattr(row, name) for name in OUTBOX_COLUMNS}
    return OutboxItem(borrower_id=row.borrower.borrower_id, **values)


USER_COLUMNS = ("user_id", "email", "name", "role", "password_hash", "active", "failed_logins", "locked_until", "created_at")


def _to_user(row: UserRow) -> StaffUser:
    return StaffUser(**{name: getattr(row, name) for name in USER_COLUMNS})


class SqlBorrowerStore:
    def __init__(self, engine: Engine) -> None:
        # expire_on_commit=False: keep row values readable after the transaction ends.
        self._sessions = sessionmaker(engine, expire_on_commit=False)
        # add_document does "read the list, add one item, save the list". If two requests do
        # that at once, the second save can erase the first one's item (a "lost update").
        # PostgreSQL prevents it with a row lock (with_for_update below). SQLite has no row
        # locks, so we also take this lock, which covers one server process: fine for the
        # local SQLite file we only use for development.
        self._document_lock = threading.Lock()

    def add(self, borrower: Borrower) -> Borrower:
        return self.add_many([borrower])[0]

    def add_many(self, borrowers: list[Borrower]) -> list[Borrower]:
        """Add all of them in ONE transaction: all succeed, or none are saved."""
        try:
            with self._sessions.begin() as session:
                session.add_all([_to_row(b) for b in borrowers])
            # Leaving the block commits. A duplicate borrower_id makes the DATABASE raise
            # IntegrityError right here, even if another request inserted it a moment ago.
        except IntegrityError:
            raise DuplicateBorrowerError("borrower id already exists") from None
        return list(borrowers)

    def _row(self, session, borrower_id: str, lock: bool = False) -> BorrowerRow:
        query = select(BorrowerRow).where(BorrowerRow.borrower_id == borrower_id)
        if lock:
            query = query.with_for_update()  # PostgreSQL: lock this row until we are done
        row = session.scalar(query)
        if row is None:
            raise BorrowerNotFoundError(borrower_id)
        return row

    def get(self, borrower_id: str) -> Borrower:
        with self._sessions() as session:
            return _to_borrower(self._row(session, borrower_id))

    def all(self) -> list[Borrower]:
        with self._sessions() as session:
            rows = session.scalars(select(BorrowerRow).order_by(BorrowerRow.id))
            return [_to_borrower(row) for row in rows]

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
        with self._document_lock, self._sessions.begin() as session:
            row = self._row(session, borrower_id, lock=True)
            document = DocumentRow(
                document_id=str(uuid.uuid4()),
                borrower=row,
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
            session.add(document)
            if doc_type not in row.uploaded_documents:
                # Assign a NEW list: SQLAlchemy only notices a change when the attribute
                # is replaced, not when the old list is edited in place.
                row.uploaded_documents = [*row.uploaded_documents, doc_type]
            session.flush()
            return _to_document(document, borrower_id)

    def delete_document(self, borrower_id: str, document_id: str) -> None:
        """Remove a document completely: the file, its extracted text and its extracted fields."""
        with self._document_lock, self._sessions.begin() as session:
            row = self._row(session, borrower_id, lock=True)
            target = next((d for d in row.documents if d.document_id == document_id), None)
            if target is None:
                raise DocumentNotFoundError(document_id)
            doc_type = target.doc_type
            row.documents.remove(target)  # the relationship deletes the row (delete-orphan)
            session.flush()
            if not any(d.doc_type == doc_type for d in row.documents):
                row.uploaded_documents = [t for t in row.uploaded_documents if t != doc_type]

    def save_extraction(self, borrower_id: str, document_id: str, result) -> StoredDocument:
        """Store an ExtractionResult on a document (replacing any earlier one)."""
        with self._sessions.begin() as session:
            row = self._row(session, borrower_id)
            for document in row.documents:
                if document.document_id == document_id:
                    document.fields_status = result.status
                    document.fields = result.fields_as_dict()
                    document.fields_reasons = list(result.reasons)
                    document.fields_model = result.model
                    session.flush()
                    return _to_document(document, borrower_id)
            raise DocumentNotFoundError(document_id)

    def documents_for(self, borrower_id: str) -> list[StoredDocument]:
        with self._sessions() as session:
            row = self._row(session, borrower_id)
            return [_to_document(d, borrower_id) for d in row.documents]

    def count_flagged_documents(self, borrower_ids: set[str] | None = None) -> int:
        """Same meaning as the in-memory store, but as ONE counting query (no file bytes are loaded)."""
        query = (
            select(func.count())
            .select_from(DocumentRow)
            .join(BorrowerRow, DocumentRow.borrower_pk == BorrowerRow.id)
            .where(or_(DocumentRow.needs_review.is_(True), DocumentRow.readability != "OK", DocumentRow.fields_status.in_(("needs_review", "failed"))))
        )
        if borrower_ids is not None:
            if not borrower_ids:
                return 0
            query = query.where(BorrowerRow.borrower_id.in_(borrower_ids))
        with self._sessions() as session:
            return session.scalar(query) or 0

    # ---- message drafts (Sprint 8) ----
    @staticmethod
    def _supersede(session, row: BorrowerRow) -> None:
        session.execute(
            update(DraftRow).where(DraftRow.borrower_pk == row.id, DraftRow.status == "pending").values(status="superseded")
        )

    def save_draft(self, draft: MessageDraft) -> MessageDraft:
        """Store a new pending draft. An older pending one for the same borrower becomes "superseded"."""
        with self._document_lock, self._sessions.begin() as session:
            row = self._row(session, draft.borrower_id, lock=True)
            self._supersede(session, row)
            values = {name: copy.deepcopy(getattr(draft, name)) for name in DRAFT_COLUMNS}
            session.add(DraftRow(borrower_pk=row.id, **values))
        return copy.deepcopy(draft)

    def supersede_drafts(self, borrower_id: str) -> None:
        """Retire the pending draft: the file no longer needs a message."""
        with self._document_lock, self._sessions.begin() as session:
            self._supersede(session, self._row(session, borrower_id, lock=True))

    def get_draft(self, draft_id: str) -> MessageDraft:
        with self._sessions() as session:
            row = session.scalar(select(DraftRow).where(DraftRow.draft_id == draft_id))
            if row is None:
                raise DraftNotFoundError(draft_id)
            return _to_draft(row)

    def list_drafts(self, status: str | None = None, borrower_id: str | None = None) -> list[MessageDraft]:
        query = select(DraftRow).join(BorrowerRow).order_by(DraftRow.id)
        if status is not None:
            query = query.where(DraftRow.status == status)
        if borrower_id is not None:
            query = query.where(BorrowerRow.borrower_id == borrower_id)
        with self._sessions() as session:
            return [_to_draft(row) for row in session.scalars(query)]

    def decide_draft(self, draft_id: str, status: str, decided_by: str, reason: str = "", body: str | None = None) -> MessageDraft:
        """Approve or reject a draft, but only if it is still pending: two clicks can never both win."""
        values = {"status": status, "decided_by": decided_by, "decision_reason": reason, "decided_at": utc_now()}
        if body is not None:
            values["body"] = body
        with self._sessions.begin() as session:
            # One UPDATE that also checks "still pending". The database runs it as a single step, so of
            # two simultaneous decisions exactly one changes a row and the other changes none.
            changed = session.execute(
                update(DraftRow).where(DraftRow.draft_id == draft_id, DraftRow.status == "pending").values(**values)
            ).rowcount
        draft = self.get_draft(draft_id)  # raises DraftNotFoundError for an unknown id
        if not changed:
            raise DraftNotPendingError(draft.status)
        return draft

    # ---- the outbox (Sprint 9) ----
    def enqueue_outbox(self, item: OutboxItem) -> tuple[OutboxItem, bool]:
        """Queue a message. One per draft: asking again returns the existing item and False."""
        try:
            with self._sessions.begin() as session:
                row = self._row(session, item.borrower_id)
                session.add(OutboxRow(borrower_pk=row.id, **{name: getattr(item, name) for name in OUTBOX_COLUMNS}))
            return copy.deepcopy(item), True
        except IntegrityError:
            # The UNIQUE rule on draft_id fired (or the outbox id repeated): this draft is already queued.
            with self._sessions() as session:
                existing = session.scalar(select(OutboxRow).where(OutboxRow.draft_id == item.draft_id))
                if existing is None:
                    raise
                return _to_outbox(existing), False

    def get_outbox(self, outbox_id: str) -> OutboxItem:
        with self._sessions() as session:
            row = session.scalar(select(OutboxRow).where(OutboxRow.outbox_id == outbox_id))
            if row is None:
                raise OutboxItemNotFoundError(outbox_id)
            return _to_outbox(row)

    def list_outbox(self, status: str | None = None, borrower_id: str | None = None) -> list[OutboxItem]:
        query = select(OutboxRow).join(BorrowerRow).order_by(OutboxRow.id)
        if status is not None:
            query = query.where(OutboxRow.status == status)
        if borrower_id is not None:
            query = query.where(BorrowerRow.borrower_id == borrower_id)
        with self._sessions() as session:
            return [_to_outbox(row) for row in session.scalars(query)]

    def claim_outbox(self, now: str, limit: int = 20) -> list[OutboxItem]:
        """Take the queued items that are due, marking each "sending" so no other worker takes it too."""
        claimed = []
        with self._sessions() as session:
            due = session.scalars(
                select(OutboxRow.outbox_id)
                .where(OutboxRow.status == "queued", OutboxRow.next_attempt_at <= now)
                .order_by(OutboxRow.id)
                .limit(limit)
            ).all()
        for outbox_id in due:
            with self._sessions.begin() as session:
                # Compare-and-swap: this UPDATE only works if the item is STILL queued. Of two workers
                # reaching for the same item at once, the database lets exactly one change the row.
                won = session.execute(
                    update(OutboxRow)
                    .where(OutboxRow.outbox_id == outbox_id, OutboxRow.status == "queued")
                    .values(status="sending", claimed_at=now, attempts=OutboxRow.attempts + 1)
                ).rowcount
            if won:
                claimed.append(self.get_outbox(outbox_id))
        return claimed

    def finish_outbox(self, outbox_id: str, status: str, now: str, error: str = "", retry_at: str = "") -> bool:
        """Record the result of a send. Only an item that is "sending" can be finished; False = it was not."""
        values: dict = {"status": status, "last_error": error}
        if status == "sent":
            values["sent_at"] = now
        if status == "queued":
            values["next_attempt_at"] = retry_at
        with self._sessions.begin() as session:
            changed = session.execute(
                update(OutboxRow).where(OutboxRow.outbox_id == outbox_id, OutboxRow.status == "sending").values(**values)
            ).rowcount
        return bool(changed)

    def mark_stuck_outbox(self, claimed_before: str) -> int:
        """Items that have said "sending" for too long: the program probably died mid-send. -> "uncertain"."""
        with self._sessions.begin() as session:
            return session.execute(
                update(OutboxRow)
                .where(OutboxRow.status == "sending", OutboxRow.claimed_at < claimed_before)
                .values(
                    status="uncertain",
                    last_error="the program stopped while sending: check the test inbox before sending again",
                )
            ).rowcount

    def requeue_outbox(self, outbox_id: str, now: str, to_address: str | None = None) -> OutboxItem:
        """A person puts a "failed" or "uncertain" item back in the queue (optionally with a corrected address)."""
        values: dict = {"status": "queued", "attempts": 0, "next_attempt_at": now, "last_error": ""}
        if to_address is not None:
            values["to_address"] = to_address
        with self._sessions.begin() as session:
            changed = session.execute(
                update(OutboxRow)
                .where(OutboxRow.outbox_id == outbox_id, OutboxRow.status.in_(("failed", "uncertain")))
                .values(**values)
            ).rowcount
        item = self.get_outbox(outbox_id)  # raises OutboxItemNotFoundError for an unknown id
        if not changed:
            raise OutboxItemNotRetryableError(item.status)
        return item

    # ---- incoming webhook events (Sprint 9) ----
    def record_event(self, event_id: str) -> bool:
        """True the first time this event id is seen, False for every repeat."""
        try:
            with self._sessions.begin() as session:
                session.add(WebhookEventRow(event_id=event_id, received_at=utc_now()))
            return True
        except IntegrityError:
            return False

    def forget_event(self, event_id: str) -> None:
        """Undo record_event, so that the sender's retry of a FAILED event is handled instead of ignored."""
        with self._sessions.begin() as session:
            session.execute(delete(WebhookEventRow).where(WebhookEventRow.event_id == event_id))

    # ---- staff accounts and sessions (Sprint 10) ----
    def add_user(self, user: StaffUser) -> StaffUser:
        try:
            with self._sessions.begin() as session:
                session.add(UserRow(**{name: getattr(user, name) for name in USER_COLUMNS}))
        except IntegrityError:
            raise DuplicateUserError(user.email) from None
        return copy.deepcopy(user)

    def get_user(self, user_id: str) -> StaffUser | None:
        with self._sessions() as session:
            row = session.scalar(select(UserRow).where(UserRow.user_id == user_id))
            return _to_user(row) if row else None

    def get_user_by_email(self, email: str) -> StaffUser | None:
        with self._sessions() as session:
            row = session.scalar(select(UserRow).where(UserRow.email == email))
            return _to_user(row) if row else None

    def list_users(self) -> list[StaffUser]:
        with self._sessions() as session:
            return [_to_user(row) for row in session.scalars(select(UserRow).order_by(UserRow.id))]

    def update_user(self, user_id: str, **changes) -> StaffUser:
        if not set(changes) <= USER_FIELDS_THAT_CAN_CHANGE:
            raise ValueError(f"cannot change {set(changes) - USER_FIELDS_THAT_CAN_CHANGE}")
        with self._sessions.begin() as session:
            session.execute(update(UserRow).where(UserRow.user_id == user_id).values(**changes))
        user = self.get_user(user_id)
        if user is None:
            raise UserNotFoundError(user_id)
        return user

    def count_failed_login(self, user_id: str) -> int:
        """Add one to the user's failed-login counter and return the new number (one UPDATE, so no two are lost)."""
        with self._sessions.begin() as session:
            session.execute(update(UserRow).where(UserRow.user_id == user_id).values(failed_logins=UserRow.failed_logins + 1))
        user = self.get_user(user_id)
        if user is None:
            raise UserNotFoundError(user_id)
        return user.failed_logins

    def create_session(self, new: StaffSession) -> None:
        with self._sessions.begin() as session:
            owner = session.scalar(select(UserRow).where(UserRow.user_id == new.user_id))
            if owner is None:
                raise UserNotFoundError(new.user_id)
            session.add(SessionRow(token_hash=new.token_hash, user_pk=owner.id, created_at=new.created_at, expires_at=new.expires_at))

    def get_session(self, token_hash: str) -> StaffSession | None:
        with self._sessions() as session:
            row = session.scalar(select(SessionRow).where(SessionRow.token_hash == token_hash))
            if row is None:
                return None
            owner = session.get(UserRow, row.user_pk)
            return StaffSession(token_hash=row.token_hash, user_id=owner.user_id, expires_at=row.expires_at, created_at=row.created_at)

    def delete_session(self, token_hash: str) -> None:
        with self._sessions.begin() as session:
            session.execute(delete(SessionRow).where(SessionRow.token_hash == token_hash))

    def delete_user_sessions(self, user_id: str) -> None:
        with self._sessions.begin() as session:
            owner = session.scalar(select(UserRow).where(UserRow.user_id == user_id))
            if owner:
                session.execute(delete(SessionRow).where(SessionRow.user_pk == owner.id))

    def purge_sessions(self, now: str) -> int:
        with self._sessions.begin() as session:
            return session.execute(delete(SessionRow).where(SessionRow.expires_at <= now)).rowcount
