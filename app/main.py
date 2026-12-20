"""The web API (FastAPI). Start it with:

    python -m uvicorn app.main:app --reload

By default data lives in memory. To keep it in a database instead, set DATABASE_URL
and create the tables first (see README):  alembic upgrade head

then open http://127.0.0.1:8000/docs for an interactive page where you can try
every endpoint with buttons. (uvicorn is the program that actually listens for
web requests; FastAPI is the code that decides what to answer.)

HTTP in one minute: a client sends a REQUEST (a method like GET/POST, a path like
/borrowers/B-001, optional data) and the server sends back a RESPONSE (a status
code like 200 = ok, 404 = not found, 422 = bad data, plus data).
"""

import json
import os
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date, datetime, timezone
from functools import lru_cache

from fastapi.concurrency import run_in_threadpool
from fastapi import FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile

from app.agent import build_agent, is_out_of_date, run_agent
from app.borrower_message import wording_problems
from app.documents import analyze_document
from app.extraction import tesseract_ocr
from app.field_extraction import build_request_preview, extract_fields
from app.llm import llm_from_environment, load_llm_settings
from app.loader import load_borrowers
from app.mailer import allowed_domains_from_environment, mailer_from_environment, recipient_problem
from app.models import Borrower, InvalidBorrowerError
from app.outbox import enqueue_for_draft, iso, process_outbox
from app.policy_index import Hit, default_index
from app.policy_qa import answer_question
from app.portfolio import review_flags, summarize
from app.reminders import run_reminders
from app.rules import calculate_dti, find_missing_documents
from app.sample_data import REQUIRED_DOCUMENTS
from app.webhooks import MAX_BODY_BYTES, signature_problem
from app.worker import OutboxWorker
from app.schemas import (
    AgentRunOut,
    ApproveIn,
    BorrowerIn,
    BorrowerOut,
    BorrowerPage,
    DocType,
    DocumentOut,
    DocumentTextOut,
    DraftOut,
    DraftStatus,
    ExtractionOut,
    OutboxOut,
    OutboxRunOut,
    PassageOut,
    PolicyAnswerOut,
    PolicyOut,
    QuestionIn,
    RejectIn,
    RemindersOut,
    RetryIn,
    ReviewOut,
    SummaryOut,
    WebhookIn,
    WebhookOut,
)
from app.store import (
    BorrowerNotFoundError,
    DocumentNotFoundError,
    DraftNotFoundError,
    DraftNotPendingError,
    DuplicateBorrowerError,
    InMemoryBorrowerStore,
    MessageDraft,
    OutboxItemNotFoundError,
    OutboxItemNotRetryableError,
)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB

# The first bytes of a real file reveal its true type ("magic bytes"). A client can
# LIE in the content-type header, so we check the actual content too.
FILE_SIGNATURES = {
    "application/pdf": b"%PDF-",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
}


FROM_ENVIRONMENT = object()  # "read the allowed domains from the environment" (None would mean "any address")


