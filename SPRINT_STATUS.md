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

### Sprint 6: LLM engineering, structured extraction (closed 2026-12-20)
- `app/llm.py`: the only file that talks to the Claude API (structured outputs, low effort, refusal and cut-off checks, server-side fallback); every failure becomes one `LlmError`. Off unless credentials are configured.
- `app/field_extraction.py`: the LLM returns value + confidence + a quote per field; Python then checks SHAPE, TYPE, GROUNDING (the quote must be in the document and the value in the quote), CONFIDENCE and cross-field SANITY (net <= gross, balances add up, dates in order, ID not expired). A failed check removes the value and adds a plain-words review reason. The model never decides anything.
- Safety: document text is delimited and labelled untrusted data (and cannot close the tag early); we never ask for SSNs, account or ID numbers; upload never calls the model (extraction is an explicit, paid action).
- Stored per document (Alembic migration 0003); `POST .../documents/{id}/extract`, `GET .../fields`; failed or flagged extractions show up in `/review`.
- `app/eval_extraction.py`: grades a real model against an answer key and counts "trusted wrong" values separately from flagged mistakes.
- Verified: 1,308 tests pass locally (about 120 new, every guard also checked by deliberately breaking it); migration up/down/check; a real server with no credentials (503) and with a fake LLM, across a restart.
- **NOT verified: a call to the real model.** No Anthropic credentials exist on this machine, so every test uses a fake LLM. The request shape is checked against the installed SDK, not against the live API.

### Sprint 6.5: robustness to real-world documents (done, 2026-12-20)
- Redaction (`app/redaction.py`) before any LLM call; LLM now OFF unless `MORTGAGEMATE_LLM=on`; last-line guard in `app/llm.py`; request preview endpoint; `docs/LLM_DATA_HANDLING.md`.
- Picture quality checks (`app/image_quality.py`), cleaning (`app/image_cleaning.py`), reader with orientation search and a required second reading that must agree (`app/page_reader.py`); completeness and split-amount checks (`app/documents.py`); mislabelled-file sniffing and a decompression-bomb guard.
- Every document: `OK` / `NEEDS_REVIEW` / `UNREADABLE` plus plain reasons and stored measurements (migration 0004: `readability`, `quality`).
- `app/degrade.py` (10 damages x 3 levels, turned pages, broken files; fixed seed), `app/eval_pipeline.py` (report command), saved report `docs/EVALUATION_REPORT_SYNTHETIC.md`: 99 documents, **0 confident-but-wrong**, all 20 mild and all 12 turned pages correct. Two other random seeds also gave 0 wrong with unchanged thresholds.
- `data/real/` (git-ignored, tested with `git check-ignore`) and `DELETE /borrowers/{id}/documents/{doc_id}`.
- Found and fixed along the way: a contrast step that greyed out sparse pages; an OCR slip that read "$3,310.00" as "3.31" at 94% confidence (caught by the two-reading rule); a quadratic redaction pattern.
- Three existing test expectations were deliberately changed: a blank page now gets the specific reason "the page looks blank" and UNREADABLE; each page is read twice (so the page-limit test counts two reads per page); the clean ID card's low average confidence no longer trips the review line (threshold 80 -> 70, and OCR confidence is now weighted by word length).
- Known limitations are listed in the README. Not verified: any real photograph, and the real Claude model.

### Sprint 7: RAG, policy questions with checked citations (done, 2026-12-20)
- Retrieval: policies are split at their numbered headings; BM25 keyword search and local LSA embeddings are merged by rank. Superseded policies never enter the index.
- Answers: each statement needs a section id we supplied, a word-for-word quote, and no number missing from the quote; otherwise it is removed. Model off or failing: the person still gets the sections.
- Off-topic questions and requests for a lending decision never reach the model. Questions are redacted first.
- A test keeps the policy numbers (43% DTI, 10% income difference, 5 MB, the four documents) equal to the code.
- Measured on 28 held-out answerable questions: right section first 75%, in the first three 89%; 24 of 28 accepted; 7 of 8 unanswerable ones declined. **Hybrid did not beat keyword search alone** (both 75% / 89%).
- Second AI provider: `GroqLlm` in `app/llm.py` (strict JSON schema, waits when rate-limited, never falls back to another company). AI settings are read from `.env`.
- **First real-model run** (`openai/gpt-oss-120b` on Groq, synthetic data): extraction 22/22 fields correct, 0 trusted wrong; policy exam 23/28 right section cited, 8/8 unanswerable declined, no citation had to be removed. Four of the five misses were turned away by our own "not found" limit before the model was asked.
- Seen in a real answer: a harmless but unsupported addition ("such as a marriage certificate") beside a genuine quote. The checks cannot catch that.
- Not verified: the Claude provider against the live API (no Claude API key).

