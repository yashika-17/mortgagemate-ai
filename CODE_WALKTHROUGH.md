# MortgageMate AI: the complete walkthrough

**Who this is for:** someone new to programming who wants to understand every part of this
project and how the parts fit together. Nothing is assumed. Every new word is explained the
first time it appears, and there is a glossary at the end.

**Scope:** this file explains the code of Sprints 0 to 8 in detail. For the *why* of every sprint and every
technology choice, and for Sprints 9 to 12 (sending, logins, the dashboard, sign-up, deployment), read
[PROJECT_GUIDE.md](PROJECT_GUIDE.md).

**How to use it:** read Parts 1-3 first (about 20 minutes). They give you the whole picture.
Then use Parts 4-8 as a reference: look up a file when you want to know exactly what is in it.
Every code block marked "From `file`" is copied from the real file.

## Contents

1. [What we are building, and why](#1-what-we-are-building-and-why)
2. [The map: folders and layers](#2-the-map-folders-and-layers)
3. [Follow one loan file through the whole system](#3-follow-one-loan-file-through-the-whole-system)
4. [Foundations from zero](#4-foundations-from-zero) (Python, JSON, databases, tests, web APIs, Git)
5. [The code, file by file](#5-the-code-file-by-file)
   - [5b. Sprint 6.5: robustness to real-world documents](#5b-sprint-65-robustness-to-real-world-documents)
   - [5c. Sprint 7: policy questions (RAG)](#5c-sprint-7-policy-questions-rag)
   - [5d. Sprint 8: the workflow agent](#5d-sprint-8-the-workflow-agent)
6. [The tests, explained](#6-the-tests-explained)
7. [The supporting files](#7-the-supporting-files)
8. [How the rest of the project plugs in](#8-how-the-rest-of-the-project-plugs-in)
9. [Glossary](#9-glossary) and [self-check questions](#10-self-check-questions)

---

## 1. What we are building, and why

### The real-world problem

When someone applies for a mortgage (a home loan), they send a pile of documents: pay stubs,
bank statements, a tax form called a W-2, a photo ID. A human employee (an *underwriter*) has to
check that everything is there, that the numbers add up, and that nothing looks wrong. That is
slow and repetitive.

### What MortgageMate does

It is an assistant that does the **boring checking first** and tells the human where to look:

- "Daniel's file is missing two documents."
- "Daniel says he earns 6000 a month, but his pay stub says 4900."
- "Daniel's debts are 60% of his income, which is above our review line."

It does **not** decide anything. It never says "approve" or "deny". That is a deliberate rule
of the project: **an AI assistant flags, a human decides.**

### The rules of the project (these never change)

1. **Synthetic data only.** Every person in this project is made up. No real names, no real money.
2. **No automated lending decisions.** The system flags and summarizes. A human approves.
3. **Rules and AI are kept apart.** Plain Python rules ("is debt above 43% of income?") give the
   same answer every time. AI is *guessing*, so anything an AI produces is checked before use.

### The whole plan in one picture

```
 photo / PDF  -->  OCR  -->  AI reads  -->  clean data  -->  RULES  -->  flags  -->  AGENT  -->  human
 of a document     text      the text       (Borrower)      (Python)    for review   drafts a     decides
                                                                                      follow-up
 |------ Sprint 5 ------|--- Sprint 6 ---|-- Sprints 2-4: DONE --|- Sprint 1: DONE -|-- Sprint 8 --|
```

- **OCR** ("optical character recognition") means a program that reads the text out of a picture.
- **RAG** (Sprint 7) means letting the AI look things up in our policy documents before answering.
- **Agent** (Sprint 8) means an AI that follows a multi-step workflow: check the file, find gaps,
  draft a message to the borrower, and wait for a human to approve it.

### Where we are

This picture shows the plan as it stood after Sprint 4: the right-hand side (rules, clean data, a web API, a
real database) was built first, because the AI parts need somewhere to put their results and rules to check them
against. Since then everything has been built and deployed: OCR (Sprint 5), AI extraction (6, 6.5), policy Q&A
(7), the agent (8), sending and webhooks (9), logins (10), the React dashboard (11), sign-up and a live website
(12). Sprints 0 to 8 are explained in this file; Sprints 9 to 12 are in [PROJECT_GUIDE.md](PROJECT_GUIDE.md).

---

## 2. The map: folders and layers

### Folders

```
mortgagemate-ai/
|-- app/                      <- the program itself
|   |-- sample_data.py        required document list + 3 example people
|   |-- rules.py              THE BRAIN: the 4 business rules
|   |-- models.py             the Borrower class (one validated applicant)
|   |-- loader.py             reads borrowers from a JSON file
|   |-- generate_data.py      makes the 120 fake borrowers
|   |-- portfolio.py          checks one borrower / counts across everyone
|   |-- report.py             prints a text report
|   |-- check_rules.py        the very first quick self-checks
|   |-- schemas.py            shape of data going in/out of the web API
|   |-- store.py              memory storage (+ shared error types)
|   |-- orm.py                the database tables, described in Python
|   |-- db.py                 connecting to a database
|   |-- sql_store.py          database storage
|   |-- main.py               THE WEB API (the front door)
|-- data/borrowers.json       the 120 fake borrowers
|-- alembic/                  database "migration" scripts
|-- tests/                    1,127 automatic checks
|-- .github/workflows/        GitHub's automatic test runner
|-- README.md, SPRINT_STATUS.md, CHANGELOG.md, PROJECT_PLAN.md ...   documentation
|-- requirements.txt          the list of outside libraries we use
|-- .env.example              a template for settings/secrets (real .env is never saved to Git)
```

### Layers: who is allowed to call whom

Good programs are built in layers. Each layer only talks to the layer **below** it. That keeps
things understandable: when something breaks, you know which layer to look in.

```
+--------------------------------------------------------------+
|  WEB API          app/main.py, app/schemas.py                |  <- the outside world talks to this
|  "receive a request, check it, answer"                       |
+------------------------------+-------------------------------+
                               | uses
+------------------------------v-------------------------------+
|  WORKFLOW         app/portfolio.py                           |  <- "check one borrower / count all"
+------------------------------+-------------------------------+
                               | uses
+------------------------------v-------------------------------+
|  RULES            app/rules.py            (pure Python math) |  <- the brain, knows nothing about
+--------------------------------------------------------------+     web or databases

+--------------------------------------------------------------+
|  STORAGE          app/store.py (memory)                      |  <- where borrowers are kept
|                   app/sql_store.py + orm.py + db.py (database)|
+------------------------------+-------------------------------+
                               | stores / returns
+------------------------------v-------------------------------+
|  DATA SHAPE       app/models.py (Borrower)                   |  <- the one agreed format for a person
+--------------------------------------------------------------+
```

Two important consequences:

- **`rules.py` knows nothing about the web or databases.** It is just functions on numbers. That is
  why it is easy to test and why we trust it.
- **`main.py` does not know whether data is in memory or in a database.** It only calls methods
  like `store.get("B-002")`. That is why switching to a database in Sprint 4 changed almost nothing
  in the API.

---

## 3. Follow one loan file through the whole system

This is the most important section. We follow **Daniel Ortiz (B-002)** through every layer,
so you see how the files cooperate.

### Step 0: Daniel exists as data

In `data/borrowers.json`:

```json
{
  "borrower_id": "B-002",
  "name": "Daniel Ortiz",
  "stated_monthly_income": 6000.0,
  "documented_monthly_income": 4900.0,
  "monthly_debt_payments": 2950.0,
  "uploaded_documents": ["pay_stub", "photo_id"]
}
```

"Stated" income is what Daniel *wrote on his application*. "Documented" is what his pay stub *proves*.

### Step 1: The server starts

You run `python -m uvicorn app.main:app`. **uvicorn** is the program that listens for web
requests. **`app.main:app`** means "in the file `app/main.py`, use the thing called `app`".
`main.py` builds the app with `create_app(...)`, which:

1. picks a **store** (memory, or a database if `DATABASE_URL` is set),
2. if the store is empty, calls **`loader.load_borrowers()`** to read the JSON file,
3. which turns each entry into a **`Borrower`** object, and `Borrower` **checks** the data
   (blank name? negative debt? text where a number should be? it refuses),
4. and saves all 120 into the store.

### Step 2: Someone asks for Daniel's review

A client (a browser, a phone app, later our AI agent) sends this HTTP request:

```
GET /borrowers/B-002/review
```

("GET" means "give me something". The path says what.)

### Step 3: `main.py` receives it

FastAPI matches the path to the function `review_borrower` in `main.py`. That function:

1. calls `find_borrower("B-002")`, which asks the **store**: `store.get("B-002")`. The store gives back a `Borrower` object.
2. calls **`portfolio.review_flags(borrower)`**, which runs the rules.

### Step 4: The rules run (`rules.py`)

`review_flags` calls the brain three times:

| Rule | Input | Result for Daniel |
|------|-------|-------------------|
| `calculate_dti(2950, 4900)` | debt / documented income | `0.602` (60.2%) |
| `needs_dti_review(0.602)` | is it above 0.43? | `True` -> flag **"DTI needs review"** |
| `find_missing_documents(["pay_stub","photo_id"], REQUIRED)` | what is not uploaded? | `["bank_statement", "w2"]` -> flag **"missing documents"** |
| `is_income_consistent(6000, 4900)` | within 10%? 1100/6000 = 18.3% | `False` -> flag **"income mismatch"** |

### Step 5: The answer goes back

`main.py` packs the result into a shape defined in `schemas.py` (`ReviewOut`) and sends it back.
This is the **real** reply from your system:

```json
{
  "borrower_id": "B-002",
  "dti": 0.6020408163265306,
  "missing_documents": ["bank_statement", "w2"],
  "flags": ["DTI needs review", "missing documents", "income mismatch"],
  "needs_human_review": true,
  "note": "Flags only. A human makes every lending decision."
}
```

The `"note"` is there on purpose: even the reply reminds the reader that a human decides.

### Step 6: Daniel uploads a missing document

```
POST /borrowers/B-002/documents      (with a file and doc_type = "w2")
```

`main.py` runs five safety checks on the file (type, real contents, size, not empty, clean
filename), then calls `store.add_document(...)`. In the **database store** this:

1. adds a row to the `documents` table (the file itself),
2. adds `"w2"` to Daniel's `uploaded_documents` list,
3. does both **in one transaction**: either both happen or neither does.

Ask for the review again and `"w2"` is no longer in `missing_documents`. The rules did not change.
The *data* changed, and the rules reacted. That is the whole design.

### Step 7: The server restarts, and Daniel is still there

With the database, the data lives in a file/server **outside** the running program, so when
the server stops and starts again, Daniel and his w2 are still there. (With the memory store they
would vanish. This is the whole reason Sprint 4 exists.)

### Who calls whom (the whole system in one line)

```
client -> main.py -> store (memory or database) -> Borrower objects
                 \-> portfolio.py -> rules.py
```

---

## 4. Foundations from zero

If any of these are already familiar, skip ahead. Nothing later depends on remembering
every detail; the explanations are repeated where they are used.

### 4.1 Python things you will see everywhere

**Variables and types.** A variable is a labelled box: `income = 5000.0`. The *type* is the
kind of thing in the box: `int` (whole number), `float` (number with a decimal), `str` (text),
`bool` (`True`/`False`), `list` (ordered collection), `dict` (labelled collection).

**List** - an ordered row: `["pay_stub", "w2"]`. `"w2" in my_list` asks "is it in there?"

**Dictionary (dict)** - labelled boxes: `{"name": "Daniel", "debt": 2950}`. `d["name"]` gives `"Daniel"`.

**Function** - a named recipe. Inputs go in, an answer comes out:

```python
def calculate_dti(monthly_debt, monthly_income):
    return monthly_debt / monthly_income
```

**`if` / `else`** - choose what to do: `if income <= 0: return None`.

**`for` loop** - do something for each item: `for doc in required_documents: ...`.

**Type hints** - the `: float` and `-> bool` you see are labels for humans and tools ("this takes a
float, this returns a bool"). Python does not enforce them by itself.

**`None`** - Python's "nothing / no answer". We return `None` for "DTI cannot be calculated".

**f-strings** - text with values inside: `f"{borrower_id}: name is blank"`.

**`import`** - use code from another file: `from app.rules import calculate_dti`.

**Class and object** - a *class* is a blueprint (like a blank form); an *object* is one filled-in
copy. `Borrower` is the class; Daniel's record is an object. A class bundles **fields** (the data)
with **methods** (functions that belong to it). Inside a class, **`self`** means "this very object":
`self.name` is *this* borrower's name.

**Exceptions.** When something is wrong, Python can **raise** an exception: a loud "STOP".
Unless some code **catches** it with `try ... except`, the program halts. We raise our own named
exceptions (like `InvalidBorrowerError`) so the exact problem can be caught.

```python
try:
    borrower = Borrower(...)        # try this
except InvalidBorrowerError:        # if THAT specific problem happens...
    print("bad data")               # ...do this instead of crashing
```

**Decorator** - the `@something` line above a function adds behaviour to it. In `main.py`,
`@app.get("/health")` means "when a GET request for /health arrives, run the function below".

**`__name__ == "__main__"`** - a block that runs only when you start *that file directly*,
not when another file imports it.

### 4.2 JSON

JSON is a plain-text way to write down data that every programming language can read.
It looks like Python lists and dicts:

```json
[ {"name": "Asha", "income": 8500.0}, {"name": "Daniel", "income": 6000.0} ]
```

Python's `json` module turns that text into real Python lists and dicts (`json.loads`) and back
(`json.dumps`). We use JSON as the text format for the borrower file **and** for web API
requests and replies.

### 4.3 Databases (from absolute zero)

**What is a database?** A program whose only job is to **store data safely** and let **many
users read and change it at the same time** without corrupting it.

**Why not just keep data in Python variables?** Variables live in the program's memory. When the
program stops, they are gone. Why not a JSON file? A file has no protection when two requests write
at the same instant (one overwrites the other), no way to ask "give me everyone with debt over
3000" quickly, and nothing stops you saving nonsense. A database gives you all of that.

**Tables.** Data is organized into **tables**. A table is like a spreadsheet: one **row** per
thing, one **column** per fact. This is the real content of our database (printed from your
actual system):

```
borrowers table
 id | borrower_id | name          | stated_monthly_income | monthly_debt_payments | uploaded_documents
----+-------------+---------------+-----------------------+-----------------------+---------------------------------
  1 | B-001       | Asha Verma    | 8500.0                | 2100.0                | ["pay_stub","bank_statement","w2","photo_id"]
  2 | B-002       | Daniel Ortiz  | 6000.0                | 2950.0                | ["pay_stub","photo_id","w2"]
  3 | B-003       | Mei Chen      | 0.0                   | 1800.0                | ["pay_stub","bank_statement","w2"]
  4 | B-004       | Tomas Novak   | 5200.0                | 0.0                   | [...]

documents table
 id | document_id                          | borrower_pk | doc_type | filename | size_bytes
----+--------------------------------------+-------------+----------+----------+-----------
  1 | faf0d880-5eb9-421c-990e-1592ceafafd9 | 2           | w2       | w2.pdf   | 13
```

(That `w2` row belongs to Daniel: `borrower_pk = 2` points at Daniel's `id = 2`.)

**Keys.**
- **Primary key**: the column that uniquely identifies a row (`id`).
- **Foreign key**: a column that points at a row in *another* table. `documents.borrower_pk`
  points at `borrowers.id`. The database **refuses** a document that points at a borrower that
  does not exist. That is a safety net you do not have to code yourself.
- **Unique constraint**: a rule that no two rows may share a value. `borrower_id` is unique:
  the database itself refuses a second "B-002".

**SQL** is the language you use to talk to a database. For example:

```sql
SELECT borrower_id, name FROM borrowers WHERE stated_monthly_income = 0;
```

means "show me the id and name of every borrower whose stated income is 0". On our data it
returns Mei Chen (B-003), Hana Rahimi (B-014), Samuel Khan (B-037), Nina Khan (B-075) and
Mei Rahimi (B-109). Other words: `INSERT` adds a row, `UPDATE` changes one, `DELETE` removes one.

**SQLite vs PostgreSQL.** They are two different database programs that speak almost the same
language:

| | SQLite | PostgreSQL |
|--|--------|------------|
| What it is | A database in **one file** on your computer | A **server program** other programs connect to |
| Setup | Nothing: it is built into Python | Install a server (or run it in Docker) |
| Best for | Learning, tests, small tools | Real products with many users |

You have **not** installed PostgreSQL, and you do not need to yet. Locally we use SQLite.
On GitHub, every time code is pushed, a real PostgreSQL server is started for a few minutes and
our tests run against it. So the code is proven to work on both.

**ORM and SQLAlchemy.** Writing SQL by hand in Python is fiddly. An **ORM** (object-relational
mapper) lets you describe tables as Python classes and then work with Python objects instead.
**SQLAlchemy** is the library we use. When our code says `store.get("B-002")`, SQLAlchemy writes
this SQL for us (real output from your system):

```sql
SELECT borrowers.id, borrowers.borrower_id, borrowers.name, borrowers.stated_monthly_income,
       borrowers.documented_monthly_income, borrowers.monthly_debt_payments, borrowers.uploaded_documents
FROM borrowers
WHERE borrowers.borrower_id = ?        -- the ? is filled with 'B-002'
```

A nice side effect: values are passed separately from the SQL, so a name like
`Robert'); DROP TABLE borrowers;--` is stored as harmless text. (We have a test for exactly that.)

**Transactions.** A transaction is a group of changes that **all succeed or are all undone**.
Imagine moving money: subtract from A and add to B must both happen, or neither. For us: saving a
document *and* updating the borrower's document list. If the second step fails, the first is
undone, so the database is never left half-finished.

**Migrations (Alembic).** The structure of a database (which tables and columns exist) changes as a
project grows. A **migration** is a numbered script that changes the structure, such as
"create the borrowers and documents tables". **Alembic** runs them in order. Think of it as **Git
for the database structure**: every copy of the database (your laptop, GitHub's test server,
production) ends up with identical tables just by running `alembic upgrade head`.

**Concurrency.** A web server handles many requests **at the same moment**. That creates a class
of bugs that only appear when two things happen together, like two requests both checking "is B-7
free?", both seeing "yes", and both inserting it. We wrote tests that fire 10 requests at the same
instant, and they found two real bugs (see 5.11). Databases are designed to handle this safely,
which is another reason we use one.

### 4.4 Tests (Pytest)

**What is a test?** A tiny program that runs a piece of your code with a known input and checks
the answer is what you expect. Why bother? Because when you change something later, the tests
tell you within seconds if you broke something that used to work. That is what lets a project
grow safely.

**Anatomy of a test:**

```python
def test_dti_for_simple_case():
    assert calculate_dti(2000, 8000) == 0.25
```

- A function whose name starts with `test_`: Pytest finds and runs it automatically.
- **`assert`** means "this must be true". If it is false, the test **fails** and Pytest shows you why.

**Pytest** is the tool that finds and runs all tests: `python -m pytest`. Dots mean passes,
`F` means a failure.

**`pytest.raises`** checks that code fails *in the right way*:

```python
with pytest.raises(InvalidBorrowerError):
    Borrower(..., monthly_debt_payments=-5)   # this MUST raise, or the test fails
```

**Parametrize: why we have 1,127 tests from a few hundred lines.** `@pytest.mark.parametrize`
runs one test function once per row of a table:

```python
@pytest.mark.parametrize("debt, income, expected", [(2000, 8000, 0.25), (0, 5000, 0.0), ...])
def test_calculate_dti_normal_cases(debt, income, expected): ...
```

Each row becomes its own test with its own name, like
`test_is_income_consistent_examples[6000-4900-False]`. If one row fails, you see **exactly** which input.

**Fixtures** are reusable setup. A fixture prepares something a test needs (a fresh empty app, a
temporary folder) and hands it in as an argument. **`conftest.py`** is a special file where shared
fixtures live. Our `new_store` fixture is clever: it makes the same test run **once per storage
type** (memory, SQLite, and PostgreSQL when available). One test function proves all of them behave identically.

**`tmp_path`** is a built-in fixture: a fresh empty temporary folder for each test, deleted afterwards.
**`TestClient`** pretends to be a web browser and sends requests straight into our app, with no real server.

**Edge cases** are the unusual inputs where bugs hide: zero, negative numbers, empty lists, huge
values, names with quotes or emoji, "exactly at the limit", "one past the limit". Most of our
test rows are edge cases. This is what you asked for when you said 3 examples are not enough.

### 4.5 Web APIs and HTTP

An **API** (application programming interface) lets one program use another. A **web API** does it
over the internet using **HTTP**. Every interaction is a **request** and a **response**:

- **Request:** a **method** (what you want to do), a **path** (what you want it done to), and sometimes data.
  - `GET` = read something. `POST` = create something.
- **Response:** a **status code** (a number saying how it went) plus data.

| Code | Meaning | Where we use it |
|------|---------|-----------------|
| 200 | OK | a normal answer |
| 201 | Created | a borrower or document was created |
| 400 | Bad request | empty file |
| 404 | Not found | no such borrower |
| 409 | Conflict | that borrower id already exists |
| 413 | Too large | file over 5 MB |
| 415 | Unsupported type | not a real PDF/PNG/JPEG |
| 422 | Invalid data | a field is missing, wrong type, or out of range |

**FastAPI** is the library that makes writing a web API easy. **Pydantic** checks incoming data
against a described shape and produces automatic 422 errors with clear messages. Real example from
the system, sending a negative income:

```
422  {"detail": [{"type": "greater_than_equal", "loc": ["body", "stated_monthly_income"],
                  "msg": "Input should be greater than or equal to 0", "input": -5 ...}]}
```

**uvicorn** is the program that actually listens on a port for requests and hands them to FastAPI.
Open `http://127.0.0.1:8000/docs` while the server runs and FastAPI gives you a free interactive page
where you can click each endpoint and try it.

### 4.6 Git, GitHub and automatic testing

- **Git** saves versions of your project (**commits**), each with a message, so you can see
  history and go back. A **branch** is a parallel line of work: we use one branch per sprint, then
  merge it into `main`.
- **GitHub** is a website that stores a copy of your Git repository online, and shows it to others.
  `git push` uploads your commits.
- **GitHub Actions** (CI, "continuous integration") is GitHub running a script **automatically**
  every time you push. Ours (`.github/workflows/tests.yml`) borrows a clean Linux machine, installs
  the project, starts a PostgreSQL server, runs the migrations, starts the real app, and runs all
  the tests. A green check means all of that worked on a machine that is not yours.
- **Secrets** (passwords, API keys) must **never** be committed, because the repo is public.
  They go in a `.env` file that `.gitignore` tells Git to ignore.

---

## 5. The code, file by file

Order: data first, then rules, then everything built on them.

### 5.1 `app/sample_data.py`: the document list

**From `app/sample_data.py`:**
```python
REQUIRED_DOCUMENTS = ["pay_stub", "bank_statement", "w2", "photo_id"]
```

The four documents a loan file needs. **Everything else uses this list**, including the API
(`find_missing_documents(..., REQUIRED_DOCUMENTS)`). The file also holds the 3 hand-written people
from Sprint 1, kept for history. A test makes sure this list and the web API's allowed document
types can never disagree.

### 5.2 `app/rules.py`: the brain

Four functions. No web, no database, just numbers. **Same input, same output, every time.**

**From `app/rules.py`:**
```python
DTI_REVIEW_THRESHOLD = 0.43
```
A *constant* (capital letters = "do not change"). 43% is a common review guideline. Here it only
means "a human should look", never "deny".

**From `app/rules.py`:**
```python
def calculate_dti(monthly_debt: float, monthly_income: float) -> float | None:
    if monthly_income <= 0:
        return None  # dividing by zero would crash; "no answer" is more honest
    return monthly_debt / monthly_income
```
**DTI = debt-to-income ratio** = monthly debt payments divided by monthly income. 2000 / 8000 = 0.25 = 25%.
Lenders use it to see how stretched a borrower is. If income is zero or negative the division would
crash (or be meaningless), so we return `None`. `float | None` in the hint means "a number, or nothing".

**From `app/rules.py`:**
```python
def needs_dti_review(dti: float | None) -> bool:
    if dti is None:
        return True
    return dti > DTI_REVIEW_THRESHOLD
```
Missing DTI -> a human looks. Otherwise a human looks only if it is **strictly above** 0.43 (exactly
0.43 is *not* flagged, and a test pins that down).

**From `app/rules.py`:**
```python
def find_missing_documents(uploaded: list[str], required: list[str]) -> list[str]:
    missing = []
    for doc_type in required:
        if doc_type not in uploaded:
            missing.append(doc_type)
    return missing
```
Start with an empty list, go through each required document, and add it to `missing` if it was
not uploaded. The result keeps the order of the required list.

**From `app/rules.py`:**
```python
    if stated <= 0:
        return False
    difference=abs(stated-documented)
    return (difference/stated)<=tolerance
```
This is the function **you wrote**. `abs()` removes the minus sign, so it does not matter whether
the documents show *more* or *less* than stated. The difference as a fraction of stated income must
be within `tolerance` (10% unless told otherwise). Stated income of 0 or less returns `False`
(cannot compare), which also avoids dividing by zero.

### 5.3 `app/models.py`: the `Borrower` class

One applicant, as an object that **refuses to exist if its data is nonsense.**

**From `app/models.py`:**
```python
@dataclass
class Borrower:
    borrower_id: str
    name: str
    stated_monthly_income: float
    documented_monthly_income: float
    monthly_debt_payments: float
    uploaded_documents: list[str] = field(default_factory=list)
```
`@dataclass` is a shortcut: Python writes the setup code for you, so
`Borrower(borrower_id="B-1", name="Asha", ...)` just works. `default_factory=list` means "if no
document list is given, start with an empty one" (the odd spelling avoids a classic Python trap
where all objects would share one list).

Then the bouncer. `__post_init__` runs **automatically right after** a Borrower is created:

**From `app/models.py`:**
```python
        if not isinstance(self.borrower_id, str) or not self.borrower_id.strip():
            raise InvalidBorrowerError("borrower_id must be non-blank text")
```
First it checks the *kind* of each value (is the id text? is income a number, not `True`, not
`NaN`, not infinity? is the document list a list of text?). Then:

**From `app/models.py`:**
```python
        if self.monthly_debt_payments < 0:
            raise InvalidBorrowerError(f"{self.borrower_id}: debt payments cannot be negative")
```
This is the check **you** wrote (note `self.`). The result: **an invalid Borrower can never exist
anywhere in the program.** Everything downstream can trust its data. Stated income of 0 is
deliberately *allowed* here, because it is a real data-entry mistake that the *rules* should
flag, not a crash.

`InvalidBorrowerError` is our own exception type (it inherits from Python's `ValueError`), so other code
can catch exactly this problem.

### 5.4 `app/loader.py`: reading the JSON file

`load_borrowers()` turns the file into a list of `Borrower` objects, and fails **clearly**.

**From `app/loader.py`:**
```python
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise BorrowerDataError(f"file not found: {path}") from None
```
Step 1: read the file as text. If it does not exist, we raise our own clear error instead of
Python's confusing one.

Then `json.loads(text)` turns the text into a Python list (error if it is not valid JSON). Then:

**From `app/loader.py`:**
```python
    for position, entry in enumerate(entries, start=1):
        try:
            borrowers.append(Borrower(**entry))
```
For each entry, build a `Borrower`. `**entry` means "unpack this dict into labelled arguments":
`{"name": "A"}` becomes `name="A"`. `enumerate(..., start=1)` counts entries from 1 so an error can say
**"entry 7: ..."**, which tells you which line of a big file is wrong. The loader also rejects missing
fields, unexpected fields, and **duplicate `borrower_id`s** (it remembers seen ids in a `set`).

### 5.5 `app/generate_data.py`: the fake-people factory

Makes `data/borrowers.json`. Run it with `python -m app.generate_data`.

**From `app/generate_data.py`:**
```python
    story = rng.choices(
        ["clean", "high_debt", "missing_docs", "income_mismatch", "zero_stated_income", "messy"],
        weights=[50, 12, 14, 12, 4, 8],
    )[0]
```
Each fake person gets one "story", chosen by weighted chance: half are clean, the rest have one
kind of problem (or several, for "messy"). `rng = random.Random(SEED)` (with `SEED = 42`) is a random generator with a
fixed **seed**: it *looks* random but produces the **same 120 people every run**. That matters:
tests and reports give the same answers every time. The first 5 people are hand-written and kept
exactly as they were.

### 5.6 `app/portfolio.py`: one person, then everyone

**From `app/portfolio.py`:**
```python
    dti = calculate_dti(borrower.monthly_debt_payments, borrower.documented_monthly_income)
    missing = find_missing_documents(borrower.uploaded_documents, REQUIRED_DOCUMENTS)
    flags = []
    if needs_dti_review(dti):
        flags.append(FLAG_DTI)  # .append(x) puts x at the end of the list
```
`review_flags(borrower)` runs the three rules and collects the problem texts into a list.
Empty list = no problems. It uses **documented** income for DTI (what is proven, not claimed).
`FLAG_DTI = "DTI needs review"` is stored once at the top so a typo can never make two places disagree.

`summarize(borrowers)` loops over everyone, calls `review_flags` for each, and adds 1 to the right
counters in a dictionary (`counts["total"] += 1`; `+= 1` means "add 1 to what is there").
`ready` and `needs_review` use `if/else` because a person is in exactly one of those groups.
The three problem counters are separate `if`s, because **one person can have several problems**.
That is why those three add up to more than the `needs_review` total.

Run `python -m app.portfolio` for a printed summary. Result on the 120 people:

```
Ready for underwriter : 60    Need human review : 60
DTI above threshold   : 29    Missing documents : 28    Income mismatch : 24
```

### 5.7 `app/report.py` and `app/check_rules.py`: early helpers

- `report.py` prints a text block per person using the 3 hand-written examples. It was the first
  way we *saw* the rules working. `portfolio.py` is the modern version.
- `check_rules.py` was the first quick check, using plain `assert`s. Pytest replaced it (Section 6).
  Both are kept as a record of how the project started.

### 5.8 `app/schemas.py`: the shape of web data

Pydantic classes describing what goes **in and out** of the API.

**From `app/schemas.py`:**
```python
class BorrowerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")  # unknown fields (e.g. "ssn") are errors
    borrower_id: str = Field(min_length=1, max_length=40)
```
`BorrowerIn` is what a client must send to create a borrower. `Field(min_length=1, max_length=40)`
sets limits. `extra="forbid"` rejects fields we did not ask for (so nobody can sneak in a
`"ssn"`). The income fields use `ge=0` ("greater than or equal to 0") and `allow_inf_nan=False`.
`BorrowerOut`, `DocumentOut`, `ReviewOut`, `SummaryOut` and `BorrowerPage` describe what comes
**back**. Notice `DocumentOut` has no `content`: **file bytes are never sent back.**

**Two layers of checking, on purpose.** Pydantic (here) checks the *shape* of web input. `Borrower`
(5.3) checks the *meaning* and is also used when loading files or reading the database. If one
layer misses something, the other catches it.

### 5.9 `app/store.py`: storing borrowers in memory

Defines **what a store does** (its methods) and the first implementation.

| Method | Does |
|--------|------|
| `add(borrower)` / `add_many(list)` | save; `add_many` is **all-or-nothing** |
| `get(borrower_id)` | fetch one, or raise `BorrowerNotFoundError` |
| `all()` | everyone, in the order they were added |
| `add_document(...)` | save a file and update the borrower's document list |
| `documents_for(borrower_id)` | the files of one borrower |

**From `app/store.py`:**
```python
class InMemoryBorrowerStore:
    def __init__(self) -> None:
        self._borrowers: dict[str, Borrower] = {}
```
The "database" is a Python dictionary: `{"B-001": <Borrower>, ...}`. Fast, but gone when the program stops.

**From `app/store.py`:**
```python
        with self._lock:
            ids = [b.borrower_id for b in borrowers]
            for borrower_id in ids:
                if borrower_id in self._borrowers:
                    raise DuplicateBorrowerError(borrower_id)
```
A **lock** lets only one request at a time through this block, so two simultaneous requests cannot
both pass the "is it free?" check. Also: the store keeps and returns **copies** (`copy.deepcopy`), so
changing an object after saving it cannot secretly change what is stored. A real database behaves this way,
and the in-memory store copies it so both act alike.

This file also holds the shared **error types**: `DuplicateBorrowerError`, `BorrowerNotFoundError`,
and `StoredDocument` (a file plus facts about it).

### 5.10 `app/db.py` and `app/orm.py`: describing the database

**`db.py` - connecting.**

**From `app/db.py`:**
```python
DEFAULT_DATABASE_URL = "sqlite:///mortgagemate.db"
def get_database_url() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)
```
A **database URL** says what kind of database and where it is:
`sqlite:///mortgagemate.db` (a file) or `postgresql+psycopg://user:password@host:5432/name` (a server).
It is read from an **environment variable**, so real passwords are never written in code. `make_engine`
builds the **engine**, the object that owns the connections, with a few SQLite-specific settings
(allow several threads; turn on foreign-key checking, which SQLite leaves off by default).

**`orm.py` - the tables as Python classes.**

**From `app/orm.py`:**
```python
class BorrowerRow(Base):
    __tablename__ = "borrowers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    borrower_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
```
One class = one table; one `mapped_column` = one column. `primary_key=True` is the unique row number.
`unique=True` on `borrower_id` is the rule that makes the **database itself** refuse duplicates.
`nullable=False` means the column can never be empty. `DocumentRow` is the second table, with:

**From `app/orm.py`:**
```python
    borrower_pk: Mapped[int] = mapped_column(
        ForeignKey("borrowers.id", ondelete="CASCADE"), nullable=False, index=True
    )
```
The foreign key. `ondelete="CASCADE"` means if a borrower is deleted, their documents go too.
`index=True` makes looking up "all documents of borrower 2" fast.

Two honest trade-offs (worth saying in an interview): money is stored as `Float`, where real
systems use an exact decimal type; and file contents are stored in the database for now.

### 5.11 `app/sql_store.py`: the database store

Same methods as the memory store, but saving to the database through SQLAlchemy.

**From `app/sql_store.py`:**
```python
        try:
            with self._sessions.begin() as session:
                session.add_all([_to_row(b) for b in borrowers])
        except IntegrityError:
            raise DuplicateBorrowerError("borrower id already exists") from None
```
- A **session** is one short conversation with the database. `begin()` starts a **transaction**; when the
  `with` block ends it **commits** (saves everything), or **rolls back** (undoes everything) on error.
- `_to_row` turns a `Borrower` into a table row; `_to_borrower` does the reverse (and `Borrower` re-checks
  the data on the way out).
- If a borrower id already exists, the **database** raises `IntegrityError`, and we convert it to our
  own `DuplicateBorrowerError`. Because the *database* decides, it is correct even if two servers
  insert the same id at the same instant.

**Two bugs our concurrency tests found (and why they matter):**
1. *Same id created twice at once* in the memory store: fixed with the lock above.
2. *Lost update* in `add_document`: it reads the document-type list, adds one, and saves it. When four
   uploads ran at the same moment, two types were lost, because the last save overwrote the others.
   PostgreSQL protects against it with a row lock (`with_for_update`); SQLite has no row locks, so we
   also use a Python lock. **A test found this before any real user could.**

### 5.12 `app/main.py`: the web API (the front door)

Everything the outside world touches. Built inside `create_app(...)` so tests get a fresh app each time.

**From `app/main.py`:**
```python
def create_app(seed: bool = False, store=None) -> FastAPI:
```
`store` is where data lives (memory by default, or the database). `seed=True` preloads the 120
borrowers, but **only if the store is empty**, so restarting never duplicates them.

**The endpoints** (each is a function with a decorator saying which request it answers):

| Request | Function | What it does |
|---------|----------|--------------|
| `GET /health` | `health` | answers `{"status": "ok"}` |
| `POST /borrowers` | `create_borrower` | create (201); 409 if the id exists; 422 if invalid |
| `GET /borrowers` | `list_borrowers` | list with `limit`, `offset` paging and `needs_review` filter |
| `GET /borrowers/{id}` | `get_borrower` | one borrower, or 404 |
| `POST /borrowers/{id}/documents` | `upload_document` | upload a file (5 checks, below) |
| `GET /borrowers/{id}/documents` | `list_documents` | the files of one borrower |
| `GET /borrowers/{id}/review` | `review_borrower` | run the rules, return the flags |
| `GET /summary` | `get_summary` | counts across everyone |

The `{borrower_id}` in a path is a **path parameter**: FastAPI takes that part of the URL and passes
it to the function as an argument.

**From `app/main.py`:**
```python
    def find_borrower(borrower_id: str) -> Borrower:
        """Look up a borrower or answer 404 (not found)."""
        try:
            return store.get(borrower_id)
        except BorrowerNotFoundError:
            raise HTTPException(status_code=404, detail=f"borrower {borrower_id} not found") from None
```
This helper is used by several endpoints. The **store** speaks its own language (`BorrowerNotFoundError`);
this helper **translates** it into the web's language (an HTTP 404). Each layer keeps its own vocabulary.

**Paging.** With 120 (later thousands of) borrowers you ask for a page at a time:
`GET /borrowers?limit=10&offset=20` = "10 borrowers, skipping the first 20".

**The upload's five safety checks** (this is real security thinking):

**From `app/main.py`:**
```python
FILE_SIGNATURES = {
    "application/pdf": b"%PDF-",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
}
```
1. **Content type** must be PDF, PNG or JPEG, else 415.
2. **Real contents must match.** Every PDF starts with `%PDF-`, every PNG with those eight bytes, every
   JPEG with `\xff\xd8\xff` (called "magic bytes"). A client can *lie* in the header, so we check the file itself.
   A program renamed `.pdf` is refused. (This is the answer to the open Sprint 3 question.)
3. **Size** at most 5 MB, read in a way that never loads a huge file fully into memory, else 413.
4. **Not empty**, else 400.
5. **Clean filename.** `../../etc/passwd` becomes `passwd`, so a name can never point outside a folder.

**Lazy app at the bottom of the file.** `uvicorn app.main:app` needs a ready-made `app`. We build it only
when asked (`__getattr__`), **not** when the file is merely imported. When we built it at import time,
importing `app.main` in the tests connected to the database and crashed if the tables did not exist yet.
GitHub's test run caught that, and the fix has its own test.

### 5.13 `alembic/` and the migration

**From `alembic/env.py`:**
```python
target_metadata = Base.metadata
```
Alembic's setup file. It reads the table descriptions from `orm.py` and the database URL from `DATABASE_URL`.
The migration `alembic/versions/0001_create_borrowers_and_documents_tables.py` has two functions:
`upgrade()` creates the tables and `downgrade()` removes them again. CI runs: upgrade, **`alembic check`** (do the
Python table descriptions match the migration exactly?), downgrade, upgrade, downgrade, to prove both directions work on PostgreSQL.

---

## 5b. Sprint 6.5: robustness to real-world documents

Sprints 5 and 6 worked on clean, computer-made documents. Real people upload phone photos taken in a
hurry: blurry, crooked, dark, turned sideways, cut off, compressed by a chat app. This sprint teaches the
pipeline to cope, and, more important, to **say so honestly when it cannot**. One rule drives everything:
**never return a confident value from garbage.** A flagged page costs a person a minute; a wrong number
that looks confident can cost a wrong decision.

Every document now ends in exactly one of three states (`app/documents.py`):

| State | Meaning | What happens |
|---|---|---|
| `OK` | Read cleanly, looks like what it was uploaded as | nobody needs to look |
| `NEEDS_REVIEW` | Read, but something is doubtful | a person looks; the reasons say what and how to fix it |
| `UNREADABLE` | Nothing trustworthy could be read | no text is kept, so nothing downstream can act on garbage |

### 1. Privacy first: `app/redaction.py` (before anything else)
Before any text can go to an AI service, a list of patterns (regular expressions) cuts out Social Security
numbers, account / routing / card numbers, EINs, ID numbers, phone numbers and emails, and puts a label like
`[REDACTED:SSN]` in their place. Names, dates and money amounts stay, because the extraction needs them.
Three layers protect this:
- `prepare_text` in `field_extraction.py` redacts, *then* cuts the text to the size limit, and the model
  only ever sees that text (the grounding check is also done against it);
- `complete_json` in `llm.py` refuses to send anything that still looks sensitive (a last guard);
- the AI step is **off unless `MORTGAGEMATE_LLM=on`** and credentials exist.
`GET .../extract/preview` shows exactly what would be sent, without sending it.
`docs/LLM_DATA_HANDLING.md` lists, in plain words, what is sent and what is not.
Redaction runs on untrusted text, so every pattern must take time proportional to the text length. Two early
patterns rescanned long runs from every position (20 seconds on 60,000 letters, found when a test felt slow);
they were rewritten and a test now feeds 100,000 hostile characters to each.

### 2. Measuring the picture: `app/image_quality.py`
Plain arithmetic on the grid of grey levels (0 black ... 255 white). Each measure becomes a plain-words issue:

| Problem | How it is measured, in simple words |
|---|---|
| blur | how steep the jump from paper to ink is at letter edges (blur softens it) |
| noise | what is left after removing every smooth shape (grain, bad scans) |
| too dark / faded | how bright the paper is, and the gap between darkest ink and paper |
| blank page | almost no dark pixels at all |
| tilt | turn the page in small steps; the angle where text rows line up most tidily is the tilt |
| turned 90 / 180 | try the page in each orientation and keep the one that reads |
| EXIF rotation | phones store "this photo is sideways" as a hidden note; `ImageOps.exif_transpose` obeys it |
| cropped edges | many text lines run into the picture border |
| low resolution | too few pixels for letters to be recognised |
| JPEG damage | an 8x8 block pattern that shows up after heavy compression |

Each issue has a severity: `info` (noticed and fixed, e.g. "page was straightened"), `major` (a person
should look) or `fatal` (cannot be read). The limits are in one table, `THRESHOLDS`, with a comment each.

### 3. Cleaning and reading: `app/image_cleaning.py` and `app/page_reader.py`
`image_cleaning.py` has the small steps (grey, even out shadows, stretch contrast, straighten, remove
speckles, black-and-white with Otsu's method, enlarge, sharpen). `page_reader.py` strings them together:
1. measure the picture; a blank page is never sent to OCR;
2. find the way up: try the page as it is, then turned (a hopeless picture gets just one attempt);
3. **a second opinion**: read the same page again from a differently cleaned picture. **Two readings must
   give the same numbers.** OCR can be confidently wrong (a comma read as a gap turned "$8,400.00" into
   "8.40 0.00" at 93% confidence), and agreement between two views is far better evidence than one score;
4. judge: garbage (too few real words, or OCR doubts itself) is thrown away, not returned.

Two more safety nets in `documents.py`, for scans only: a **completeness check** (a scanned pay stub must
contain its gross and net pay lines with amounts; a bank statement its four balances, because OCR can silently
drop a line hidden by glare) and a **split-amount check** (`8.40 0.00`).
A bug worth remembering: the first contrast step clipped the darkest and lightest 1% of pixels, but text is
only about 1% of a page, so it turned white paper grey. The fix stretches from the ink to the paper level.

### 4. Damaging fake documents on purpose: `app/degrade.py`
Real documents cannot go into a public repository, so we damage the fake ones. Ten kinds (blur, rotation,
perspective, noise, JPEG artifacts, low resolution, shadow, glare, cropping, fax-style black and white) at
three levels (mild, moderate, severe), plus turned pages (also via the EXIF note) and broken files (zero
bytes, truncated, garbage, password-protected, blank, mislabelled). Everything is repeatable: the "random"
choices come from a fixed seed built from the document type, the damage and the level.

### 5. The scoreboard: `app/eval_pipeline.py`
`python -m app.eval_pipeline` runs the pipeline over all 99 damaged documents and writes
`docs/EVALUATION_REPORT_SYNTHETIC.md` and `.json`. Each document is counted as **correct**, **flagged**,
**unreadable** or **confident but wrong** (verdict OK, yet a key amount is missing, an amount appears that is
not in the original, or the type is wrong). That last number must be zero; it is decided by plain checks
against the known original, no AI involved. With `--folder data/real` it reports on your own files instead
(hashed ids, no file names, and no "wrong" count, because there is no answer key).

### 6. Your own documents: `data/real/` and deleting
`data/real/` is ignored by Git (a test asks Git itself). `DELETE /borrowers/{id}/documents/{doc_id}`
removes a document together with its file, extracted text and extracted fields.

### What the tests prove
`tests/test_robustness.py` (real Tesseract; skipped with a reason if it is missing): mild damage gives the right
answer, moderate is never confidently wrong, severe is flagged or unreadable, turned pages are read upright,
broken files are never accepted, and confident-but-wrong is exactly zero. `test_image_quality.py` and
`test_page_reader.py` use a fake OCR to create situations a real one would only give by luck (disagreeing
readings, garbage, crashes).

---

## 5c. Sprint 7: policy questions (RAG)

A new employee asks: "How much rental income can we count?" An AI asked directly might give a confident number from some
other company's rules. **RAG** (Retrieval-Augmented Generation) fixes that: first *look up* our own rule, then answer
*only from what was found*, and show where it came from. Think of an open-book exam where you must cite the page.

```
question -> redact -> search the policies -> enough overlap? -> model writes from 4 sections -> Python checks quotes -> answer
                                               | no                 | off or failed
                                               v                    v
                                            "not found"          show the sections themselves
```

### 1. The book: `data/policies/`
Nine fictional policies as plain text files. Each starts with a small header (id, version, date, status), then numbered
sections. `DTI-2` means "policy DTI, section 2". One file is an **old** income policy marked `superseded`: it says rent
counts at 60%, the current one says 75%. Old rules look just as convincing as new ones, so they are dropped when the index
is built and can never be quoted. A test also compares the policies with the Python rules (43%, 10%, 5 MB).

### 2. Finding the section: `app/policy_index.py`
- `parse_policy` reads a file and cuts it at the headings. Each piece is a **chunk**. A broken file stops the program at
  once: no answer is better than an answer from a half-read rule.
- `words` turns text into comparable words: lower case, no filler words ("the", "is"), endings cut ("deposits" -> "deposit"),
  and different spellings joined ("debt-to-income" -> "dti").
- **Keyword search (BM25)** gives points for shared words. "Overdraft" is in one section, so it is worth a lot;
  "borrower" is in most, so it is worth little.
- **Vector search**: `LsaEmbedder` turns each section into 24 numbers. Words that often appear together get similar numbers, so
  two texts can be close without sharing every word. We compare the *direction* of the two lists (cosine similarity).
- `search` merges the two rankings by position: being 1st is worth more than 2nd, and being high in both lists is best.
- `is_answerable`: a search *always* finds something, even for "who won the football game?". So we ask what share of the
  question's important words the section contains. Below 40% we say "not found" and label the sections as possibly unrelated.

### 3. Writing and checking the answer: `app/policy_qa.py`
- A request such as "should we approve this loan?" is refused by a plain pattern, before any AI is involved.
- The model gets the question and at most 4 sections, and must return separate statements, each with a section id and a quote.
- `check_statement` then asks: did we supply that section? Is the quote in it, word for word? Is every number in the
  statement also in the quote? One "no" and the statement is removed.
- What it cannot catch: a real quote with a twisted explanation. That is why the quote is always shown to the person.

### Swapping the AI service: `app/llm.py`
The rest of the app only knows one method, `complete_json`. `AnthropicLlm` answers it with Claude and `GroqLlm` with an open
model at Groq, so adding Groq changed nothing in the extraction or policy code. `GroqLlm` waits and retries when the free plan says
"slow down". If the chosen service has no key, the AI stays off: we never quietly send text to a different company.

### 4. The scoreboard: `app/eval_policy.py`
68 questions with known answers, in two halves. We chose the 40% limit by looking at the **dev** half only, and then
measured the **test** half once. It is like practising on old exam papers and then sitting the real one. On the test half the right
section is first 75% of the time and in the first three 89%. Two honest findings: the mixed search was **no better** than plain
keyword search on this small library, and 4 of 28 good questions were wrongly turned away (our tiny embeddings do not
know that "Spanish" is a language). A neural embedding model could help; the same report would show whether it does.

---

## 5d. Sprint 8: the workflow agent

Until now a person had to press every button: read the document, check the rules, look up the policy, write an email. The
**agent** does that round in one go and puts a finished draft on someone's desk.

### 1. The path: `app/agent.py`
```
read documents -> find gaps -> look up policy -> write message -> check -> save draft -> (a person decides)
                      |                              ^              |
                      v                              |-- try once more if a check fails
                nothing to ask: stop
```
**LangGraph** is the library that runs this picture. Each box is a *node*: a normal Python function. All nodes share one
notebook, the *state*: each reads it and adds something. Each arrow is an *edge*, and at a fork a small function picks the way.
The AI does not choose the path. It works inside two boxes: reading documents, and choosing words.

### 2. What is missing: `app/gaps.py`
Plain Python makes two separate lists. **Gaps** are requests for the borrower (missing, unreadable or expired papers, an income
difference). **Staff notes** are for staff only (a high debt ratio, a suspicious-looking document). The message writer never
receives the staff notes, so they cannot leak into a message.

### 3. Writing and checking: `app/borrower_message.py`
- The AI gets the requests and the policy text. It does **not** get the name or income; Python adds "Dear Daniel Ortiz" at the end.
- `check_parts` checks that every request is there once, numbers come from the request or policy, and words such as "approved" or "guaranteed" are absent.
- If a check fails, the AI is told why and tries once more. If that fails too, or the AI is off, `template_parts` supplies our own
  wording. So there is always a correct message, with or without AI.

A lesson from the first real run: all 20 messages passed the checks, yet reading them showed the AI telling borrowers our
internal 10% limit, and changing "before your application date" into "within the last 30 days". Passing checks only means
the things you thought of are fine. We fixed both, and added a test for each.

### 4. The person decides: the `/drafts` endpoints
A draft is saved as **pending**. A person can **approve** it (with edits if they like; the original is kept), or **reject** it with a
reason. Three protections: it can only be decided once, even if two people click together; it cannot be approved if the file
changed in the meantime (perhaps the W-2 has just arrived); and nobody, not even a person, can approve a text that promises a loan.
Nothing is sent yet. That is Sprint 9.

---

## 6. The tests, explained

1,127 tests exist; 1,126 run locally and 1 is skipped on purpose.

| File | Tests | What it proves |
|------|------:|----------------|
| `tests/test_rules.py` | 462 | the 4 rules, with edge cases, boundaries and sweeps |
| `tests/test_loader.py` | 43 | `Borrower` rejects bad data; the loader fails clearly |
| `tests/test_portfolio.py` | 135 | flags per borrower, counts for everyone, all 120 real borrowers |
| `tests/test_api.py` | 394 | every endpoint and error code, **on every storage backend** |
| `tests/test_store_contract.py` | 79 | memory and database stores behave identically, incl. simultaneous requests |
| `tests/test_database.py` | 14 | restarts, migrations, database constraints, no database access at import |

### Reading a rules test

**From `tests/test_rules.py`:**
```python
@pytest.mark.parametrize(
    "debt, income, expected",
    [
        (2000, 8000, 0.25),
def test_calculate_dti_normal_cases(debt, income, expected):
    assert calculate_dti(debt, income) == pytest.approx(expected)
```
One function, many rows. `pytest.approx` compares decimals with tiny tolerance, because computers store
decimals imperfectly (0.1 + 0.2 is 0.30000000000000004).

**The sweep trick** (in `test_is_income_consistent_sweep`): for 5 stated incomes it moves the documented
income from -30% to +30% in 1% steps. The expected answer is **not** computed with our function; it is simply
`abs(pct) <= 10`. If we had reused our own code to compute the answer, a bug would cancel itself out
and the test would prove nothing.

### Why one test runs on several storage types

**From `tests/conftest.py`:**
```python
BACKENDS = ["memory", "sqlite"] + (["postgres"] if POSTGRES_URL else [])
@pytest.fixture(params=BACKENDS)
def new_store(request, tmp_path):
```
`params=BACKENDS` makes Pytest run every test that uses `new_store` once per backend, which is why you see
names ending in `[memory]` and `[sqlite]`. On GitHub there is also `[postgres]`.

**From `tests/test_api.py`:**
```python
def client(new_store):
    return TestClient(create_app(store=new_store()))
```
So the **same 197 API tests** run against the memory store *and* the database. If the database ever
behaved differently, a test would fail.

### The "10 requests at once" test

**From `tests/test_store_contract.py`:**
```python
    barrier = threading.Barrier(10)  # makes all 10 threads start at the very same moment
```
Ten threads all try to create the same borrower at the same instant. The test demands exactly **one**
success and nine "duplicate" errors. This is the kind of bug you would otherwise only discover in production.

### The skipped test

`test_github_actions_really_runs_the_postgres_tests` only runs on GitHub. It makes sure the PostgreSQL tests
**really ran** there. Without it, a broken workflow could silently drop PostgreSQL and still show green.

### How to run tests

```
python -m pytest -q                      # everything, quiet
python -m pytest -v tests/test_rules.py  # one file, one line per test
python -m pytest -k "income"             # only tests with "income" in the name
```

---

## 7. The supporting files

| File | What it is |
|------|------------|
| `pytest.ini` | Tells Pytest where tests live and to look for `app` in the project folder. |
| `requirements.txt` | Outside libraries with **pinned versions** so every machine installs the same thing. |
| `.env.example` | A template of settings (API keys, `DATABASE_URL`). The real `.env` is **never** saved to Git. |
| `.gitignore` | Files Git must ignore: `.env`, `.venv`, `*.db`, caches. |
| `.github/workflows/tests.yml` | GitHub's automatic test runner: see below. |
| `README.md` | The front page of the GitHub repo. |
| `SPRINT_STATUS.md`, `CHANGELOG.md`, `PROJECT_PLAN.md`, `ARCHITECTURE.md` | Progress, history, plan, design decisions. |

**What happens when you push to GitHub** (`tests.yml`):

**From `.github/workflows/tests.yml`:**
```yaml
    services:
      postgres:
        image: postgres:16
```
1. GitHub starts a **clean Linux machine** and a **PostgreSQL 16 server** next to it.
2. Installs Python and `requirements.txt`.
3. Runs the migrations on PostgreSQL (upgrade, check, downgrade, upgrade, downgrade).
4. Starts the **real server**, loads the 120 borrowers, creates a borrower over HTTP, **stops the server, starts it again**, and checks the borrower is still there.
5. Runs all the tests (including the PostgreSQL ones).

The PostgreSQL password in that file is a throwaway: the test server exists for minutes and is then deleted,
so it protects nothing and is not a secret.

---

## 8. How the rest of the project plugs in

Each future sprint connects to something that already exists.

| Sprint | New part | Plugs into |
|--------|----------|-----------|
| 5 | **PDF text + OCR + classifier**: reads a document image, produces text, decides "this is a pay stub" | The upload endpoint already accepts files and stores them (`add_document`). OCR will read `StoredDocument.content`. |
| 6 | **AI extraction**: turns OCR text into fields like income, employer | Its output is built into a **`Borrower`**, so the same validation (5.3) checks the AI's work. AI output is never trusted without that. |
| 7 | **RAG**: answers questions from policy documents, with citations | Done: see part 5c. It reuses the LLM wrapper and the redaction step. |
| 8 | **Agent (LangGraph)**: check file -> find gaps -> draft a follow-up -> **wait for human approval** | Done: see part 5d. It reuses the rules, the extraction and the policies. The human approval step enforces project rule 2. |
| 9 | Background jobs, webhooks, retries | Run work without making the web request wait. |
| 10 | Logging, monitoring, security, Docker | Wraps what exists. |
| 11 | React dashboard, final polish | Calls the same API. |

The pattern: **new, uncertain AI pieces feed into old, certain pieces** (validation, rules, storage) so the
system stays trustworthy.

---

## 9. Glossary

| Word | Plain meaning |
|------|---------------|
| **agent** | An AI that follows a multi-step workflow. |
| **Alembic** | Tool that applies versioned scripts to change a database's structure. |
| **API** | A way for one program to use another. |
| **assert** | "This must be true"; fails the test if not. |
| **BM25** | A classic keyword search score: rare shared words count most. |
| **branch** | A parallel line of work in Git. |
| **CI** | A computer that runs the tests automatically on every push (GitHub Actions). |
| **chunk** | One small piece of a long text, here one policy section. |
| **class / object** | Blueprint / one filled-in copy of it. |
| **commit** | One saved version in Git. |
| **constraint** | A rule enforced by the database itself (unique, not empty, foreign key). |
| **dataclass** | A shortcut for writing a class that mainly holds data. |
| **decorator** | The `@something` line that adds behaviour to the function below it. |
| **DTI** | Debt-to-income ratio: monthly debts divided by monthly income. |
| **edge case** | An unusual input where bugs hide (zero, empty, huge, exactly-at-the-limit). |
| **embedding** | A list of numbers describing what a text is about; similar texts get similar numbers. |
| **endpoint** | One URL + method the API answers, like `GET /summary`. |
| **environment variable** | A setting stored outside the code, such as `DATABASE_URL`. |
| **exception** | A "stop, something is wrong" signal; caught with `try/except`. |
| **fixture** | Reusable test setup handed to a test as an argument. |
| **foreign key** | A column pointing at a row in another table. |
| **HTTP** | The request/response language of the web. |
| **JSON** | A plain-text format for lists and dicts. |
| **lock** | Lets one thread at a time through a block of code. |
| **migration** | A numbered script that changes the database structure. |
| **OCR** | Reading text out of an image. |
| **ORM** | Describing tables as Python classes and rows as objects. |
| **parametrize** | Run one test function once per row of a table. |
| **path parameter** | A variable part of a URL, like the id in `/borrowers/B-002`. |
| **Pydantic** | Library that checks data against a described shape. |
| **PostgreSQL** | A real database server for production. |
| **primary key** | The column that uniquely identifies a row. |
| **RAG** | Letting an AI look things up in your documents before answering. |
| **seed** | A starting number that makes "random" data repeat identically. |
| **session** | One short conversation with the database. |
| **SQL** | The language databases understand. |
| **SQLAlchemy** | The library that writes SQL for us. |
| **SQLite** | A database that lives in a single file. |
| **status code** | The number that says how an HTTP request went (200, 404...). |
| **synthetic data** | Made-up data; no real people. |
| **table** | A grid of rows and columns inside a database. |
| **transaction** | Changes that all succeed or are all undone. |
| **uvicorn** | The program that listens for web requests and runs the app. |
| **venv** | A private folder of Python packages for one project. |

---

## 10. Self-check questions

Answer these in your own words. They are for **you**, to find out what still feels fuzzy, not a quiz for me.

1. Why does `rules.py` not know anything about the web or databases?
2. In `summarize`, why are the three problem counters separate `if`s, but `ready`/`needs_review` use `if/else`?
3. Why do we return `False` when stated income is 0 or less, instead of dividing?
4. Why does the upload check the file's real first bytes and not trust the type the client sent?
5. Why does the database use a `UNIQUE` rule, instead of the code first checking "does this id exist?" and then inserting?
6. What does a transaction protect us from? Give an example from this project.
7. Why does the same test run once for `memory` and once for `sqlite`? What would it mean if one failed?
8. When AI extraction arrives in Sprint 6, which existing files check its work, and why can't we skip that?

**Experiments to try** (they change nothing permanent):

```
python -m app.portfolio                  # the summary for all 120 borrowers
python -m pytest -v tests/test_rules.py  # watch hundreds of test names fly past
python -m uvicorn app.main:app           # then open http://127.0.0.1:8000/docs and click around
```
