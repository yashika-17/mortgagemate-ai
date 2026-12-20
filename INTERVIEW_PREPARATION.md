# Interview Preparation

Model answers are added only after I have attempted each question myself.

## Sprint 0

### Fundamentals
1. What is the difference between Git and GitHub?
2. What does the staging area (`git add`) do, and why does it exist?
3. What problem does a Python virtual environment solve?
4. What is an environment variable, and why are API keys stored in one?
5. What does `.gitignore` do? Does it remove a file that is already committed?

### About this project
1. Why is `.env` ignored but `.env.example` committed?
2. Why does each sprint get its own branch?
3. Why does the plan keep LLMs away from final lending decisions?
4. Which parts of MortgageMate are deterministic, and which are probabilistic?
5. Why are dependencies pinned and added only when needed?

### Practical
1. Write the commands to create a venv, activate it and install `requirements.txt`.
2. You committed a file with an API key by mistake. List the steps to fix it.
3. Show how to see what changed since your last commit.

### Scenarios
1. A teammate says "it works on my machine" but fails on yours. Where do you look first?
2. `pip install` put a package in the wrong Python. How do you diagnose it?
3. You need to try a risky change without breaking working code. What do you do in Git?

### Architecture / trade-offs
1. `venv` + `requirements.txt` vs. `uv`/Poetry: when would you switch?
2. One repository for backend and frontend (monorepo) vs. two repos?

## Sprint 7 (RAG)
1. What problem does RAG solve that a better prompt does not?
2. Why combine keyword and vector search? What did our measurements say, and what would you do about it?
3. Why are the evaluation questions split into a dev and a test half?
4. How does the system avoid quoting an outdated policy?
5. Which wrong answers can the citation checks catch, and which can they not?
6. Why is there no vector database here? At what point would you add one?

## Sprint 8 (workflow agent)
1. Is this an "agent" or a workflow? Who decides the next step, and why did we choose that?
2. Why is human approval stored in our database instead of a paused graph?
3. How do we stop two reviewers from approving and rejecting the same draft at the same moment?
4. How does the design keep a high debt ratio out of the borrower's message?
5. All 20 messages passed the automatic checks, but two kinds of mistakes were found by reading. What does that teach you?

## My answers

### Sprint 0 Fundamentals (attempted 2026-12-15, reviewed)

| # | My answer (summary) | Review |
|---|---------------------|--------|
| 1 | Git stores the project's commits locally; GitHub keeps a copy online as a backup. | ✅ Correct. Add: GitHub is also where teams collaborate (pull requests, code review, CI). Git works fine without it; GitLab/Bitbucket are alternatives. |
| 2 | I may make 10 changes but only want 5 of them in a commit. | ✅ Correct. Wording: staging picks *changes* for the next commit (not commits). |
| 3 | Each project gets its own packages, so two projects needing different versions of a package don't break each other. | 🟡 Mostly right. A venv does **not** manage Python versions: it uses whatever Python created it. Different Python versions need the `py` launcher, pyenv or uv. |
| 4 | Keys cost money; bots scan GitHub and misuse leaked keys. | ✅ Right. Add: Git history keeps a key even after you delete the file, so a leaked key must be **revoked/rotated**. Also, `.env` lets the same code use different settings per machine. |
| 5 | After adding it to `.gitignore`, Git stops tracking it. | ❌ Wrong. `.gitignore` only affects **untracked** files. A committed file stays tracked until `git rm --cached <file>`, and old versions remain in history. (Verified with a live demo.) |

## How I explain the project (draft, grows each sprint)
> "MortgageMate AI is a learning project simulating mortgage document operations.
> So far I've set up the repository, environment and architecture..."
