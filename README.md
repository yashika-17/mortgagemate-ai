# MortgageMate AI

An educational, learn-by-building simulation of an AI-assisted mortgage operations
platform: document intake, extraction, validation, policy Q&A (RAG) and a
human-in-the-loop workflow agent.

> **Scope and safety**
> - Synthetic data only. No real borrower identities or financial documents.
> - The system **assists** human reviewers. It never approves, denies or
>   prices a loan. Consequential decisions stay with an authorized human.
> - LLM output is always validated before anything downstream uses it.

## Status

Sprint 0 (environment and project setup) is in progress.
See [SPRINT_STATUS.md](SPRINT_STATUS.md) for details.

## Planned stack

Python, FastAPI, Pydantic, PostgreSQL, SQLAlchemy, Alembic, Anthropic/OpenAI APIs,
LangGraph, a vector store (pgvector planned), PyMuPDF, OCR (Tesseract planned),
React, Pytest, Docker. Each tool is added only in the sprint that needs it.

## Getting started (Windows / PowerShell)

Requires Python 3.12 and Git.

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
