"""In-memory storage: a Python dictionary that pretends to be a database.

"In memory" means everything vanishes when the server stops. That is on purpose
for Sprint 3: we learn HTTP first, and Sprint 4 swaps this class for PostgreSQL
without the API code having to change (it only calls the methods below).
"""

import uuid
from dataclasses import dataclass

from app.models import Borrower


class DuplicateBorrowerError(Exception):
    """A borrower with this id already exists."""


class BorrowerNotFoundError(Exception):
    """No borrower has this id."""


@dataclass
class StoredDocument:
    """One uploaded file plus facts about it. `content` is the raw file bytes."""

    document_id: str
    borrower_id: str
    doc_type: str      # "pay_stub", "w2", ...
    filename: str
    content_type: str  # "application/pdf", "image/png", ...
    size_bytes: int
    content: bytes     # kept so Sprint 5 (OCR) can read the file later


class BorrowerStore:
    def __init__(self) -> None:
        # Two dictionaries: look things up by borrower_id instantly.
        self._borrowers: dict[str, Borrower] = {}
        self._documents: dict[str, list[StoredDocument]] = {}

    def add(self, borrower: Borrower) -> Borrower:
        if borrower.borrower_id in self._borrowers:
            raise DuplicateBorrowerError(borrower.borrower_id)
        self._borrowers[borrower.borrower_id] = borrower
        self._documents[borrower.borrower_id] = []
        return borrower

    def get(self, borrower_id: str) -> Borrower:
        try:
            return self._borrowers[borrower_id]
        except KeyError:  # a dictionary raises KeyError when the key is missing
            raise BorrowerNotFoundError(borrower_id) from None

    def all(self) -> list[Borrower]:
        return list(self._borrowers.values())

    def add_document(
        self, borrower_id: str, doc_type: str, filename: str, content_type: str, content: bytes
    ) -> StoredDocument:
        borrower = self.get(borrower_id)  # raises BorrowerNotFoundError if unknown
        document = StoredDocument(
            document_id=str(uuid.uuid4()),  # a random unique id like "3f2b8c1e-..."
            borrower_id=borrower_id,
            doc_type=doc_type,
            filename=filename,
            content_type=content_type,
            size_bytes=len(content),
            content=content,
        )
        self._documents[borrower_id].append(document)
        # The rules look at borrower.uploaded_documents, so keep that list in sync.
        if doc_type not in borrower.uploaded_documents:
            borrower.uploaded_documents.append(doc_type)
        return document

    def documents_for(self, borrower_id: str) -> list[StoredDocument]:
        self.get(borrower_id)
        return list(self._documents[borrower_id])
