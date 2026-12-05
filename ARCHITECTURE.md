# Architecture

Status: **target design**. Nothing below is built yet except the repository itself.
Each section is filled in with real details as its sprint is completed.

## High-level view

```
 React dashboard (Sprint 11)
        |  HTTP / JSON
        v
 FastAPI backend (Sprint 3) ---------------------------+
   |            |             |              |          |
   v            v             v              v          v
 Document     Extraction    Policy RAG     Workflow    Integrations
 pipeline     service       service        agent       (webhooks, jobs)
 (Sprint 5)   (Sprint 6)    (Sprint 7)     (Sprint 8)  (Sprint 9)
   |            |             |              |
   |   LLM API (Anthropic / OpenAI) <--------+
   v            v             v              v
 PostgreSQL (Sprint 4) + vector index (pgvector, Sprint 7)
 File storage for uploaded synthetic PDFs (local folder -> object storage in prod)
```

## Request flow: a document upload

1. Loan officer uploads a synthetic PDF for a borrower (API).
2. Document pipeline extracts text (PyMuPDF; OCR if the page has no text layer).
3. Classifier labels it (pay stub, bank statement, W-2, ID, ...).
4. LLM extraction returns JSON → validated against a Pydantic schema.
5. Python business rules check completeness/consistency (e.g. income on pay stub
   vs. application).
6. Low confidence or failed checks → **human review queue**.
7. Workflow agent drafts a borrower follow-up for missing items → **human approves** before sending.

## Key principle: deterministic vs. probabilistic

| Deterministic (plain Python) | Probabilistic (LLM) |
|------------------------------|---------------------|
| Required-document checklist | Reading messy document text |
| Arithmetic, date and range checks | Extracting fields into JSON |
| Routing rules, permissions | Classifying ambiguous documents |
| Final state changes (after human approval) | Drafting messages, answering policy questions with citations |

## Planned folder layout (grows sprint by sprint)

```
mortgagemate-ai/
  app/            # Python package (from Sprint 2/3)
  tests/          # Pytest tests (from Sprint 2)
  data/samples/   # synthetic documents (committed)
  data/uploads/   # runtime uploads (git-ignored)
  frontend/       # React (Sprint 11)
```

## Decision log

| Date | Decision | Why | Alternatives |
|------|----------|-----|--------------|
| 2026-12-04 | Python 3.12 | Mature, supported by every library we plan to use | 3.13 (newer; occasional wheel gaps for ML/OCR libs) |
| 2026-12-04 | `venv` + `requirements.txt` | Built into Python, nothing extra to learn in Sprint 0 | `uv`, Poetry (faster/richer; may adopt later) |
| 2026-12-04 | Git with one branch per sprint | Isolates each sprint's work; mirrors real team workflow | Committing directly to `main` |