def create_app(
    seed: bool = False,
    store=None,
    ocr=tesseract_ocr,
    llm=None,
    mailer=None,
    allowed_domains=FROM_ENVIRONMENT,
    webhook_secret: str | None = None,
    worker_interval: float | None = None,
) -> FastAPI:
    """Build the app.

    `store` is where data lives: an InMemoryBorrowerStore (the default) or a
    SqlBorrowerStore. `seed=True` pre-loads the 120 fake borrowers, but only if the
    store is still empty, so restarting against a real database never duplicates them.

    `ocr` reads the text out of scanned pages. Tests pass a fake one so they do not need
    the real OCR program installed.

    `llm` reads fields out of document text (Sprint 6) and writes policy answers (Sprint 7).
    None = switched off: the extract endpoint answers 503, and policy questions get the matching
    policy sections without a written answer. Tests pass a fake LLM that returns pre-written answers.

    `mailer` sends approved messages (Sprint 9). None = sending is switched off: approved messages
    still wait safely in the outbox. `allowed_domains` are the only domains mail may go to (None = any valid address, for real mail).
    `webhook_secret` signs incoming webhooks; None = the webhook answers 503.
    `worker_interval` (seconds) starts a background thread that sends the queue while the server runs.

    Tests call create_app() to get a fresh empty app each time, so they never
    affect each other.
    """
    domains = allowed_domains_from_environment() if allowed_domains is FROM_ENVIRONMENT else allowed_domains  # None = any address
    if store is None:
        store = InMemoryBorrowerStore()
    if seed and not store.all():
        store.add_many(load_borrowers())  # one batch: all 120 or none

    @asynccontextmanager
    async def lifespan(_app):
        worker = None
        if mailer is not None and worker_interval:
            worker = OutboxWorker(store, mailer, domains, worker_interval)
            worker.start()
        yield
        if worker is not None:
            await run_in_threadpool(worker.stop)

    app = FastAPI(
        title="MortgageMate AI",
        version="0.9.0",
        description="Synthetic data only. Flags files for human review; never decides a loan.",
        lifespan=lifespan,
    )

    def find_borrower(borrower_id: str) -> Borrower:
        """Look up a borrower or answer 404 (not found)."""
        try:
            return store.get(borrower_id)
        except BorrowerNotFoundError:
            raise HTTPException(status_code=404, detail=f"borrower {borrower_id} not found") from None

    # ---- health ----------------------------------------------------------
    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    # ---- borrowers -------------------------------------------------------
    @app.post("/borrowers", response_model=BorrowerOut, status_code=201)
    def create_borrower(payload: BorrowerIn) -> Borrower:
        # By here Pydantic has already validated `payload`. Borrower() adds our own checks.
        try:
            borrower = Borrower(**payload.model_dump())
        except InvalidBorrowerError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        try:
            return store.add(borrower)
        except DuplicateBorrowerError:
            raise HTTPException(status_code=409, detail=f"borrower {borrower.borrower_id} already exists") from None

    @app.get("/borrowers", response_model=BorrowerPage)
    def list_borrowers(
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
        needs_review: bool | None = Query(None, description="true = only files with flags, false = only clean files"),
    ) -> dict:
        borrowers = store.all()
        if needs_review is not None:
            borrowers = [b for b in borrowers if bool(review_flags(b)) is needs_review]
        return {
            "total": len(borrowers),
            "limit": limit,
            "offset": offset,
            "items": borrowers[offset : offset + limit],  # slicing = "from offset, take limit items"
        }

    @app.get("/borrowers/{borrower_id}", response_model=BorrowerOut)
    def get_borrower(borrower_id: str) -> Borrower:
        return find_borrower(borrower_id)

    # ---- documents -------------------------------------------------------
    @app.post("/borrowers/{borrower_id}/documents", response_model=DocumentOut, status_code=201)
    async def upload_document(
        borrower_id: str,
        doc_type: DocType = Form(...),
        file: UploadFile = File(...),
    ):
        find_borrower(borrower_id)  # 404 first if the borrower does not exist

        if file.content_type not in FILE_SIGNATURES:
            raise HTTPException(status_code=415, detail="only PDF, PNG or JPEG files are accepted")

        # Read at most MAX+1 bytes: if we got more than MAX, the file is too big,
        # and we never load a huge file fully into memory.
        content = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="file is larger than 5 MB")
        if not content:
            raise HTTPException(status_code=400, detail="file is empty")
        if not content.startswith(FILE_SIGNATURES[file.content_type]):
            raise HTTPException(status_code=415, detail="file content does not match its declared type")

        # Keep only the last part of the filename: "../../evil.pdf" becomes "evil.pdf".
        safe_name = (file.filename or "upload").replace("\\", "/").split("/")[-1][:200] or "upload"

        # Read the file and decide whether a human should look at it. This is CPU work (and
        # OCR can take seconds), so run it in a worker thread instead of freezing the server.
        analysis = await run_in_threadpool(analyze_document, content, file.content_type, doc_type, ocr)
        return store.add_document(borrower_id, doc_type, safe_name, file.content_type, content, analysis)

    @app.delete("/borrowers/{borrower_id}/documents/{document_id}", status_code=204)
    def delete_document(borrower_id: str, document_id: str):
        """Delete a document AND everything read from it (the file, its text, its extracted fields)."""
        find_document(borrower_id, document_id)  # 404 if the borrower or the document is unknown
        try:
            store.delete_document(borrower_id, document_id)
        except DocumentNotFoundError:
            raise HTTPException(status_code=404, detail=f"document {document_id} not found") from None

    @app.get("/borrowers/{borrower_id}/documents", response_model=list[DocumentOut])
    def list_documents(borrower_id: str):
        find_borrower(borrower_id)
        return store.documents_for(borrower_id)

    def find_document(borrower_id: str, document_id: str):
        find_borrower(borrower_id)
        for document in store.documents_for(borrower_id):
            if document.document_id == document_id:
                return document
        raise HTTPException(status_code=404, detail=f"document {document_id} not found")

    def extraction_out(document) -> dict:
        return {
            "document_id": document.document_id,
            "status": document.fields_status,
            "model": document.fields_model,
            "fields": document.fields or {},
            "reasons": document.fields_reasons,
        }

    @app.get("/borrowers/{borrower_id}/documents/{document_id}/text", response_model=DocumentTextOut)
    def document_text(borrower_id: str, document_id: str):
        document = find_document(borrower_id, document_id)
        return {
            "document_id": document.document_id,
            "extraction_method": document.extraction_method,
            "text": document.extracted_text,
        }

    @app.post("/borrowers/{borrower_id}/documents/{document_id}/extract", response_model=ExtractionOut)
    async def extract_document_fields(borrower_id: str, document_id: str):
        """Have the LLM read this document's text into fields. Costs money, so it is an explicit action."""
        document = find_document(borrower_id, document_id)
        if llm is None:
            raise HTTPException(status_code=503, detail="field extraction is not configured (no model credentials)")
        if not document.extracted_text.strip():
            raise HTTPException(status_code=409, detail="this document has no text to read (see its review reasons)")
        # The model call takes seconds: run it in a worker thread so the server stays responsive.
        result = await run_in_threadpool(extract_fields, document.extracted_text, document.doc_type, llm)
        try:
            saved = store.save_extraction(borrower_id, document_id, result)
        except DocumentNotFoundError:
            raise HTTPException(status_code=404, detail=f"document {document_id} not found") from None
        return extraction_out(saved)

    @app.get("/borrowers/{borrower_id}/documents/{document_id}/extract/preview")
    def extract_preview(borrower_id: str, document_id: str) -> dict:
        """Show EXACTLY what would be sent to the model for this document. Sends nothing."""
        document = find_document(borrower_id, document_id)
        preview = build_request_preview(document.extracted_text, document.doc_type)
        preview["llm_enabled"] = llm is not None
        return preview

    @app.get("/borrowers/{borrower_id}/documents/{document_id}/fields", response_model=ExtractionOut)
    def document_fields(borrower_id: str, document_id: str):
        return extraction_out(find_document(borrower_id, document_id))

    # ---- review (our rules from rules.py / portfolio.py) --------------------
    @app.get("/borrowers/{borrower_id}/review", response_model=ReviewOut)
    def review_borrower(borrower_id: str) -> dict:
        borrower = find_borrower(borrower_id)
        flags = review_flags(borrower)
        flagged_documents = [
            d.document_id
            for d in store.documents_for(borrower_id)
            if d.needs_review or d.fields_status in ("needs_review", "failed")
        ]
        return {
            "borrower_id": borrower.borrower_id,
            "dti": calculate_dti(borrower.monthly_debt_payments, borrower.documented_monthly_income),
            "missing_documents": find_missing_documents(borrower.uploaded_documents, REQUIRED_DOCUMENTS),
            "flags": flags,
            "documents_needing_review": flagged_documents,
            "needs_human_review": bool(flags) or bool(flagged_documents),
        }

    # ---- policy questions (RAG: search our policies, then answer with checked citations) ------
    def passage_out(hit: Hit) -> dict:
        return {name: getattr(hit.chunk, name) for name in PassageOut.model_fields}

    @app.get("/policy/documents", response_model=list[PolicyOut])
    def list_policies() -> list[dict]:
        return [
            {
                "policy_id": policy.policy_id,
                "title": policy.title,
                "version": policy.version,
                "effective": policy.effective,
                "status": policy.status,
                "sections": [f"{chunk.chunk_id} {chunk.heading}" for chunk in policy.chunks],
            }
            for policy in default_index().policies
        ]

    @app.post("/policy/search", response_model=list[PassageOut])
    def search_policy(payload: QuestionIn) -> list[dict]:
        """The closest policy sections. Never uses the AI model."""
        return [passage_out(hit) for hit in default_index().search(payload.question)]

    @app.post("/policy/ask", response_model=PolicyAnswerOut)
    def ask_policy(payload: QuestionIn) -> dict:
        """Answer from policy, with citations Python has checked. Uses the model if it is switched on (costs money)."""
        # A plain `def` endpoint already runs in a worker thread, so a slow model call does not freeze the server.
        answer = answer_question(payload.question, default_index(), llm)
        return {
            "status": answer.status,
            "statements": [vars(statement) for statement in answer.statements],
            "passages": [passage_out(hit) for hit in answer.passages],
            "reasons": answer.reasons,
            "model": answer.model,
        }

    # ---- the workflow agent: checks a file, drafts a message, and waits for a person ------
    @lru_cache(maxsize=1)  # build the graph on first use, then reuse it
    def agent():
        return build_agent(store, default_index(), llm)

    def find_draft(draft_id: str) -> MessageDraft:
        try:
            return store.get_draft(draft_id)
        except DraftNotFoundError:
            raise HTTPException(status_code=404, detail=f"draft {draft_id} not found") from None

    def decide(draft_id: str, *args, **kwargs) -> dict:
        try:
            return asdict(store.decide_draft(draft_id, *args, **kwargs))
        except DraftNotPendingError as error:
            raise HTTPException(status_code=409, detail=f"this draft is already {error}") from None

    @app.post("/borrowers/{borrower_id}/agent/run", response_model=AgentRunOut)
    def run_workflow(borrower_id: str) -> dict:
        """Check the file and, if something is missing, draft ONE message. Sends nothing."""
        find_borrower(borrower_id)
        return asdict(run_agent(agent(), borrower_id))

    @app.get("/drafts", response_model=list[DraftOut])
    def list_drafts(status: DraftStatus | None = None, borrower_id: str | None = None) -> list[dict]:
        """The to-do list for staff: /drafts?status=pending"""
        return [asdict(draft) for draft in store.list_drafts(status, borrower_id)]

    @app.get("/drafts/{draft_id}", response_model=DraftOut)
    def get_draft(draft_id: str) -> dict:
        return asdict(find_draft(draft_id))

    @app.post("/drafts/{draft_id}/approve", response_model=DraftOut)
    def approve_draft(draft_id: str, payload: ApproveIn) -> dict:
        """A person agrees to this message, with or without edits. The exact text they saw is what is stored."""
        draft = find_draft(draft_id)
        if draft.status == "pending" and is_out_of_date(draft, store, date.today()):
            raise HTTPException(status_code=409, detail="the file has changed since this draft was written; run the agent again")
        if payload.edited_body is not None:
            # People can slip too: the "never promise an outcome" rule (COM-4) applies to everyone.
            problems = wording_problems(payload.edited_body)
            if problems:
                raise HTTPException(status_code=422, detail=f"the edited message cannot be used: {'; '.join(problems)}")
        approved = decide(draft_id, "approved", payload.reviewer, body=payload.edited_body)
        # Queue it for sending. Nothing is sent inside this click: the outbox worker does that (app/outbox.py).
        enqueue_for_draft(store, store.get_draft(draft_id), domains)
        return approved

    @app.post("/drafts/{draft_id}/reject", response_model=DraftOut)
    def reject_draft(draft_id: str, payload: RejectIn) -> dict:
        find_draft(draft_id)
        return decide(draft_id, "rejected", payload.reviewer, payload.reason)

    # ---- sending: the outbox, reminders and the incoming webhook (Sprint 9) ------------
    def find_outbox_item(outbox_id: str):
        try:
            return store.get_outbox(outbox_id)
        except OutboxItemNotFoundError:
            raise HTTPException(status_code=404, detail=f"outbox item {outbox_id} not found") from None

    @app.get("/mail/status")
    def mail_status() -> dict:
        """How sending is set up. Never shows the password."""
        kind = type(mailer).__name__ if mailer is not None else None
        return {
            "sending": {"SmtpMailer": "real e-mail (SMTP)", "FileMailer": "test inbox (files only, nothing is sent)"}.get(kind, kind or "off"),
            "from": getattr(mailer, "sender", None),
            "smtp_host": getattr(mailer, "host", None),
            "any_recipient_allowed": domains is None,
            "allowed_domains": sorted(domains) if domains is not None else None,
            "background_sender": bool(worker_interval),
        }

    @app.get("/outbox", response_model=list[OutboxOut])
    def list_outbox(status: str | None = None, borrower_id: str | None = None) -> list[dict]:
        return [asdict(item) for item in store.list_outbox(status, borrower_id)]

    @app.get("/outbox/{outbox_id}", response_model=OutboxOut)
    def get_outbox_item(outbox_id: str) -> dict:
        return asdict(find_outbox_item(outbox_id))

    @app.post("/outbox/process", response_model=OutboxRunOut)
    def process_now() -> dict:
        """Send everything that is due, once. (The background worker does the same thing on a timer.)"""
        if mailer is None:
            raise HTTPException(status_code=503, detail="sending is not configured; approved messages wait in the outbox")
        return asdict(process_outbox(store, mailer, domains))

    @app.post("/outbox/{outbox_id}/retry", response_model=OutboxOut)
    def retry_outbox_item(outbox_id: str, payload: RetryIn | None = None) -> dict:
        """A person puts a failed or uncertain message back in the queue, optionally with a corrected address."""
        item = find_outbox_item(outbox_id)
        address = payload.to_address if payload and payload.to_address is not None else find_borrower(item.borrower_id).email
        problem = recipient_problem(address, domains)
        if problem:
            raise HTTPException(status_code=422, detail=problem)
        try:
            return asdict(store.requeue_outbox(outbox_id, iso(datetime.now(timezone.utc)), address))
        except OutboxItemNotRetryableError as error:
            raise HTTPException(status_code=409, detail=f"only a failed or uncertain message can be retried, this one is {error}") from None

    @app.post("/reminders/run", response_model=RemindersOut)
    def run_reminders_now() -> dict:
        """Draft a reminder for every borrower who was written to days ago and still has gaps. Sends nothing."""
        return {"drafted": run_reminders(store, agent())}

    @app.post("/webhooks/documents", response_model=WebhookOut)
    async def documents_webhook(
        request: Request,
        x_timestamp: str | None = Header(None),
        x_signature: str | None = Header(None),
    ) -> dict:
        """Another system tells us documents arrived. We verify, de-duplicate, then run the agent (a draft, never a send)."""
        if not webhook_secret:
            raise HTTPException(status_code=503, detail="webhooks are not configured")
        body = await request.body()
        if len(body) > MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="body too large")
        problem = signature_problem(webhook_secret, x_timestamp, x_signature, body)
        if problem:
            raise HTTPException(status_code=401, detail=problem)
        try:
            event = WebhookIn(**json.loads(body))
        except (ValueError, TypeError):
            raise HTTPException(status_code=422, detail="the body must be JSON with event_id and borrower_id") from None
        find_borrower(event.borrower_id)  # 404 for an unknown borrower, and the event is not recorded
        if not store.record_event(event.event_id):
            return {"status": "duplicate"}  # we already handled this one: acknowledge, do nothing
        try:
            result = await run_in_threadpool(run_agent, agent(), event.borrower_id)
        except Exception:
            store.forget_event(event.event_id)  # so the sender's retry is handled instead of ignored
            raise HTTPException(status_code=500, detail="the agent failed; please retry this event") from None
        return {"status": "handled", "agent_status": result.status}

    @app.get("/summary", response_model=SummaryOut)
    def get_summary() -> dict:
        return summarize(store.all())

    return app


