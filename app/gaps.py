"""What is wrong with this loan file, and who should hear about it? Plain Python, no AI.

Two very different lists come out:

  gaps         things to ask the BORROWER for. Each one names the policy section behind it.
  staff_notes  things only STAFF should see. A high debt ratio, or a document that looks odd, must
               never slip into a message to the borrower. The message writer is simply never given them.

The same file always gives the same lists. The AI later chooses words; it never chooses what to ask.
"""

from dataclasses import asdict, dataclass
from datetime import date

from app.models import Borrower
from app.portfolio import FLAG_DTI, FLAG_INCOME, review_flags
from app.rules import find_missing_documents
from app.sample_data import REQUIRED_DOCUMENTS
from app.store import StoredDocument


@dataclass(frozen=True)
class Gap:
    code: str        # "missing:w2": the same problem always has the same code
    section_id: str  # the policy section that explains the request
    ask: str         # the request in plain words, also used when no AI is available
    must_mention: tuple[str, ...]  # words the message must contain, so a request cannot lose its meaning
    # True = the policy section is an INTERNAL rule. The message writer is not shown it, so it cannot tell
    # the borrower where our line is ("a difference over 10% triggers a review").
    internal_rule: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


# doc type -> (policy section, request, words that must appear). Numbers must match the policy section;
# tests/test_agent.py checks that they do.
MISSING = {
    "pay_stub": ("DOC-2", "Please upload your latest pay stub. It must end no more than 30 days before your application date.", ("pay stub", "application")),
    "bank_statement": ("DOC-3", "Please upload bank statements that cover the most recent 60 days.", ("bank statement",)),
    "w2": ("DOC-4", "Please upload your W-2 forms for the last 2 tax years.", ("W-2",)),
    "photo_id": ("IDV-1", "Please upload a photo ID: a driver's license, a state ID card or a passport.", ("ID",)),
}
NAMES = {"pay_stub": "pay stub", "bank_statement": "bank statement", "w2": "W-2", "photo_id": "photo ID"}


def find_gaps(borrower: Borrower, documents: list[StoredDocument], today: date) -> tuple[list[Gap], list[str]]:
    """Return (what to ask the borrower, what to tell staff)."""
    gaps: list[Gap] = []
    notes: list[str] = []

    # 1. Documents that were never uploaded.
    for doc_type in find_missing_documents(borrower.uploaded_documents, REQUIRED_DOCUMENTS):
        section, ask, must_mention = MISSING[doc_type]
        gaps.append(Gap(f"missing:{doc_type}", section, ask, must_mention))

    for doc_type in REQUIRED_DOCUMENTS:
        same_type = [d for d in documents if d.doc_type == doc_type]
        readable = [d for d in same_type if d.readability != "UNREADABLE"]
        # 2. Uploaded, but no copy can be read: policy says that counts as not received.
        if same_type and not readable:
            name = NAMES[doc_type]
            ask = f"We could not read your {name}. Please photograph the page again, flat, in good light, with all four corners visible."
            gaps.append(Gap(f"unreadable:{doc_type}", "IMG-2", ask, MISSING[doc_type][2][:1]))
        # 3. The newest readable ID has passed its expiration date.
        if doc_type == "photo_id" and readable:
            expires = _field(readable[-1], "expiration_date")
            if expires and expires < today.isoformat():  # dates written YYYY-MM-DD sort correctly as text
                ask = "The photo ID we have has passed its expiration date. Please upload a valid one."
                gaps.append(Gap("expired:photo_id", "IDV-2", ask, ("ID",)))

    flags = review_flags(borrower)
    # 4. Stated and documented income differ too much.
    if FLAG_INCOME in flags:
        ask = "The income on your application is different from the income in your documents. Please explain the difference in writing."
        gaps.append(Gap("income_mismatch", "INC-1", ask, ("income", "expla"), internal_rule=True))  # "expla" = explain or explanation

    # Everything below is for staff only.
    if FLAG_DTI in flags:
        notes.append("DTI needs review (DTI-2): a person must look at the file")
    for document in documents:
        label = f"{NAMES.get(document.doc_type, document.doc_type)} ({document.document_id[:8]})"
        if document.needs_review:
            notes.append(f"{label}: {'; '.join(document.review_reasons) or 'needs review'}")
        if document.fields_status in ("needs_review", "failed"):
            notes.append(f"{label}, values read by the AI: {'; '.join(document.fields_reasons) or document.fields_status}")
    return gaps, notes


def _field(document: StoredDocument, name: str):
    """The TRUSTED value of an extracted field, or None."""
    return ((document.fields or {}).get(name) or {}).get("value")
