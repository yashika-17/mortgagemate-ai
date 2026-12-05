# Project Plan

Every sprint follows the same loop: **explain → small example → build one piece →
run/test → fix → exercise → check understanding → update docs.**
A sprint is closed only after the exercises and questions show the concepts landed.

| # | Sprint | Builds in MortgageMate |
|---|--------|------------------------|
| 0 | Environment, Git, Python setup, architecture | Repo, venv, docs skeleton |
| 1 | Python fundamentals | Small scripts on synthetic borrower data |
| 2 | Advanced Python: OOP, exceptions, JSON, files, modules | `Borrower` / `Document` classes, JSON loaders, validation rules |
| 3 | FastAPI, REST, HTTP, Pydantic | Borrower and document upload API (in-memory storage) |
| 4 | SQL, PostgreSQL, SQLAlchemy, Alembic | Persist borrowers, documents, extractions |
| 5 | PDFs, OCR, classification | Text extraction, OCR path, rule-based classifier first |
| 6 | LLM engineering | Structured extraction with schema validation, confidence, review flags |
| 7 | RAG | Policy ingestion, chunking, embeddings, cited Q&A, retrieval eval |
| 8 | LangGraph agents | Workflow agent: check docs → find gaps → draft follow-up → human approval |
| 9 | Integrations and automation | Webhooks, background jobs, retries, idempotency |
| 10 | Production engineering | Tests, logging, monitoring, security, Docker |
| 11 | Frontend and portfolio | React dashboard, E2E tests, docs, system design, interview prep |

## Ordering notes

- Sprint 3 (FastAPI) stores data in memory first, so HTTP and databases are not
  learned at the same time. Sprint 4 swaps the storage layer for PostgreSQL.
- Testing is not left to Sprint 10: Pytest is introduced as soon as there is code
  worth testing (Sprint 2), and every sprint after that adds tests.
- Docker is introduced in Sprint 4 to run PostgreSQL, before full app
  containerisation in Sprint 10. (Docker is not installed yet; see SPRINT_STATUS.)

## Non-negotiable rules for the product

1. Synthetic data only.
2. No automated lending decisions. The agent can flag, summarize and draft;
   a human approves anything that leaves the system or affects a loan file.
3. Deterministic business rules (in Python) are kept separate from probabilistic
   LLM output, and LLM output is validated before use.