def store_from_environment():
    """Use a database if DATABASE_URL is set; otherwise keep everything in memory."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        return InMemoryBorrowerStore()
    from app.db import make_engine  # imported here so plain in-memory use needs no database code
    from app.sql_store import SqlBorrowerStore

    return SqlBorrowerStore(make_engine(url))


# The app uvicorn starts (`uvicorn app.main:app`). It is built LAZILY: only when something
# actually asks for `app`, not when this file is merely imported. Otherwise just importing
# app.main (as the tests do) would connect to the database and seed it, and crash if the
# tables did not exist yet. (This is a Python feature: a module-level __getattr__ runs
# when someone asks the module for a name it does not have.)
_server_app = None


def __getattr__(name: str):
    global _server_app
    if name == "app":
        if _server_app is None:
            load_llm_settings()
            _server_app = create_app(
                seed=True,
                store=store_from_environment(),
                llm=llm_from_environment(),
                mailer=mailer_from_environment(),
                webhook_secret=os.environ.get("MORTGAGEMATE_WEBHOOK_SECRET") or None,
                # The background sender is opt-in: MORTGAGEMATE_WORKER=on
                worker_interval=10.0 if os.environ.get("MORTGAGEMATE_WORKER", "").lower() == "on" else None,
            )
        return _server_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