### Sprint 8: workflow agent with human approval (done, 2026-12-20)
- LangGraph workflow: read new documents -> find gaps -> look up policy -> write message -> check -> (one retry, then our fixed wording) -> save draft. The path and all checks are Python; the AI only reads fields and chooses words.
- A person approves (optionally edited), or rejects with a reason. A draft is decided once, also when ten people click at the same moment. A draft is refused if the file changed since it was written. A new run replaces the old pending draft.
- The AI never receives the borrower's name, income or staff notes. LangSmith tracing is forced off.
- Real model (`openai/gpt-oss-120b` on Groq, made-up borrowers): first round 20 of 20 messages passed the checks, but reading them found two real problems (an internal limit revealed, a deadline changed). Both fixed. One new check was then too strict and forced our fixed wording in 6 of 20; after correcting it, the 10 income cases were run again: 9 passed first time, 1 on the second try. The full set of 20 was not repeated after that last fix.
- Live check with a database: upload, run, server restart, approve (200), approve again (409).
- Not done on purpose: sending (Sprint 9), logins for reviewers (Sprint 10).

### Sprint 9: integrations and automation (done, 2026-12-20)
- Approved messages go to an OUTBOX (one row per draft, enforced by a database UNIQUE rule) and a worker sends them: temporary failures retry after 1, 2, 4 ... minutes (max 5 tries), permanent ones become `failed`, a program that died mid-send leaves an `uncertain` item that is never retried automatically.
- `app/mailer.py` writes `.eml` files into a git-ignored test inbox by default; an SMTP sender exists for a test server. Mail goes only to an allow-list of reserved test domains, checked when queuing AND again at the moment of sending, together with the "no promises" wording check.
- Reminders (`POST /reminders/run`): a new draft for a borrower written to 3+ days ago who still has gaps (max 3 messages in total, none while a person already has a draft open, none after a rejection). A person approves each one.
- Signed webhook (`POST /webhooks/documents`): HMAC-SHA256 over timestamp + body, 5-minute freshness, event ids remembered in the database (a repeat is acknowledged, not handled), a failed event can be retried by the sender.
- Borrowers got an optional validated e-mail (header-injection safe); the AI is never given it. Migration 0006.
- Verified: every new guard was broken on purpose and a test failed (allow-list at send time, approved-only queuing, the database "still queued" check on claiming, stuck-item detection, signature check, event de-duplication). A live run on a real server with SQLite: wrong-secret webhook refused, signed webhook drafts, approve once (second click 409), background worker wrote ONE e-mail, a restart and repeated webhook produced no second e-mail.
- Not verified: a real mail provider or real SMTP server (a fake SMTP class is used); PostgreSQL locally (CI only); reminders are not on a timer (call the endpoint from any scheduler).

### Sprint 10: staff logins and a dashboard-ready API (done, 2026-12-20)
- Real staff accounts (reviewer / admin), hashed passwords, revocable sessions, lockout after repeated wrong passwords; every endpoint needs a login except health, login and the signed webhook (a test walks all routes). Approvals now record who really approved.
- Dashboard numbers, borrower search, a login-protected file viewer, security headers, access log, CORS for the dev front end.
- Verified: every new guard broken on purpose (no login check, admin check, typed-name override, lockout, inactive account, password change) and a test failed each time; live run on a real server with a real cookie (refused, wrong password, login, dashboard, logout, refused again).
- Not done: login rate limit per IP (only per account); no password reset by e-mail (an admin can create a new account); Docker not installed locally.

### Sprint 11: the React dashboard (done, 2026-12-20)
- Login, dashboard, borrowers (search, filters, add), borrower file (upload by drag-and-drop, preview, Read with AI, draft a message), message review with a confirmation naming the address, sent messages with retry, policy Q&A, team and settings. Served by the same server.
- Verified: type-checked build, 19 front-end tests, and every main page driven in a real browser against a real server with a real login (check file, approve, send, outbox, policy, team). CI builds and tests the front end on every push.
- Not done: Docker, a screen reader pass, a phone-sized layout review, end-to-end browser tests in CI.

