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

## Current sprint
**Sprint 2: Advanced Python and first Pytest tests** (branch `sprint-2/oop-json-pytest`)

Goal: Borrower/Document classes, exceptions, JSON loading, and 100+ edge-case tests.

### To do
- [x] Pytest suite for the rules: 462 cases in `tests/test_rules.py` (edge cases, boundaries, sweeps).
- [x] `Borrower` class, JSON loader, error handling, 120 synthetic borrowers (`app/generate_data.py`).
- [x] User wrote the negative-debt check (missed `self.` first time, fixed).
- [x] `review_flags`, `summarize` in `app/portfolio.py` (written by Claude at user's request, explained line by line).
- [ ] One short check question.

## Concepts learned (verified)
- Git vs. GitHub; staging area; secrets in `.env`; venv isolates packages, not Python versions.
- Functions, conditionals, loops, f-strings, `==` vs `=`, guarding against divide-by-zero.

## Concepts still to practise
- Undoing a committed secret: `git rm --cached` + `.gitignore` + rotate the key.
- Terminal navigation (`cd`, `ls`, knowing which folder you're in).

## Tests executed
Sprint 0: environment checks only.
Sprint 2: `python -m pytest -q` -> 490 passed -> now 625 passed with portfolio tests.

## Known issues
- Docker and PostgreSQL not installed (not needed until Sprint 4).
- No GitHub remote yet (project is local only).

## Next steps
Sprint 2 (classes, exceptions, JSON, Pytest).
