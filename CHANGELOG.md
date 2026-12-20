# Changelog

Format: newest first. One entry per meaningful change.

## Sprint 12b: deployment
### Added
- `Dockerfile`, `.dockerignore`, `render.yaml`, `docs/DEPLOYMENT.md`; CI job `docker` builds the image, starts it, and checks health, the site, login refusal, the admin from settings, and sign-up.
- `MORTGAGEMATE_ADMIN_EMAIL` / `_PASSWORD` / `_NAME`: the first administrator, made on start (once). `MORTGAGEMATE_SIGNUP=off` closes sign-up. `postgres://` addresses are accepted. `tests/test_deploy.py`.

## Sprint 12a: self sign-up and data separation
### Added
- `POST /auth/signup` (public): creates a "member" and logs them in. New role `member`; `STAFF_ROLES = reviewer, admin`.
- `borrowers.owner_id` (migration 0008). Members see only their own files, drafts, outbox and dashboard numbers; everything else is a 404. Server-made ids for members, limit of 25 files, 20 sign-ups per hour. `PATCH /users/{id}` can change a role (an admin cannot demote themselves).
- Outbox status `preview`: a member's approved message is stored and shown, never e-mailed. Members cannot start the sender, run reminders or see the mail account.
- Front end: sign-up page, member-aware dashboard, "Message previews", role picker on the Team page. Tests: `tests/test_signup.py` (40), `frontend/src/login.test.tsx`, `docs/live_check_sprint12.py`.
### Changed
- `PATCH /users/{id}`: `active` is now optional and `role` is accepted.

## Sprint 11: React dashboard
### Added
- `frontend/` (React, TypeScript, Vite): login, dashboard, borrowers, borrower file with document upload and preview, message review and approval, sent messages and retry, policy Q&A, team and settings. Hand-written design system, no outside fonts or scripts. 19 tests (`npm test`). CI job `frontend` runs `npm ci`, tests and build.
### Changed
- `.gitignore`: `frontend/node_modules/`, `frontend/dist/`.

## Sprint 10: staff logins and an API ready for a dashboard
### Added
- `app/auth.py`: scrypt-hashed passwords, random session tokens stored only as hashes, 8-hour sessions, lock for 15 minutes after 5 wrong passwords, same error for every kind of wrong login, roles `reviewer` / `admin`. `python -m app.create_user` makes the first admin (password typed at a hidden prompt).
- Logins are ON by default for the server (`MORTGAGEMATE_AUTH=off` only for local experiments). Every endpoint except `/health`, `/auth/login` and the signed webhook needs the cookie; a test walks every route to prove it. Approvals record the LOGGED-IN name, not a typed one.
- Endpoints: `POST /auth/login`, `/auth/logout`, `/auth/password`, `GET /auth/me`, `GET/POST/PATCH /users` (admin), `GET /dashboard`, `GET /borrowers?q=`, `GET .../documents/{id}/file`.
- Security headers, `Cache-Control: no-store`, one access-log line per request (no bodies, no cookies), CORS for the dev front end only.
- Migration 0007: `users`, `sessions`. Tests: `tests/test_auth.py`. `docs/live_check_sprint10.py`.

## Sprint 9b: real e-mail
### Changed
- `MORTGAGEMATE_MAIL=smtp` now sends REAL mail to the borrower's address (any valid address unless `MORTGAGEMATE_ALLOWED_DOMAINS` narrows it). File mode stays the default and still only allows test domains. Mail settings are read from `.env`. Encrypted connection (STARTTLS or SSL) before the password; `From` defaults to the login account; Message-ID on the sender's domain.
### Added
- `python -m app.send_test you@address.com` (one real test message), `GET /mail/status`.

## Sprint 9
### Added
- `app/mailer.py` (the only file that sends e-mail: `FileMailer` test inbox, `SmtpMailer`, allow-list of safe domains, header-injection guard), `app/outbox.py` (queue, retries with growing pauses, never twice, "uncertain" instead of a blind retry), `app/reminders.py`, `app/webhooks.py` (HMAC signature, 5-minute freshness), `app/worker.py` (background sender).
- Borrowers have an optional, validated `email`. Migration 0006: `borrowers.email`, `outbox` (UNIQUE `draft_id`), `webhook_events` (UNIQUE `event_id`).
- Endpoints: `GET /outbox`, `GET /outbox/{id}`, `POST /outbox/process`, `POST /outbox/{id}/retry`, `POST /reminders/run`, `POST /webhooks/documents`.
- `docs/live_check_sprint9.py` (real server: webhook, approval, background send, restart). Tests: `tests/test_sending.py`.
### Changed
- Approving a draft now queues it for sending (the approve response and the draft note say so).

## Sprint 8
### Added
- `app/gaps.py` (what to ask the borrower, what only staff should see), `app/borrower_message.py` (writing and checking the message), `app/agent.py` (the LangGraph workflow), `app/eval_agent.py`.
- Message drafts in both stores and migration 0005 (`message_drafts`): pending, approved, rejected, superseded.
- Endpoints: `POST /borrowers/{id}/agent/run`, `GET /drafts`, `GET /drafts/{id}`, `POST /drafts/{id}/approve`, `POST /drafts/{id}/reject`.
- `langgraph` pinned. Tests: `tests/test_agent.py`.
### Fixed during the sprint (found by reading real AI messages)
- The AI told borrowers our internal 10% income limit; internal rules are no longer shown to it.
- "Within the last 30 days" replaced the policy's "before your application date"; the request must now name the application date.

