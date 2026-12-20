"""Pydantic schemas: the exact shape of the data going IN and OUT of the API.

Pydantic checks incoming JSON automatically. If a field is missing, has the wrong
type, or breaks a rule (like `ge=0` = "greater than or equal to 0"), FastAPI
answers with HTTP 422 and a clear message, before any of our code runs.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Only these four document types exist. Anything else is rejected automatically.
DocType = Literal["pay_stub", "bank_statement", "w2", "photo_id"]


class BorrowerIn(BaseModel):
    """What a client sends to create a borrower."""

    model_config = ConfigDict(extra="forbid")  # unknown fields (e.g. "ssn") are errors

    borrower_id: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=100)
    stated_monthly_income: float = Field(ge=0, allow_inf_nan=False)
    documented_monthly_income: float = Field(ge=0, allow_inf_nan=False)
    monthly_debt_payments: float = Field(ge=0, allow_inf_nan=False)
    uploaded_documents: list[DocType] = Field(default_factory=list)
    email: str = Field("", max_length=254)  # optional; checked again by Borrower()


class BorrowerOut(BaseModel):
    """What the API sends back for a borrower."""

    borrower_id: str
    name: str
    stated_monthly_income: float
    documented_monthly_income: float
    monthly_debt_payments: float
    uploaded_documents: list[str]
    email: str = ""


class BorrowerPage(BaseModel):
    """One page of a long list: `total` is the full count, `items` is this page."""

    total: int
    limit: int
    offset: int
    items: list[BorrowerOut]


class DocumentOut(BaseModel):
    """Facts about an uploaded file. The file bytes themselves are never returned here."""

    document_id: str
    borrower_id: str
    doc_type: str
    filename: str
    content_type: str
    size_bytes: int
    # What the document pipeline found (Sprint 5). The extracted text itself is NOT returned
    # here: it can contain private details, so it has its own endpoint.
    extraction_method: str  # "text_layer", "ocr", "mixed" or "none"
    page_count: int
    predicted_type: str     # the classifier's guess, or "unknown"
    confidence: float       # a heuristic 0..1 score, not a probability
    needs_review: bool
    review_reasons: list[str]
    readability: str        # "OK", "NEEDS_REVIEW" or "UNREADABLE"
    quality: dict           # what was measured and noticed (ocr_confidence, issues, ...)
    fields_status: str      # LLM field extraction: "not_run", "ok", "needs_review" or "failed"


class FieldOut(BaseModel):
    name: str
    value: str | float | None   # trusted value; null if it failed a check
    claimed_value: str | float | None  # what the model said (for the human reviewer)
    confidence: float
    evidence: str | None
    grounded: bool


class ExtractionOut(BaseModel):
    """The fields an LLM read from one document, after our checks."""

    document_id: str
    status: str
    model: str
    fields: dict[str, FieldOut]
    reasons: list[str]
    note: str = "Read by an AI model and checked by rules. A human confirms every value that matters."


class DocumentTextOut(BaseModel):
    document_id: str
    extraction_method: str
    text: str


class QuestionIn(BaseModel):
    """A policy question. Sent in the request body, never in the URL: URLs end up in logs."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=500)


class PassageOut(BaseModel):
    """One policy section, with everything a person needs to look it up."""

    chunk_id: str
    section_id: str     # e.g. "DTI-2" = policy DTI, section 2
    policy_title: str
    version: str
    effective: str
    heading: str
    text: str


class StatementOut(BaseModel):
    """One sentence of an answer. The quote was found word for word in the cited section."""

    text: str
    source_id: str
    section_id: str
    quote: str


class PolicyAnswerOut(BaseModel):
    status: str         # "answered", "needs_review", "passages_only", "not_found" or "refused"
    statements: list[StatementOut]
    passages: list[PassageOut]
    reasons: list[str]
    model: str
    note: str = "Fictional policies. Check the quoted section before relying on an answer. A human makes every lending decision."


class PolicyOut(BaseModel):
    policy_id: str
    title: str
    version: str
    effective: str
    status: str         # "superseded" policies are listed but never searched
    sections: list[str]


