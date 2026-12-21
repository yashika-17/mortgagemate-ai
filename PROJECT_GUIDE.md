# MortgageMate AI: the project guide, sprint by sprint

**What this is.** The story of the whole project in one place: the goal, how each sprint was planned,
what was built, which technology was chosen and **why**, and where to find it in the code.
It is the "why" companion to [CODE_WALKTHROUGH.md](CODE_WALKTHROUGH.md), which is the "how, file by file"
(and covers Sprints 0 to 8 in detail; Sprints 9 to 12 are explained here).

**How to read it.** Part 1 and Part 2 give the whole picture (15 minutes). Then read one sprint at a time
in Part 3. Part 4 lists what is honestly *not* done. Every sprint ends with a "Say it in one sentence"
line: if you can say that sentence and answer "why", you understand the sprint.

## Contents

1. [The goal](#1-the-goal)
2. [The technology, and why each piece was chosen](#2-the-technology-and-why-each-piece-was-chosen)
3. [Sprint by sprint](#3-sprint-by-sprint)
4. [How the plan changed, and what is not done](#4-how-the-plan-changed-and-what-is-not-done)
5. [Questions to test yourself](#5-questions-to-test-yourself)

---

## 1. The goal

**The real-world problem.** A person applies for a mortgage and must send documents: pay stubs, bank
statements, a W-2 tax form, a photo ID. Staff then check each file by hand: is a document missing? Is it
readable? Does the stated income match the paper? Then they write to the borrower to ask for what is missing.
It is slow, repetitive and easy to get wrong.

**What MortgageMate does.** It reads the documents (including scanned pictures), finds what is missing or
doubtful, answers questions about company policy with exact citations, and **drafts** a friendly message to
the borrower. A person reads, edits and approves that message before anything is sent.

**The rules that never change** (they shape every decision below):

1. **The AI never makes a lending decision.** It reads, flags and drafts. Decisions are people's.
2. **A human approves every message** that leaves the system.
3. **Business rules are plain Python, separate from the AI.** The AI is "probabilistic" (usually right,
   sometimes wrong). Rules such as "debt-to-income above 43% needs review" must be exact, so they are ordinary
   code, tested, and never delegated to a model.
4. **Everything the AI says is checked by Python before use.** A value must be quoted from the document; a policy
   answer must cite a real section with a word-for-word quote. Anything that fails is removed, not guessed.
5. **Fake data only.** Every borrower and document in the project is invented.

**The main objective, in one line:** build a complete, trustworthy, deployed AI application that shows
applied-AI engineering skill: not "call an AI and print the answer", but an AI **inside** a system with rules,
checks, a database, logins, tests and a human in control.

**Why a project and not just lessons?** Each sprint teaches one real skill (Python, APIs, databases, OCR,
LLMs, RAG, agents, integrations, security, front end, deployment) *by adding a real feature* that the next
sprint builds on. At the end you have a portfolio piece and can explain every layer.

---

## 2. The technology, and why each piece was chosen

| Layer | Chosen | Why this | What else was possible |
|---|---|---|---|
| Language | **Python 3.12** | Every library we needed (PDF, OCR, AI, web) supports it well; the main language of applied AI | 3.13: newer, but occasional gaps in OCR/ML libraries |
| Web API | **FastAPI** (+ **Uvicorn** server) | Checks incoming data automatically, writes interactive API docs for free, simple to read | Flask (less built-in checking), Django (bigger, more to learn) |
| Data shapes | **Pydantic** (comes with FastAPI) | Describes what a request and a response must look like; bad data is refused with a clear error | Hand-written checks |
| Database | **PostgreSQL** in production, **SQLite** and an in-memory store for tests | Postgres is the real thing (many users at once). SQLite needs no setup, so tests are fast. The same tests run on all three, so they cannot drift apart | Only SQLite (fine for one user, not for a website) |
| Talking to the DB | **SQLAlchemy** + **psycopg** | One set of code works on SQLite and Postgres; protects against SQL injection | Raw SQL (more code, more risk) |
| Changing the DB over time | **Alembic** migrations (0001 to 0008) | Every schema change is a versioned, reversible file, so a live database can be upgraded safely | Editing tables by hand |
| Reading PDFs | **PyMuPDF** (pinned to 1.x) | Fast, reads the text layer and can draw a page as a picture. Version 2 pulls in machine-learning packages we do not use | pypdf (no page rendering) |
| OCR (reading pictures) | **Tesseract** via **pytesseract**, **Pillow**, **numpy** | Free, runs on our own machine (documents never leave it), standard tool. numpy measures picture quality (blur, tilt, light) | Cloud OCR (costs money, sends documents away) |
| Classifying documents | **Rules** (weighted phrases) first | Explainable ("matched these phrases"), free, testable; it refuses to guess on thin evidence | A trained model: needs lots of labelled data we do not have |
| The AI model | **Claude** (Anthropic SDK) and **Groq** (plain HTTP), behind **one file** `app/llm.py` | One method, `complete_json`, so the model can be swapped without touching anything else. Groq was added because it has a free key | Hard-wiring one provider |
| Searching policies (RAG) | **BM25 keyword search + local LSA vectors**, in memory | 53 policy sections fit in memory; no download, no key, nothing leaves the computer; repeatable in CI. We *measured* that the mix did not beat keywords alone, and wrote that down | pgvector or a vector database (more machinery for no gain at this size) |
| The agent | **LangGraph** with a *fixed* path | The steps are written in Python; the AI only fills two boxes (read fields, choose words). It cannot skip a check or invent a step | Letting the model pick its own tools: flexible but hard to trust |
| Sending mail | **Outbox pattern**, **SMTP** (Gmail for real mail), **HMAC-signed webhooks** | "Send" can fail halfway; the outbox guarantees *at most once*. Signatures prove a webhook really came from the sender | Sending inside the approve click (can send twice or lose a message) |
| Passwords and sessions | **scrypt** (Python's built-in `hashlib`), random session tokens stored only as hashes, httponly cookie | Nothing extra to install; a stolen database does not reveal passwords or sessions | Storing passwords (never) |
| Front end | **React + TypeScript + Vite**, `react-router`, `lucide-react` icons, hand-written CSS, **Vitest** | The most common stack for dashboards; TypeScript catches mistakes while typing; no outside fonts or scripts, so it works offline and leaks nothing | Plain HTML pages (hard to make good-looking), a UI kit (heavier) |
| Packaging | **Docker** (two stages: build the site, then the Python server) | The same image runs on any host, including OCR installed, as a non-root user | Installing by hand on a server |
| Hosting | **Render** (app) + **Neon** (PostgreSQL) | Both have a free tier with no card; the app's own disk is wiped on restart, so the data lives in Neon | Vercel (cannot run a long-lived Python server with OCR), a paid VPS |
| Automatic checks | **GitHub Actions** (three jobs: front end, Docker, Python with a real PostgreSQL) | Every push is tested the same way, so "works on my computer" is not enough | Testing only by hand |
| Source control | **Git**, one branch per sprint, merged only when tests pass | Mirrors real team work; a bad sprint never touches `main` | Committing straight to `main` |

---

## 3. Sprint by sprint

**How every sprint was planned.** The same loop each time (see [PROJECT_PLAN.md](PROJECT_PLAN.md)):

> explain the idea, show a tiny example, build one piece, run it, test it, fix it, write it down.

Two ordering ideas drive the whole plan:

- **Build the trustworthy middle first.** Rules, data format, API and database (Sprints 1 to 4) come *before* the
  AI parts, because the AI needs somewhere to put its results and rules to check them against.
- **One new risk per sprint, each behind tests.** And every guard is checked by *breaking it on purpose* to see a
  test fail. A test that cannot fail proves nothing.

### Sprint 0: environment, Git, architecture

- **Goal:** a clean workshop before any code.
- **Built:** the repository, a virtual environment (`.venv`, so the project's libraries do not mix with the
  computer's), a git-ignored `.env` for secrets, `.gitignore`, `.env.example`, and the first docs.
- **Why:** a leaked key in Git is the classic beginner disaster. Setting up `.env` and `.gitignore` first made
  "no secrets in the public repo" a habit from day one.
- **Say it in one sentence:** *Secrets live in `.env`, which Git ignores; the virtual environment keeps the project's
  libraries separate.*

### Sprint 1: Python fundamentals, the first rules

- **Goal:** write the business rules as plain, testable Python.
- **Built:** `app/rules.py`: debt-to-income ratio (`calculate_dti`), "does this need review" (`needs_dti_review`,
  over 43%), missing documents (`find_missing_documents`), income consistency (`is_income_consistent`, within 10%).
  Fake borrowers in `app/sample_data.py`.
- **Why first:** these rules are the part that must be *exactly* right, so they are the foundation and stay free of AI.
  A bad input (income of zero) returns "not computable" instead of dividing by zero and crashing.
- **Say it in one sentence:** *The lending-style rules are small, exact Python functions that never involve an AI.*

### Sprint 2: the `Borrower` class, JSON, errors, Pytest

- **Goal:** a clean data model and the first automated tests.
- **Built:** the `Borrower` dataclass with validation (rejects NaN, infinity, wrong types, duplicate ids), a JSON
  loader with clear errors, 120 generated fake borrowers, a portfolio summary.
- **Why:** real data is messy; refusing bad data at the door is cheaper than finding it later. Pytest started *here*,
  not at the end, so every later sprint had a safety net.
- **Say it in one sentence:** *Data is validated when it enters, and tests were there from the start.*

### Sprint 3: FastAPI, REST, HTTP, Pydantic

- **Goal:** put the rules behind a web API.
- **Built:** about 8 endpoints, safe document upload (type, size, file-signature and filename checks), paging and
  filtering. Storage was **in memory** on purpose.
- **Why in memory first:** so HTTP and databases are not learned at the same time. Sprint 4 swaps the storage
  without changing the API.
- **Say it in one sentence:** *FastAPI exposes the rules over HTTP, and Pydantic refuses malformed requests.*

### Sprint 4: SQL, PostgreSQL, SQLAlchemy, Alembic

- **Goal:** make data survive a restart.
- **Built:** tables (`app/orm.py`), `SqlBorrowerStore` (`app/sql_store.py`), migration 0001, and a `DATABASE_URL`
  setting that picks the database. The in-memory store and the SQL store obey the **same contract** and share the
  same tests (`tests/test_store_contract.py`).
- **Why:** this is the "storage layer" swap planned in Sprint 3. CI runs everything against a real PostgreSQL.
  Tests found real bugs here: a duplicate-id race and a lost update when uploads arrived together.
- **Say it in one sentence:** *One interface, three storage backends, one shared test suite.*

### Sprint 5: PDFs, OCR, classification

- **Goal:** read uploaded documents and say what they are.
- **Built:** `app/extraction.py` (reads the PDF text; pages with almost no text are drawn as a picture and sent to
  OCR), `app/classifier.py` (weighted phrases: pay stub, bank statement, W-2, photo ID, or "unknown"),
  `app/documents.py` (combines them and adds *review reasons*: type mismatch, unknown, weak evidence, unreadable).
  Fake documents in `data/samples/`. A broken or hostile file becomes a warning, never a crash.
- **Why rules before AI:** a classifier you can *explain* ("it matched these phrases") and that refuses to guess is
  the right first version, and gives a baseline the AI must later beat.
- **Say it in one sentence:** *We read text and pictures, classify with explainable rules, and flag what we cannot read.*

### Sprint 6: LLM engineering, structured extraction

- **Goal:** let an AI pull fields out of a document **without trusting it**.
- **Built:** `app/llm.py` (the only file that talks to the model; every failure becomes one `LlmError`; off unless
  configured) and `app/field_extraction.py`. The model returns a value, a confidence and a *quote* for each field. Then
  **Python checks**: right shape, right type, the quote really appears in the document, the value appears in the
  quote, confidence is high enough, and the fields make sense together (net pay is not above gross, dates in order,
  ID not expired). A failed check removes the value and adds a plain-words reason.
- **Safety choices:** document text is fenced and labelled untrusted (so text inside a PDF cannot give orders to the
  model); we never ask for SSNs or account numbers; uploading never calls the model (extraction is an explicit action).
- **Say it in one sentence:** *The AI proposes with a quote; Python disposes. Unsupported values are dropped.*

### Sprint 6.5: robustness to real-world documents

- **Goal:** survive blurry phone photos, sideways pages, and privacy risk.
- **Built:** redaction (`app/redaction.py`: sensitive numbers are removed before any AI call), picture quality
  measurements (`app/image_quality.py`), cleaning (`app/image_cleaning.py`), a page reader that tries several cleaned
  versions and turned pages and **requires two readings to agree** (`app/page_reader.py`), a verdict for each document
  (`OK` / `NEEDS_REVIEW` / `UNREADABLE`), a damage generator (`app/degrade.py`) and a scoreboard
  (`app/eval_pipeline.py`).
- **The result that matters:** on 99 deliberately damaged documents there were **0 confident-but-wrong** readings.
  The two-readings rule caught an OCR slip that read "$3,310.00" as "3.31" with 94% confidence.
- **Say it in one sentence:** *When we cannot read something reliably we say so, instead of guessing.*

### Sprint 7: RAG, policy questions with checked citations

- **Goal:** answer "what is our rule on...?" from the written policies, with proof.
- **Built:** policies as Markdown files in Git (`data/policies/`), split at numbered headings
  (`app/policy_index.py`), BM25 + local LSA search, and `app/policy_qa.py`: every statement needs a section id we
  supplied, a word-for-word quote, and no number missing from the quote, otherwise it is removed. Off-topic questions
  and requests for a lending decision never reach the model. `app/eval_policy.py` is an exam of 36 questions.
- **The honest findings:** the right section was first 75% of the time; a hybrid search did **not** beat plain keyword
  search; a real model sometimes added a harmless but unsupported phrase beside a genuine quote, which the checks
  cannot catch. These are written in the docs, not hidden.
- **Say it in one sentence:** *RAG = find the right pages first, then let the model answer using only those, with
  citations Python verifies.*

### Sprint 8: the workflow agent with human approval

- **Goal:** one automatic path from "new document" to "draft message", with a person at the end.
- **Built:** `app/agent.py` (LangGraph): read new documents, find gaps (`app/gaps.py`), look up the policy, write a
  message (`app/borrower_message.py`), check it, retry once, otherwise use fixed wording, save a draft. Endpoints under
  `/drafts`: a person approves (optionally edited) or rejects with a reason.
- **Key design choices:** the path is fixed in Python; "approval" is a **database row** (so it survives restarts and
  one UPDATE guarantees a single decision, even with ten simultaneous clicks); a draft is refused if the file changed
  after it was written; the AI never sees the borrower's name, income or staff notes.
- **A real finding:** reading the real model's messages showed two problems the automatic checks missed (it revealed an
  internal limit and changed a deadline). Both were fixed. Lesson: *read the outputs, not just the scores.*
- **Say it in one sentence:** *The agent follows a fixed path, the AI only chooses words, and a person decides.*

### Sprint 9: integrations and automation (sending, reminders, webhooks)

- **Goal:** actually deliver approved messages, safely.
- **Built:**
  - **The outbox** (`app/outbox.py`, `app/worker.py`): approving a draft adds exactly one outbox row (a database
    UNIQUE rule enforces it); a background worker sends it. Temporary failures retry after 1, 2, 4... minutes (max
    5 tries); permanent ones become `failed`; a program that died mid-send leaves an `uncertain` item that is
    **never retried automatically**.
  - **Mailer** (`app/mailer.py`): by default writes `.eml` files; real SMTP is optional. Test mode only allows reserved
    test domains, checked when queuing *and again* at the moment of sending.
  - **Reminders** (`app/reminders.py`): a new draft for borrowers still missing documents after 3+ days (max 3 in
    total; none while a person already has a draft open). A person approves each.
  - **Signed webhook** (`app/webhooks.py`): HMAC-SHA256 over timestamp + body, 5-minute freshness, event ids remembered
    so a repeat is acknowledged but not handled twice.
- **Why "uncertain" and not "just retry":** if the program dies after the mail server said "ok" but before we wrote
  "sent", we cannot know. Retrying risks a duplicate; not retrying risks a missing message. For a message to a
  borrower we choose **at most once** and let a person look.
- **Sprint 9b:** real Gmail SMTP, tested with a real inbox.
- **Say it in one sentence:** *Sending goes through an outbox so it can fail, retry or stop safely and never send twice.*

### Sprint 10: staff logins and a dashboard-ready API

- **Goal:** only the right people can see and do things; the API serves a real dashboard.
- **Built (`app/auth.py`):** scrypt-hashed passwords, random session tokens stored **only as hashes**, 8-hour sessions,
  lock for 15 minutes after 5 wrong passwords, the same error for every kind of wrong login (so it does not reveal
  which emails exist). Roles `reviewer` and `admin`. Every endpoint needs a login except `/health`, login, and the
  signed webhook, and **a test walks every route** to prove it. Approvals record who *really* approved. Plus dashboard
  numbers, search, a login-protected file viewer, security headers and an access log with no bodies or cookies.
- **Say it in one sentence:** *No password is stored, no endpoint is open by accident, and a test proves it.*

### Sprint 11: the React dashboard

- **Goal:** a good-looking, usable front end for the whole system.
- **Built (`frontend/`):** login, dashboard, borrowers (search, filters, add), a borrower file (drag-and-drop upload,
  preview, "Read with AI", draft a message), message review with a confirmation that names the address, sent
  messages with retry, policy Q&A, team and settings. The same Python server serves the built site, so there is **one
  thing to run** and no cross-site cookie problems.
- **Design choices:** hand-written CSS and no outside fonts (works offline, leaks nothing); page links use the part
  after `#`, so they work without special server settings; 19+ front-end tests; CI builds and tests the site.
- **Say it in one sentence:** *The dashboard is a React app built into static files that the API serves itself.*

### Sprint 12a: self sign-up and data separation

- **Goal:** a real website where anyone can sign up and log in, without being able to see other people's files.
- **Built:** `POST /auth/signup` (always creates a `member`, never a chosen role). Each borrower file has an
  `owner_id`; a member sees only their own files, drafts, outbox and counts. A file they may not see answers **404, the
  same as a missing one**, so its existence is not revealed. A member's approved message becomes a **preview** and is
  never e-mailed (enforced inside the outbox code, so it holds even when the worker re-queues after a crash).
  Server-made ids, 25 files per member, 20 sign-ups per hour.
- **Why:** the user's question "is it a loophole if strangers upload and scan documents?" was a good one. The answer
  was safeguards: separate data, no real email from free accounts, limits, and fake-data warnings.
- **Say it in one sentence:** *Anyone can join, but everyone sees only their own data, and free accounts cannot send mail.*

### Sprint 12b: deployment

- **Goal:** put it on the internet so someone else can open a link.
- **Built:** `Dockerfile` (stage 1 builds the site, stage 2 runs the Python server with OCR, as a non-root user, with a
  health check, running migrations on start), `.dockerignore` (no secrets, no real data), `render.yaml` (secrets are
  asked for in the dashboard, never stored), `docs/DEPLOYMENT.md`. The first admin is created from settings on start
  (once; never resets a password). CI now **builds the real image and tests it from outside**.
- **After launch (fixes found by using the live site):** the dashboard was slow on a remote database because it asked
  about every borrower one by one; it is now one counting query. A region setting I added was rejected by Render, so I
  removed it. The AI was switched on with a **shared hourly budget** (60 calls/hour for all visitors) so strangers cannot
  drain the free quota. An **Upload documents** button was added where people expect it.
- **Say it in one sentence:** *One Docker image, a free database elsewhere, secrets only in the host's dashboard, and CI
  proves the image works before it goes live.*

---

## 4. How the plan changed, and what is not done

**The plan changed along the way** (see the table in [PROJECT_PLAN.md](PROJECT_PLAN.md)):

- The original plan had Sprint 10 = "production engineering" and Sprint 11 = "frontend". We split work differently:
  login security became Sprint 10, the dashboard Sprint 11, and sign-up plus deployment Sprint 12, because you asked for a
  real website anyone can use.
- Sprints 6.5, 9b, 12a and 12b were added because real testing showed gaps (messy pictures, real email, strangers using
  the site, going live).
- Groq was added next to Claude because you chose not to pay for a Claude key.

**Honestly not done yet (also listed in README and SPRINT_STATUS):**

- **Sign in with Google** (planned as Sprint 12c; needs a Google client ID created with the live address).
- **Email verification and password reset by email.** Until verification exists, free accounts must not send real mail.
- **Per-person sign-up limit** (the limit is global, not per IP address).
- **Real photographs** were never tested (all documents are made up); the Claude provider was never called against the live
  API (only Groq was).
- **A screen-reader check, a phone-layout review, and end-to-end browser tests in CI.**
- **The shared AI budget can be used up by one visitor**, which would pause the AI for everyone for up to an hour.

---

## 5. Questions to test yourself

1. Why do the business rules live in plain Python instead of being decided by the AI?
2. In Sprint 6, a model returns "gross pay: $4,200" with the quote "Gross Pay 4,200.00". Which checks run, and what happens
   if the quote is not in the document?
3. Why does Sprint 9 have an `uncertain` state instead of retrying automatically?
4. Why does a member who requests someone else's file get a 404 instead of a 403?
5. Why are the in-memory store, SQLite and PostgreSQL all tested with the *same* tests?
6. Why is the AI's hourly budget shared, and what is its weak point?
7. Why was the dashboard slow only after deploying, and what was the fix?
8. Why does uploading a document never call the AI automatically? (Hint: Sprint 6.)

Check your answers against the sprint sections above. If one is unclear, tell Claude which number and ask for it to be explained
again, from scratch.
