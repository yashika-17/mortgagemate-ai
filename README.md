# MortgageMate AI

[![tests](https://github.com/yashika-17/mortgagemate-ai/actions/workflows/tests.yml/badge.svg)](https://github.com/yashika-17/mortgagemate-ai/actions/workflows/tests.yml)

An educational, learn-by-building simulation of an AI-assisted mortgage operations
platform: document intake, extraction, validation, policy Q&A (RAG) and a
human-in-the-loop workflow agent.

> **Scope and safety**
> - Synthetic data only. No real borrower identities or financial documents.
> - The system **assists** human reviewers. It never approves, denies or
>   prices a loan. Consequential decisions stay with an authorized human.
> - LLM output is always validated before anything downstream uses it.

## Status

Built in 12 sprints. Sprints 0-10 and the React dashboard (11) are done; see [SPRINT_STATUS.md](SPRINT_STATUS.md) and [PROJECT_PLAN.md](PROJECT_PLAN.md).

| Sprint | What it added | State |
|--------|---------------|-------|
| 0 | Repo, environment, architecture docs | done |
| 1 | Deterministic business rules: DTI, missing documents, income consistency | done |
| 2 | `Borrower` model with validation, JSON loader, 120 synthetic borrowers, 640 tests | done |
| 3 | FastAPI: borrower and document-upload API, paging, rule-based review, 198 API tests | done |
| 4 | SQLAlchemy + Alembic migrations; the same API now runs on a real database (SQLite locally, PostgreSQL in CI); concurrency tests | done |
| 5 | Document pipeline: read PDFs (text layer, then OCR for scans), rule-based classifier, mismatch and unreadable files flagged for a human | done |
| 6 | LLM structured extraction: the model returns fields with confidence and quotes, and Python checks every value (grounding, types, cross-field sanity) before trusting it; answer-key evaluation | done |
| 6.5 | Real-world robustness: redaction before any LLM call (LLM off by default), picture quality checks and cleaning, two-reading agreement, OK / NEEDS_REVIEW / UNREADABLE for every document, a damage generator, an evaluation report counting "confident but wrong" (zero), a git-ignored `data/real/` folder, document deletion | done |
| 7 | Policy Q&A (RAG): 9 fictional policies, hybrid search (BM25 + small local embeddings), answers whose every citation is checked by Python, "not found" instead of guessing, held-out retrieval evaluation | done |
| 8 | Workflow agent (LangGraph): reads new documents, finds gaps, looks up the policy, drafts ONE message to the borrower, checks it, and waits for a person to approve, edit or reject | done |
| 9 | Integrations and automation: approved messages go through an outbox (retries, never twice) to a safe test inbox; reminders as new drafts; a signed, replay-proof webhook; a background worker | done |
| 10 | Staff logins (hashed passwords, revocable sessions, lockout, roles), dashboard numbers, search, security headers, access log; approvals record who really approved | done |
| 11 | React dashboard: login, overview, borrowers, document upload and preview, message review and approval, sent messages, policy Q&A, team | done |
| 12a | Self sign-up and data separation: anyone can create an account; a self-signed-up member sees only their own files, and their approved messages are previews that are never e-mailed | done |
| 12b | Deployment: Dockerfile (builds the site and the server into one image), Render + Neon setup on free plans, first admin from settings, CI builds and starts the image | done (the live site is up only once you follow docs/DEPLOYMENT.md) |
| 12c | Sign in with Google, final polish | planned |

## What works today

- Rules in plain Python (`app/rules.py`) that flag a loan file for human review. They never decide anything.
- A web API (`app/main.py`) to create borrowers, upload PDF/PNG/JPEG documents (type, size and file-signature checks), and get a review of each file.
- Uploaded documents are read (PDF text, or OCR for scans and photos), classified as pay stub / bank statement / W-2 / photo ID with plain rules, and flagged for a human when the type does not match, the text is unreadable, or OCR is missing.
- An LLM can read a stored document into fields (`POST /borrowers/{id}/documents/{doc_id}/extract`). Every value must be backed by a quote that really appears in the document, or it is withheld and the file is flagged. Off unless model credentials are set.
- Every document ends as OK, NEEDS_REVIEW or UNREADABLE with a plain reason ("image too blurry, please re-photograph in good light"). Photos are measured, cleaned and read twice; the two readings must agree. Sensitive numbers are redacted before any text could go to a model.
- Staff can ask policy questions (`POST /policy/ask`). The right policy sections are found locally; if the AI model is on, it writes an answer where every sentence needs a real quote from a real section, or it is removed. Requests to approve or deny a loan are refused in code. Outdated policies are never searched.
- One call checks a whole loan file (`POST /borrowers/{id}/agent/run`) and leaves a draft message in a to-do list (`GET /drafts?status=pending`). A person approves (with or without edits) or rejects it. The AI never sees the borrower's name, income or e-mail address, and findings such as a high debt ratio go to staff only.
- An approved message is queued in an outbox (`GET /outbox`) and sent by a worker: temporary problems are retried with growing pauses, permanent ones are shown to staff, and a message is never sent twice, not even after a crash (a message that may or may not have left is marked `uncertain` for a person to check). Mail goes ONLY to an allow-list of safe test domains (`example.com`, `example.test`, ...) and by default is written as `.eml` files into `data/test_inbox/`, not sent anywhere. See "Sending (Sprint 9)" below.
- `POST /reminders/run` drafts a follow-up for borrowers who were written to 3+ days ago and still have gaps (at most two reminders). A reminder is a draft: a person approves it like any other message.
- `POST /webhooks/documents` lets another system say "documents arrived". The call must be signed (HMAC-SHA256) and fresh (5 minutes), and a repeated event id is acknowledged but not handled twice.
- Data can be stored in a database (SQLite or PostgreSQL) with versioned migrations, so it survives restarts.
- Over 1,100 automated tests, run on every push by GitHub Actions, including against a real PostgreSQL server.

Run the API with the 120 fake borrowers loaded, then open <http://127.0.0.1:8000/docs>:

```powershell
python -m uvicorn app.main:app --reload
```

Keep the data in a database instead of memory:

```powershell
$env:DATABASE_URL = "sqlite:///mortgagemate.db"
alembic upgrade head
python -m uvicorn app.main:app --reload
```

Turn on the AI model (optional) for reading fields and writing policy answers. It is OFF by default, and works with Claude or with Groq (open models, has a free plan). Read [docs/LLM_DATA_HANDLING.md](docs/LLM_DATA_HANDLING.md) (exactly what is sent, what is removed first), then put your settings in the git-ignored `.env` file (template: `.env.example`; for Claude use `anthropic` and `ANTHROPIC_API_KEY`):

```
MORTGAGEMATE_LLM=on
MORTGAGEMATE_PROVIDER=groq
GROQ_API_KEY=...
```

```powershell
python -m app.eval_extraction          # grades field reading against the answer key
python -m app.eval_policy --ask-model  # grades cited policy answers
python -m app.eval_agent               # how often the AI's message passes our checks
```

Measured once with a real model (`openai/gpt-oss-120b` on Groq, 2026-12-20, synthetic data only): 22 of 22 fields correct on the
4 clean sample documents; on 36 held-out policy questions, the right section was cited for 23 of 28 answerable ones and all 8
unanswerable ones were declined.

Measure how the pipeline copes with damaged documents (writes `docs/EVALUATION_REPORT_SYNTHETIC.md`; needs Tesseract), or run it over your own files in the git-ignored `data/real/` folder:

```powershell
python -m app.eval_pipeline
python -m app.eval_pipeline --folder data/real
```

Measure the policy search (local and free; writes `docs/EVALUATION_REPORT_POLICY.md`):

```powershell
python -m app.eval_policy
```

Make the fake sample documents (PDF, scanned PDF, PNG; written to `data/samples/`):

```powershell
python -m app.sample_documents
```

Run the tests: `python -m pytest -q`

## Known limitations (what MortgageMate cannot read, honestly)

All robustness numbers come from **synthetic documents damaged by a program** (`docs/EVALUATION_REPORT_SYNTHETIC.md`).
No real photograph has been tested. Real phone photos will fail in ways the generator does not imagine.

- **Not proven on real documents.** "Zero confident-but-wrong" holds for 99 synthetic cases, and for two other random
  seeds with the settings unchanged. It is a strong sign, not a guarantee. Use `data/real/` and look at the OK results yourself.
- **Handwriting, stamps, signatures and coloured backgrounds** are not handled. Only printed text is expected.
- **Only English, one column of text, plain layouts.** Tables, multi-column pages and unusual statement designs may be
  mis-ordered; the completeness check knows only pay stubs, bank statements and W-2s.
- **Tilt beyond about 15 degrees**, strong perspective (a page photographed from the side), curved pages, folds, and
  fingers over the text are not corrected. Such pages should end as NEEDS_REVIEW or UNREADABLE, but this is measured only for
  the damage types in the generator.
- **Glare and omissions** are caught mainly by the completeness check and the two-reading agreement, not by a glare detector. A
  document type without a completeness rule (ID cards) could lose a line without anyone noticing.
- **Two readings can share the same mistake.** The agreement check stops errors that differ between readings, not errors both share.
- **OCR is Tesseract 5**, a good but not state-of-the-art engine; it is slower on large pages (a page can take several seconds, and a page that
  needs a second opinion is read twice).
- **Redaction is pattern-based.** A secret written in an unusual way (spelled out, split over lines) can slip through, and
  names, dates of birth and amounts are sent when the optional AI step is on. See `docs/LLM_DATA_HANDLING.md`.
- **Policy search is small and imperfect.** On 28 held-out questions the right section is in the first three for 89%, and 4 good
  questions were wrongly answered "not found" (the closest sections are still shown). Hybrid search did **not** beat keyword search alone
  on this small library. The embeddings are LSA, learned only from our own pages: they do not know that "Spanish" is a language.
- **A correct quote does not prove a correct sentence.** The checks catch invented sections, quotes and numbers, not a twisted meaning
  or a small addition. Seen with a real model: it wrote "such as a marriage certificate" next to a genuine quote that never says so.
- **The message checks are rules, not understanding.** They check numbers, required words and forbidden words. A message can pass and still
  read badly or bend a meaning, which is why a person must approve it. Reading 20 real messages by eye found two problems the checks had missed.
- **Logins have no per-IP limit and no e-mailed password reset** (an admin makes a new account instead).
- **One real model, one run, small clean samples.** Groq's gpt-oss-120b was tested; Claude is supported in code but has never been called
  (no Claude API key). Model answers on damaged or real documents have not been measured.
- The upload endpoint accepts only PDF, PNG or JPEG whose first bytes match their label (415 otherwise). The pipeline itself also copes with mislabelled files.

## Planned stack

Python, FastAPI, Pydantic, PostgreSQL, SQLAlchemy, Alembic, Anthropic and Groq APIs,
LangGraph, PyMuPDF, OCR (Tesseract),
React, Pytest, Docker. Each tool is added only in the sprint that needs it.

## Getting started (Windows / PowerShell)

Requires Python 3.12 and Git. Scanned documents also need the Tesseract OCR program
(without it everything still works; scans are just flagged for human review):
`winget install -e --id UB-Mannheim.TesseractOCR` on Windows, `sudo apt install tesseract-ocr` on Linux.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env   # then fill in values; .env is never committed
```

## The dashboard (Sprint 11)

A React + TypeScript site in `frontend/`. The server serves the built site, so there is one address to open.

```powershell
# one time: build the site (needs Node 20+)
cd frontend; npm install; npm run build; cd ..
# one time: make the first administrator (the password is typed at a hidden prompt)
python -m app.create_user you@example.com "Your Name" admin
# every time
uvicorn app.main:app --port 8000      # then open http://127.0.0.1:8000
```

Pages: Dashboard (what needs a person today), Message review (edit, approve or reject; approval names the address it goes to), Borrowers (search, filters, add), a borrower's file (documents with drag-and-drop upload and preview, "Read with AI", "Check file and draft a message"), Sent messages (retry failed ones), Ask the policies, Team and settings (admin: people, mail status, password).

For front-end work use `cd frontend; npm run dev` (hot reload on port 5173, talks to the server on 8000). `npm test` runs the front-end tests. The site uses no outside fonts, scripts or trackers.

### Accounts: who can do what

| | Member (signs up by themselves) | Reviewer | Admin |
|---|---|---|---|
| Sees | only the files they created | all files | all files |
| Upload, scan, draft, approve | yes (own files) | yes | yes |
| Approved message | a **preview**, never e-mailed | really e-mailed | really e-mailed |
| Manage people, mail settings | no | no | yes |

Why members never send real e-mail: nobody has proved that the address they typed is theirs, so otherwise anyone could make this system e-mail a stranger. A member may create up to 25 files; ids are made by the server so nobody can probe for other people's files; a file you may not see answers "not found", the same as a file that does not exist. At most 20 new accounts are accepted per hour. `MORTGAGEMATE_SIGNUP=off` closes sign-up. An admin can promote a member to reviewer on the Team page.

## Documentation

| File | Purpose |
|------|---------|
| [PROJECT_PLAN.md](PROJECT_PLAN.md) | Sprint-by-sprint plan |
| [ARCHITECTURE.md](ARCHITECTURE.md) | System design and decisions |
| [SPRINT_STATUS.md](SPRINT_STATUS.md) | Progress, tests, known issues |
| [LEARNING_NOTES.md](LEARNING_NOTES.md) | Concepts learned, in my own words |
| [INTERVIEW_PREPARATION.md](INTERVIEW_PREPARATION.md) | Questions and how to explain the project |
| [CHANGELOG.md](CHANGELOG.md) | What changed, when |
| [PROJECT_GUIDE.md](PROJECT_GUIDE.md) | Start here: the goal, every sprint, and why each technology was chosen |
| [CODE_WALKTHROUGH.md](CODE_WALKTHROUGH.md) | Every file of Sprints 0 to 8 explained in plain words |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Putting a public demo on the internet, step by step |

## Sending (Sprint 9)

Everything stays on this computer by default: approved messages become `.eml` files in `data/test_inbox/` (git-ignored) that any mail program can open. Settings are real environment variables:

| Variable | Meaning |
| --- | --- |
| `MORTGAGEMATE_MAIL` | `smtp` = REAL e-mail to the borrower's address; `file` (default) = write `.eml` files, send nothing |
| `MORTGAGEMATE_TEST_INBOX` | folder for `file` mode |
| `MORTGAGEMATE_SMTP_HOST`, `_PORT` (587 or 465), `_USER`, `_PASSWORD`, `_FROM`, `_SECURITY` | for `smtp` mode |
| `MORTGAGEMATE_ALLOWED_DOMAINS` | optional limit. In `smtp` mode: empty = any valid address; set = ONLY those domains. In `file` mode: extra domains beyond the test ones |
| `MORTGAGEMATE_WORKER=on` | start the background sender (every 10 s). Without it, call `POST /outbox/process` |
| `MORTGAGEMATE_WEBHOOK_SECRET` | shared secret for `POST /webhooks/documents`; unset = the webhook answers 503 |

Walk through a whole send against a real server with `python docs/live_check_sprint9.py`. Create the new tables first with `alembic upgrade head` (migration 0006).

Known limits: reminders run when `POST /reminders/run` is called (use any scheduler); one outbox row per approved draft means a person must retry by hand after "failed" or "uncertain".

### Real e-mail

Every message is still approved by a person first; the AI never sends anything by itself. To send real mail, add these lines to the git-ignored `.env` file (Gmail example; any provider with SMTP works):

```
MORTGAGEMATE_MAIL=smtp
MORTGAGEMATE_SMTP_HOST=smtp.gmail.com
MORTGAGEMATE_SMTP_PORT=587
MORTGAGEMATE_SMTP_USER=you@gmail.com
MORTGAGEMATE_SMTP_PASSWORD=your-16-letter-app-password
MORTGAGEMATE_WORKER=on
```

Gmail needs an *app password* (Google account, Security, 2-Step Verification, App passwords), not your normal password. Check the settings with one real message to yourself:

```powershell
python -m app.send_test you@gmail.com
```

`GET /mail/status` shows how sending is set up (never the password). The password is only ever read from `.env` / the environment, and the connection is encrypted before it is sent.
