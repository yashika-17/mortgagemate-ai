# Sprint Status

## Completed sprints

### Sprint 0: environment, Git, Python setup and architecture (closed 2026-12-15)
- Python 3.12.10, Git repo at `C:\Users\Lenovo\Projects\mortgagemate-ai`, `.venv`, `.env` (ignored).
- `.gitignore`, `.env.example`, `requirements.txt`, 7 documentation files.
- Check questions: 5 fundamentals + 2 follow-ups answered, reviewed in INTERVIEW_PREPARATION.md.
  - Follow-up A (leaked key): ✅ revoke/rotate the key. Missed: also `git rm --cached .env`
    and add it to `.gitignore`.
  - Follow-up B (venv for Python 3.9): ✅ a venv can't change the Python version.

### Sprint 1: Python fundamentals (closed 2026-12-19)
- Wrote the first deterministic rules in `app/rules.py`: `calculate_dti`, `needs_dti_review`,
  `find_missing_documents`, and `is_income_consistent` (written by the user).
- Synthetic borrowers in `app/sample_data.py`; report in `app/report.py`; assert checks in `app/check_rules.py`.
- Check question: why return False when stated income <= 0 instead of dividing?
  Answered correctly: divide-by-zero crashes, and negative income is invalid data.
- Mistake found and fixed: `=` (assign) vs `==` (compare) inside an `if`.

### Sprint 2: Borrower class, JSON, errors, Pytest (closed 2026-12-19)
- `Borrower` dataclass with validation, JSON loader with clear errors, 120 synthetic borrowers, portfolio summary.
- Code review after commit found 6 gaps (NaN, infinity, bool, wrong types, string document list, duplicate ids); fixed with tests.

### Sprint 3: FastAPI, REST, HTTP, Pydantic (closed 2026-12-19)
- 8 endpoints, safe document upload (type, size, file-signature, filename checks), paging and filtering. On GitHub.

### Sprint 4: SQL, PostgreSQL, SQLAlchemy, Alembic (closed 2026-12-19)
- ORM tables, `SqlBorrowerStore`, Alembic migration 0001, `DATABASE_URL` switch, `add_many` batches.
- Verified on a real start / stop / restart, and on a real PostgreSQL 16 server in GitHub Actions
  (migrations up/down, `alembic check`, HTTP smoke test with restart, all 1,126 tests).
- Bugs found by tests and fixed: in-memory duplicate-id race, SQLite lost-update on concurrent uploads,
  and a crash on import when `DATABASE_URL` pointed at a database with no tables (found by CI; the app is now built lazily).

### Sprint 5: PDFs, OCR, document classification (closed 2026-12-19)
- `app/extraction.py`: reads the PDF text layer; pages with almost no text are drawn as a picture and sent to OCR (Tesseract). Limits on page count, picture size, text length and OCR time; a broken, encrypted or hostile file becomes a warning, never a crash.
- `app/classifier.py`: rule-based (weighted phrases) pay stub / bank statement / W-2 / photo ID / unknown, with a confidence score and the phrases that matched. Refuses to guess on thin evidence or a tie.
- `app/documents.py`: combines both and adds review reasons (type mismatch, unknown, weak evidence, unreadable, no OCR).
- Results are stored per document (Alembic migration 0002); new text endpoint; `/review` lists documents needing review.
- Fake sample documents in `data/samples/`; Tesseract 5.4 installed locally and in CI.
- Verified: 1,185 tests pass locally with real OCR, and GitHub Actions run #10 passed (PostgreSQL + Tesseract on Linux); migration up/down/check on SQLite; real server upload of a scanned PDF and a mismatched PDF, and the results survive a restart.

## Current sprint
**Sprint 6: LLM engineering: structured extraction** (not started)

### To do
- [ ] Open comprehension questions (Sprint 3: why check a file's real bytes; Sprint 4: why a database `UNIQUE` rule instead of checking in Python first; Sprint 5: why store a mismatched document and flag it instead of rejecting the upload).

## Concepts learned (verified)
- Git vs. GitHub; staging area; secrets in `.env`; venv isolates packages, not Python versions.
- Functions, conditionals, loops, f-strings, `==` vs `=`, guarding against divide-by-zero.

## Concepts still to practise
- Undoing a committed secret: `git rm --cached` + `.gitignore` + rotate the key.
- Terminal navigation (`cd`, `ls`, knowing which folder you're in).

## Tests executed
Sprint 0: environment checks only.
Sprint 3: 838 passed; real server checked with curl.
Sprint 5: 1,185 passed locally incl. real OCR (data/samples).
Sprint 4: 1,124 passed locally; start/stop/restart persistence checked on a real server; PostgreSQL run in CI.

## Known issues
- Docker and PostgreSQL are not installed locally; PostgreSQL is exercised in GitHub Actions only. Install Docker later for local PostgreSQL.
- Repository is public on GitHub: yashika-17/mortgagemate-ai.

## Next steps
Sprint 6 (LLM structured extraction with schema validation, confidence and review flags).
