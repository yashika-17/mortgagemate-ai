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
 PostgreSQL (Sprint 4); policy index in memory, built from data/policies/ (Sprint 7)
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
| 2026-12-20 | Policy index in memory, not pgvector | 53 sections are searched in well under a second and rebuilt at start-up; a vector database would add a server extension for no gain | pgvector, once there are many thousands of sections or they change while running |
| 2026-12-20 | Local LSA embeddings | No download, key or data leaving the machine; repeatable in CI. Any object with `embed(texts)` can replace it | A neural model (local or hosted): better with unseen wording, but must prove it on `app.eval_policy` |
| 2026-12-20 | The agent's path is fixed (LangGraph edges in Python); the AI only fills two boxes | Predictable, testable, and the AI cannot skip a check or invent a step | Letting the model choose tools and order: more flexible, much harder to trust here |
| 2026-12-20 | Human approval is a database row, not a paused LangGraph run | Survives restarts, can be listed as a queue, and one SQL UPDATE guarantees a single decision | LangGraph `interrupt` with a checkpoint database: a second place to store state |
| 2026-12-20 | Gaps name their policy section directly instead of searching | The right page is already known; searching could only add mistakes | RAG search, which stays for free questions |
| 2026-12-20 | Policies are Markdown files in Git | Every rule change is reviewed and has a history | Database table with an editing screen |
