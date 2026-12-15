# Sprint Status

## Completed sprints
None yet.

## Current sprint
**Sprint 0: environment, Git, Python setup and architecture**

### Done
- Inspected the machine: Git 2.46, Node 26, VS Code, winget present.
- Installed Python 3.12.10 (via winget).
- Project lives at `C:\Users\Lenovo\Projects\mortgagemate-ai`, branch `sprint-0/setup`.
- Added `.gitignore`, `.env.example`, `requirements.txt` and the documentation files.
- Created `.venv`; verified `sys.prefix` points inside `.venv` after activation.
- Created local `.env` from `.env.example`; verified Git ignores `.env` and `.venv/`.
- First commit.

- Answered the 5 Fundamentals questions (2026-12-15): 3 correct, 1 partial, 1 wrong.
  Reviewed in INTERVIEW_PREPARATION.md.

### To do before closing Sprint 0
- [ ] Answer the 2 follow-up check questions (`.gitignore` on tracked files, venv vs. Python version).
- [ ] Fill in the Sprint 0 section of LEARNING_NOTES.md.

## Files created or modified
`.gitignore`, `.env.example`, `requirements.txt`, `README.md`, `PROJECT_PLAN.md`,
`ARCHITECTURE.md`, `SPRINT_STATUS.md`, `LEARNING_NOTES.md`,
`INTERVIEW_PREPARATION.md`, `CHANGELOG.md`

## Concepts learned (verified by questions)
- Git vs. GitHub.
- Staging area (`git add`).
- Why secrets live in `.env` and not in code.

## Concepts still to practise
- `.gitignore` does not untrack an already-committed file (`git rm --cached`).
- A venv isolates packages, not Python versions.
- Terminal navigation (`cd`, `ls`, knowing which folder you're in).

## Tests executed
No code yet. Environment checks run: `python --version` (3.12.10),
`sys.prefix` inside `.venv`, `git status --ignored` shows `.env` and `.venv/` ignored.

## Known issues
- Docker and PostgreSQL not installed (not needed until Sprint 4).
- The `main` branch has no commits yet; it is created when Sprint 0 is merged.

## Next steps
Answer the Sprint 0 questions → review → merge into `main` → Sprint 1.
