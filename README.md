# MortgageMate AI

[![tests](https://github.com/yashika-17/mortgagemate-ai/actions/workflows/tests.yml/badge.svg)](https://github.com/yashika-17/mortgagemate-ai/actions/workflows/tests.yml)

An educational, learn-by-building simulation of an AI-assisted mortgage operations
platform: document intake, extraction, validation, policy Q&A (RAG) and a
human-in-the-loop workflow agent.

> **Scope and safety**
> - Synthetic data only. No real borrower identities or financial documents.
> - The system **assists** human reviewers. It never approves, denies or
>   prices a loan. Consequential decisions stay with an authorized human.
> - LLM output is always validated before anything downstream uses it.

## Status

Built in 12 sprints. Sprints 0-6 are done; see [SPRINT_STATUS.md](SPRINT_STATUS.md) and [PROJECT_PLAN.md](PROJECT_PLAN.md).

| Sprint | What it added | State |
|--------|---------------|-------|
| 0 | Repo, environment, architecture docs | done |
| 1 | Deterministic business rules: DTI, missing documents, income consistency | done |
| 2 | `Borrower` model with validation, JSON loader, 120 synthetic borrowers, 640 tests | done |
| 3 | FastAPI: borrower and document-upload API, paging, rule-based review, 198 API tests | done |
| 4 | SQLAlchemy + Alembic migrations; the same API now runs on a real database (SQLite locally, PostgreSQL in CI); concurrency tests | done |
| 5 | Document pipeline: read PDFs (text layer, then OCR for scans), rule-based classifier, mismatch and unreadable files flagged for a human | in progress |
| 6 | LLM structured extraction: the model returns fields with confidence and quotes, and Python checks every value (grounding, types, cross-field sanity) before trusting it; answer-key evaluation | done |
| 7-11 |  RAG, LangGraph agent, integrations, production hardening, React dashboard | planned |

## What works today

- Rules in plain Python (`app/rules.py`) that flag a loan file for human review. They never decide anything.
- A web API (`app/main.py`) to create borrowers, upload PDF/PNG/JPEG documents (type, size and file-signature checks), and get a review of each file.
- Uploaded documents are read (PDF text, or OCR for scans and photos), classified as pay stub / bank statement / W-2 / photo ID with plain rules, and flagged for a human when the type does not match, the text is unreadable, or OCR is missing.
- An LLM can read a stored document into fields (`POST /borrowers/{id}/documents/{doc_id}/extract`). Every value must be backed by a quote that really appears in the document, or it is withheld and the file is flagged. Off unless model credentials are set.
- Data can be stored in a database (SQLite or PostgreSQL) with versioned migrations, so it survives restarts.
- Over 1,100 automated tests, run on every push by GitHub Actions, including against a real PostgreSQL server.

Run the API with the 120 fake borrowers loaded, then open <http://127.0.0.1:8000/docs>:

```powershell
python -m uvicorn app.main:app --reload
```

Keep the data in a database instead of memory:

```powershell
$env:DATABASE_URL = "sqlite:///mortgagemate.db"
alembic upgrade head
python -m uvicorn app.main:app --reload
```

Turn on LLM field extraction (optional; costs a few cents per document). It is OFF by default. Read [docs/LLM_DATA_HANDLING.md](docs/LLM_DATA_HANDLING.md) (exactly what is sent, what is removed first), then switch it on with `MORTGAGEMATE_LLM=on` plus either an API key or an `ant auth login` sign-in:

```powershell
$env:MORTGAGEMATE_LLM = "on"
$env:ANTHROPIC_API_KEY = "...your key, never committed..."
python -m app.eval_extraction   # grades the model against the answer key first
```

Make the fake sample documents (PDF, scanned PDF, PNG; written to `data/samples/`):

```powershell
python -m app.sample_documents
```

Run the tests: `python -m pytest -q`

## Planned stack

Python, FastAPI, Pydantic, PostgreSQL, SQLAlchemy, Alembic, Anthropic/OpenAI APIs,
LangGraph, a vector store (pgvector planned), PyMuPDF, OCR (Tesseract planned),
React, Pytest, Docker. Each tool is added only in the sprint that needs it.

## Getting started (Windows / PowerShell)

Requires Python 3.12 and Git. Scanned documents also need the Tesseract OCR program
(without it everything still works; scans are just flagged for human review):
`winget install -e --id UB-Mannheim.TesseractOCR` on Windows, `sudo apt install tesseract-ocr` on Linux.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env   # then fill in values; .env is never committed
```

## Documentation

| File | Purpose |
|------|---------|
| [PROJECT_PLAN.md](PROJECT_PLAN.md) | Sprint-by-sprint plan |
| [ARCHITECTURE.md](ARCHITECTURE.md) | System design and decisions |
| [SPRINT_STATUS.md](SPRINT_STATUS.md) | Progress, tests, known issues |
| [LEARNING_NOTES.md](LEARNING_NOTES.md) | Concepts learned, in my own words |
| [INTERVIEW_PREPARATION.md](INTERVIEW_PREPARATION.md) | Questions and how to explain the project |
| [CHANGELOG.md](CHANGELOG.md) | What changed, when |
| [CODE_WALKTHROUGH.md](CODE_WALKTHROUGH.md) | Every file explained in plain words |