## Sprint 7
### Added
- `data/policies/`: 9 fictional policies (53 searchable sections) plus one superseded version; `data/policy_questions.json`: 68 questions with an answer key, split into dev and test halves.
- `app/policy_index.py` (splitting, BM25, local LSA embeddings, rank merging, "not found" limit), `app/policy_qa.py` (cited answers and the citation checks), `app/eval_policy.py` (report: `docs/EVALUATION_REPORT_POLICY.md`).
- Endpoints: `POST /policy/ask`, `POST /policy/search`, `GET /policy/documents`.
- Groq as a second AI provider (`MORTGAGEMATE_PROVIDER=groq`), AI settings read from `.env`, `--ask-model` evaluation; first run with a real model.
- Tests: `tests/test_policy.py`, `tests/test_groq.py`.
### Fixed during the sprint
- Redaction labels inside a question counted as unknown words and could turn a good question away.

## Sprint 6.5
### Added
- `app/redaction.py`; the model only sees redacted text; `GET .../extract/preview`; `docs/LLM_DATA_HANDLING.md`.
- `app/image_quality.py`, `app/image_cleaning.py`, `app/page_reader.py`: measure, clean, read twice, keep the best, discard garbage.
- Readability verdict `OK` / `NEEDS_REVIEW` / `UNREADABLE` on every document (migration 0004: `readability`, `quality`); completeness and split-amount checks for scans; file type taken from the bytes.
- `app/degrade.py` (damage generator, broken files), `app/eval_pipeline.py` (report command), `docs/EVALUATION_REPORT_SYNTHETIC.md/.json`.
- `data/real/` (git-ignored) and `DELETE /borrowers/{id}/documents/{doc_id}`.
- `numpy` pinned. Tests: `test_redaction.py`, `test_image_quality.py`, `test_page_reader.py`, `test_robustness.py`, `test_real_data_and_delete.py`.
### Changed
- **The LLM is now off unless `MORTGAGEMATE_LLM=on`** (the old `MORTGAGEMATE_USE_LLM` is gone) and credentials exist.
- A blank page is reported as blank (UNREADABLE). Each scanned page is read twice. Low-confidence review line 80 -> 70; OCR confidence is weighted by word length.
### Fixed
- Contrast stretch turned sparse pages grey; two quadratic regular expressions in redaction (20 s on 60,000 hostile characters, now 0.05 s on 100,000).

## Sprint 6
### Added
- `app/llm.py` (the only Claude API caller), `app/field_extraction.py` (schema, prompt, and the five checks: shape, type, grounding, confidence, sanity), `app/eval_extraction.py` (answer-key grader).
- Migration 0003 and both stores: `fields_status`, `fields`, `fields_reasons`, `fields_model` per document; `save_extraction`.
- Endpoints: `POST /borrowers/{id}/documents/{doc_id}/extract`, `GET .../fields`; `/review` lists documents whose extraction needs review or failed.
- `anthropic` added to requirements. Tests: `tests/test_field_extraction.py` (fake LLM; about 120 tests).
### Notes
- Uploads never call the model; extraction is an explicit action and is off (503) without credentials.
- The real-model path has not been exercised yet (no credentials on the development machine).

## Sprint 5
### Added
- Document pipeline: `app/extraction.py` (PDF text layer, OCR fallback per page, limits on pages/size/time),
  `app/classifier.py` (rule-based type guess with a confidence score), `app/documents.py` (review reasons).
- Uploads are analysed and the result stored (migration 0002, `DocumentRow` and both stores).
  Mismatched, unreadable, encrypted, blank or un-OCR-able files are stored but flagged `needs_review`.
- `GET /borrowers/{id}/documents/{doc_id}/text`; `/review` lists `documents_needing_review`.
- Synthetic sample documents (`app/sample_documents.py`, `data/samples/`).
- Tesseract installed in CI; `pymupdf`, `pillow`, `pytesseract` added to requirements.
- Tests: `tests/test_documents.py` (classifier, both extraction paths, hostile files, API, real OCR).

## Sprint 4
### Added
- SQLAlchemy ORM (`app/orm.py`), database connection (`app/db.py`), `SqlBorrowerStore` (`app/sql_store.py`).
- Alembic migrations (`alembic/`, revision 0001). `DATABASE_URL` selects the database; unset = in memory.
- `add_many` (all-or-nothing batch). Seeding only happens when the store is empty.
- CI now starts a real PostgreSQL server, runs the migrations (upgrade, check, downgrade) and all tests against it.
- Tests: store contract on every backend, restart persistence, migrations, constraints, concurrency (about 290 new).
### Fixed
- In-memory store: duplicate-id race (added a lock) and shared-object aliasing (now stores/returns copies).
- SQLite lost-update race when documents were uploaded at the same moment (found by a concurrency test).

## Sprint 3
### Added
- FastAPI app (`app/main.py`), Pydantic schemas, in-memory store, document upload with type/size/signature checks.
- `tests/test_api.py`: 198 tests.
### Fixed (Sprint 2 review)
- `Borrower` now rejects wrong types, NaN/infinity, bool-as-number; loader rejects duplicate ids.

## Sprint 2
### Added
- `app/models.py` (Borrower), `app/loader.py`, `app/generate_data.py` (120 fake borrowers), `CODE_WALKTHROUGH.md`.
- `tests/test_rules.py`: 462 parametrized Pytest cases; `pytest.ini`; pytest 9.2.0.

## Sprint 1
### Added
- Business rules (DTI, missing documents, income consistency), synthetic data, report, assert checks.

## Sprint 0
### Added
- Python 3.12 virtual environment (`.venv`, not committed).
- Repository, `.gitignore`, `.env.example`, `requirements.txt`.
- Documentation: README, PROJECT_PLAN, ARCHITECTURE, SPRINT_STATUS,
  LEARNING_NOTES, INTERVIEW_PREPARATION, CHANGELOG.
