# Sprint Status

## Completed sprints

### Sprint 0: environment, Git, Python setup and architecture (closed 2026-12-15)
- Python 3.12.10, Git repo at `C:\Users\Lenovo\Projects\mortgagemate-ai`, `.venv`, `.env` (ignored).
- `.gitignore`, `.env.example`, `requirements.txt`, 7 documentation files.
- Check questions: 5 fundamentals + 2 follow-ups answered, reviewed in INTERVIEW_PREPARATION.md.
  - Follow-up A (leaked key): ✅ revoke/rotate the key. Missed: also `git rm --cached .env`
    and add it to `.gitignore`.
  - Follow-up B (venv for Python 3.9): ✅ a venv can't change the Python version.

## Current sprint
**Sprint 1: Python fundamentals** (branch `sprint-1/python-fundamentals`)

Goal: learn variables, types, lists, dicts, loops, conditionals, functions and
f-strings by writing the project's first deterministic business rules.

### Done
- (in progress)

### To do
- [ ] Exercise: implement `is_income_consistent` in `app/rules.py`.
- [ ] One short check question.

## Concepts learned (verified)
- Git vs. GitHub; staging area; secrets in `.env`; venv isolates packages, not Python versions.

## Concepts still to practise
- Undoing a committed secret: `git rm --cached` + `.gitignore` + rotate the key.
- Terminal navigation (`cd`, `ls`, knowing which folder you're in).

## Tests executed
Sprint 0: environment checks only (`python --version`, `sys.prefix`, `git status --ignored`).

## Known issues
- Docker and PostgreSQL not installed (not needed until Sprint 4).
- No GitHub remote yet (project is local only).

## Next steps
Finish the Sprint 1 exercise → Sprint 2 (classes, exceptions, JSON, first Pytest tests).
