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

## Current sprint
**Sprint 3: FastAPI, REST, HTTP, Pydantic** (branch `sprint-3/fastapi`)

Built: 8 endpoints, upload with 5 safety checks, paging and filtering, in-memory store, 198 API tests.
Verified with a real uvicorn server and curl, not just TestClient.

### To do
- [ ] One short comprehension question.
- [ ] Push to GitHub (needs the user to create an empty repository).

## Concepts learned (verified)
- Git vs. GitHub; staging area; secrets in `.env`; venv isolates packages, not Python versions.
- Functions, conditionals, loops, f-strings, `==` vs `=`, guarding against divide-by-zero.

## Concepts still to practise
- Undoing a committed secret: `git rm --cached` + `.gitignore` + rotate the key.
- Terminal navigation (`cd`, `ls`, knowing which folder you're in).

## Tests executed
Sprint 0: environment checks only.
Sprint 3: `python -m pytest -q` -> 838 passed; real server checked with curl..

## Known issues
- Docker and PostgreSQL not installed (not needed until Sprint 4).
- No GitHub remote yet (project is local only).

## Next steps
Sprint 4 (SQL, PostgreSQL, SQLAlchemy, Alembic): replace the in-memory store.