class ReviewOut(BaseModel):
    """The result of running our rules on one borrower."""

    borrower_id: str
    dti: float | None  # None when it cannot be calculated
    missing_documents: list[str]
    flags: list[str]
    documents_needing_review: list[str] = []  # ids of uploaded files a human should look at
    needs_human_review: bool
    note: str = "Flags only. A human makes every lending decision."


class GapOut(BaseModel):
    """One thing the borrower is asked for, and the policy section behind it."""

    code: str
    section_id: str
    ask: str


class DraftOut(BaseModel):
    """A message waiting for (or after) a person's decision."""

    draft_id: str
    borrower_id: str
    status: str             # "pending", "approved", "rejected" or "superseded"
    subject: str
    body: str
    original_body: str      # what the agent wrote, before any edit by a person
    written_by: str         # the model's name, or "template"
    gaps: list[GapOut]
    staff_notes: list[str]  # for staff only: never part of the message
    created_at: str
    decided_by: str
    decided_at: str
    decision_reason: str
    note: str = "An approved message is queued and sent by the outbox worker (see /outbox). Pending, rejected and superseded drafts are never sent."


class AgentRunOut(BaseModel):
    status: str             # "draft_waiting" or "nothing_to_ask"
    steps: list[str]
    gaps: list[GapOut]
    staff_notes: list[str]
    draft: DraftOut | None


DraftStatus = Literal["pending", "approved", "rejected", "superseded"]


class ApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reviewer: str | None = Field(None, min_length=1, max_length=100)  # ignored when staff log in: the logged-in name is used
    edited_body: str | None = Field(None, min_length=1, max_length=4000)  # leave out to approve as written


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reviewer: str | None = Field(None, min_length=1, max_length=100)  # ignored when staff log in
    reason: str = Field(min_length=1, max_length=500)


class SummaryOut(BaseModel):
    total: int
    ready: int
    needs_review: int
    high_dti: int
    missing_documents: int
    income_mismatch: int


class OutboxOut(BaseModel):
    """One approved message on its way out. `status`: queued, sending, sent, failed, uncertain, or preview (a member's demo message: never e-mailed)."""

    outbox_id: str
    draft_id: str
    borrower_id: str
    to_address: str
    subject: str
    body: str = ""
    status: str
    attempts: int
    next_attempt_at: str
    last_error: str
    created_at: str
    sent_at: str
    note: str = "uncertain = the program stopped mid-send; check the test inbox, then retry by hand only if it is not there."


class OutboxRunOut(BaseModel):
    sent: int
    retry_later: int
    failed: int
    uncertain: int
    newly_queued: int


class RetryIn(BaseModel):
    """Optional corrected address, for a message that failed because the address was missing or wrong."""

    to_address: str | None = Field(None, max_length=254)


class RemindersOut(BaseModel):
    drafted: list[str]  # borrowers who now have a new PENDING reminder draft; nothing was sent
    note: str = "Reminders are drafts. A person approves each one before anything is sent."


class WebhookIn(BaseModel):
    event_id: str = Field(min_length=1, max_length=100)
    borrower_id: str = Field(min_length=1, max_length=40)


class WebhookOut(BaseModel):
    status: str  # "handled" or "duplicate"
    agent_status: str | None = None


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    user_id: str
    email: str
    name: str
    role: str
    active: bool = True


class MeOut(BaseModel):
    auth_enabled: bool  # False = the server runs without logins (local testing only)
    user: UserOut


class UserIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(min_length=3, max_length=254)
    name: str = Field(min_length=1, max_length=100)
    role: str = Field("reviewer", pattern="^(member|reviewer|admin)$")
    password: str = Field(min_length=1, max_length=200)


class UserPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active: bool | None = None
    role: str | None = Field(None, pattern="^(member|reviewer|admin)$")


class SignupIn(BaseModel):
    """Self sign-up. There is deliberately no "role" field: everybody who signs up is a plain member."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(min_length=3, max_length=254)
    name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class PasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    old_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)


class DashboardOut(BaseModel):
    borrowers: int
    borrowers_flagged: int
    documents_needing_review: int
    drafts_pending: int
    outbox: dict[str, int]  # status -> count
    reminders_due: int
    mail: str
