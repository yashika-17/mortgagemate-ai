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

from app.documents import DocumentAnalysis
from app.models import Borrower


class DuplicateBorrowerError(Exception):
    """A borrower with this id already exists."""


class BorrowerNotFoundError(Exception):
    """No borrower has this id."""


class DocumentNotFoundError(Exception):
    """This borrower has no document with this id."""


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


# Older name, kept so any earlier code that says `BorrowerStore` still works.
BorrowerStore = InMemoryBorrowerStore