### Sprint 12a: self sign-up and data separation (done, 2026-12-21)
- Sign-up page (name, e-mail, password) that logs the person straight in; always a "member" role, never a chosen role. Each borrower file has an owner; a member sees only their own files, drafts, outbox and counts, and a file they may not see answers 404 like a missing one. A member's approved message is a preview and is never e-mailed (also when the worker re-queues it after a crash). Server-made ids, 25 files per member, 20 sign-ups per hour, admin can promote.
- Verified: 7 new safety rules each broken on purpose and a test failed each time; migration 0008 up/down/up; live run on a real server (22 checks, including a restart); sign-up and a member's dashboard seen in a real browser.
- Not done: e-mail verification (so members cannot send real mail), password reset by e-mail, per-IP sign-up limit (the limit is global), Sign in with Google.

### Sprint 12b: deployment packaging (done, 2026-12-21)
- `Dockerfile` (stage 1 builds the React site, stage 2 is the Python server with the OCR program, a non-root user, a health check, migrations on start), `.dockerignore` (no secrets, no real data), `render.yaml` (Render blueprint; secrets asked for in the dashboard), `docs/DEPLOYMENT.md` (step by step: Neon database + Render app).
- Hosted database addresses (`postgres://`) are understood; the first admin is created from settings, once, and never resets a password.
- Verified: new tests (21); the same start-up steps run locally (migrate, start with the proxy flags, site served, 401 without login, admin from settings logs in, a stranger signs up and sees nothing); CI now builds the real image and runs the same checks inside the container.
- Not verified here: Docker itself (not installed on this computer; CI is the check) and the live hosting (needs your Render and Neon accounts).

## Current sprint
**Sprint 12c: Sign in with Google** (not started; needs a Google OAuth client ID and the live web address)

### To do
- [ ] Open comprehension questions (Sprint 3: why check a file's real bytes; Sprint 4: why a database `UNIQUE` rule instead of checking in Python first; Sprint 5: why store a mismatched document and flag it instead of rejecting the upload; Sprint 6: why does Python re-check a value the LLM already returned in a schema-valid answer).
- [ ] Comprehension question (Sprint 7): the model's quote is real and from the right section. Why do we still compare the numbers?
- [ ] Comprehension question (Sprint 8): why is the AI not told the borrower's name, when the message clearly needs it?
- [ ] Comprehension question (Sprint 9): the program dies right after the mail server said "ok" but before we wrote "sent". Why do we NOT simply retry that message?
- [x] Run `app.eval_extraction` and `app.eval_policy --ask-model` with a real model (done with Groq, see Sprint 7).

## Concepts learned (verified)
- Git vs. GitHub; staging area; secrets in `.env`; venv isolates packages, not Python versions.
- Functions, conditionals, loops, f-strings, `==` vs `=`, guarding against divide-by-zero.

## Concepts still to practise
- Undoing a committed secret: `git rm --cached` + `.gitignore` + rotate the key.
- Terminal navigation (`cd`, `ls`, knowing which folder you're in).

## Tests executed
Sprint 9: 2,065 passed locally (146 new; PostgreSQL and the real-model test skipped); live server run with restart checked separately (docs/live_check_sprint9.py).
Sprint 0: environment checks only.
Sprint 3: 838 passed; real server checked with curl.
Sprint 8: 1,919 passed locally (92 new; PostgreSQL and the real-model test skipped); real Groq model and a live server with a restart checked separately.
Sprint 7: 1,827 passed locally (231 new; PostgreSQL and the real-model test skipped); real Groq model checked separately, including on a live server.
Sprint 6.5: 1,596 passed locally (real Tesseract; PostgreSQL and the real-model test skipped).
Sprint 6: 1,308 passed locally (fake LLM only; no real-model call).
Sprint 5: 1,185 passed locally incl. real OCR (data/samples).
Sprint 4: 1,124 passed locally; start/stop/restart persistence checked on a real server; PostgreSQL run in CI.

## Known issues
- The Claude provider is untested against the live API (no key); Groq is the tested provider.
- Docker and PostgreSQL are not installed locally; PostgreSQL is exercised in GitHub Actions only. Install Docker later for local PostgreSQL.
- Repository is public on GitHub: yashika-17/mortgagemate-ai.

## Next steps
Sprint 12c: Sign in with Google (needs a Google OAuth client ID and the live web address), final polish.
