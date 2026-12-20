"""The database tables, described as Python classes ("ORM" = object-relational mapper).

Each class below is ONE table. Each `mapped_column` is one column. SQLAlchemy uses
these descriptions to read and write rows, and Alembic (see /alembic) uses them to
write the migration scripts that create the tables.

Tables:

    borrowers  1 ---- * documents        one borrower has many uploaded files
    borrowers  1 ---- * message_drafts   and many messages the agent drafted for them
    borrowers  1 ---- * outbox           and many approved messages queued for sending (Sprint 9)
    webhook_events                       ids of incoming webhook events already handled (Sprint 9)
"""

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, LargeBinary, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Every table class inherits from this, so SQLAlchemy can find them all."""


class BorrowerRow(Base):
    __tablename__ = "borrowers"

    # `id` is the database's own row number (the "primary key"). `borrower_id` is OUR id
    # ("B-001"). It must be unique: the database itself refuses a second "B-001",
    # even if two requests arrive at the same instant.
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    borrower_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)

    # Float = a decimal number with fractions. NOTE for real money you would normally use
    # an exact type (Decimal / NUMERIC). We keep float so the database gives back exactly
    # the numbers our rules in rules.py were written for. A known, deliberate trade-off.
    stated_monthly_income: Mapped[float] = mapped_column(Float, nullable=False)
    documented_monthly_income: Mapped[float] = mapped_column(Float, nullable=False)
    monthly_debt_payments: Mapped[float] = mapped_column(Float, nullable=False)

    # The list of document TYPES on file, e.g. ["w2", "pay_stub"]. Stored as JSON text:
    # simple, and it works the same on SQLite and PostgreSQL.
    uploaded_documents: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    # Sprint 9: where approved messages are sent. "" = unknown.
    email: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")

    # Sprint 12: who created this file ("" = shared sample data). Self-signed-up users see only their own.
    owner_id: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="", index=True)

    documents: Mapped[list["DocumentRow"]] = relationship(
        back_populates="borrower", cascade="all, delete-orphan", order_by="DocumentRow.id"
    )
    drafts: Mapped[list["DraftRow"]] = relationship(
        back_populates="borrower", cascade="all, delete-orphan", order_by="DraftRow.id"
    )


class DocumentRow(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)

    # Foreign key: this number MUST match the `id` of a real row in `borrowers`.
    # The database refuses a document that points at a borrower that does not exist.
    # ondelete="CASCADE" = if a borrower is deleted, their documents go with them.
    borrower_pk: Mapped[int] = mapped_column(
        ForeignKey("borrowers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    doc_type: Mapped[str] = mapped_column(Text, nullable=False)
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    content_type: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)  # the raw file

    # What the document pipeline (app/documents.py) found in the file (added in Sprint 5).
    extracted_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    extraction_method: Mapped[str] = mapped_column(Text, nullable=False, default="none")
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    predicted_type: Mapped[str] = mapped_column(Text, nullable=False, default="unknown")
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    review_reasons: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    # What the LLM field extraction found (Sprint 6). status: "not_run", "ok", "needs_review", "failed".
    fields_status: Mapped[str] = mapped_column(Text, nullable=False, default="not_run")
    fields: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    fields_reasons: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    fields_model: Mapped[str] = mapped_column(Text, nullable=False, default="")

    # Sprint 6.5: the readability verdict ("OK", "NEEDS_REVIEW" or "UNREADABLE") and what was measured.
    readability: Mapped[str] = mapped_column(Text, nullable=False, default="OK")
    quality: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    borrower: Mapped[BorrowerRow] = relationship(back_populates="documents")


class DraftRow(Base):
    """A message the agent wrote, waiting for (or after) a person's decision (Sprint 8)."""

    __tablename__ = "message_drafts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    draft_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    borrower_pk: Mapped[int] = mapped_column(
        ForeignKey("borrowers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    original_body: Mapped[str] = mapped_column(Text, nullable=False)
    written_by: Mapped[str] = mapped_column(Text, nullable=False)
    gaps: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    staff_notes: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[str] = mapped_column(Text, nullable=False)
    decided_by: Mapped[str] = mapped_column(Text, nullable=False, default="")
    decided_at: Mapped[str] = mapped_column(Text, nullable=False, default="")
    decision_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")

    borrower: Mapped[BorrowerRow] = relationship(back_populates="drafts")


class OutboxRow(Base):
    """One message waiting to be sent, being sent, or already sent (Sprint 9).

    `draft_id` is UNIQUE: the database itself refuses a second outbox row for the same approved
    draft, so one approval can never become two e-mails, even if two workers race.
    """

    __tablename__ = "outbox"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    outbox_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    draft_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    borrower_pk: Mapped[int] = mapped_column(
        ForeignKey("borrowers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    to_address: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[str] = mapped_column(Text, nullable=False)
    claimed_at: Mapped[str] = mapped_column(Text, nullable=False, default="")
    last_error: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[str] = mapped_column(Text, nullable=False)
    sent_at: Mapped[str] = mapped_column(Text, nullable=False, default="")

    borrower: Mapped[BorrowerRow] = relationship()


class WebhookEventRow(Base):
    """An incoming webhook event we have already handled. The UNIQUE id makes a repeat delivery harmless."""

    __tablename__ = "webhook_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    received_at: Mapped[str] = mapped_column(Text, nullable=False)


class UserRow(Base):
    """A staff member who can log in (Sprint 10). Only a one-way HASH of the password is stored."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    email: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)  # "reviewer" or "admin"
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[str] = mapped_column(Text, nullable=False)


class SessionRow(Base):
    """A logged-in browser. We keep only the HASH of the secret token, so a copy of the database cannot be used to log in."""

    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    user_pk: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[str] = mapped_column(Text, nullable=False)
