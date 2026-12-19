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


class BorrowerOut(BaseModel):
    """What the API sends back for a borrower."""

    borrower_id: str
    name: str
    stated_monthly_income: float
    documented_monthly_income: float
    monthly_debt_payments: float
    uploaded_documents: list[str]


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


class ReviewOut(BaseModel):
    """The result of running our rules on one borrower."""

    borrower_id: str
    dti: float | None  # None when it cannot be calculated
    missing_documents: list[str]
    flags: list[str]
    documents_needing_review: list[str] = []  # ids of uploaded files a human should look at
    needs_human_review: bool
    note: str = "Flags only. A human makes every lending decision."


class SummaryOut(BaseModel):
    total: int
    ready: int
    needs_review: int
    high_dti: int
    missing_documents: int
    income_mismatch: int
