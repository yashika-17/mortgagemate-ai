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

from sqlalchemy import Engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.documents import DocumentAnalysis
from app.models import Borrower
from app.orm import BorrowerRow, DocumentRow
from app.store import BorrowerNotFoundError, DocumentNotFoundError, DuplicateBorrowerError, StoredDocument


def _to_borrower(row: BorrowerRow) -> Borrower:
    """Database row -> our Borrower object (which re-checks the data, as always)."""
    return Borrower(
        borrower_id=row.borrower_id,
        name=row.name,
        stated_monthly_income=row.stated_monthly_income,
        documented_monthly_income=row.documented_monthly_income,
        monthly_debt_payments=row.monthly_debt_payments,
        uploaded_documents=list(row.uploaded_documents),
    )


def _to_row(borrower: Borrower) -> BorrowerRow:
    return BorrowerRow(
        borrower_id=borrower.borrower_id,
        name=borrower.name,
        stated_monthly_income=borrower.stated_monthly_income,
        documented_monthly_income=borrower.documented_monthly_income,
        monthly_debt_payments=borrower.monthly_debt_payments,
        uploaded_documents=list(borrower.uploaded_documents),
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
