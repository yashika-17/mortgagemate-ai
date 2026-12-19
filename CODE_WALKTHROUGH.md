# Code walkthrough, in simple words

Read this top to bottom once (10 minutes). Then every file will make sense.

## The big picture

MortgageMate takes a loan applicant (a "borrower"), looks at their file, and
**flags** anything a human should double check. It never approves or denies a loan.

```
data/borrowers.json  --(loader.py)-->  Borrower objects  --(rules.py)-->  flags  --(portfolio.py / report.py)-->  results
   the raw list         reads + checks     one per person     the "brain"     problems found       counts / printed report
```

Think of it like a school office: the JSON file is the pile of forms, the loader
is the clerk who checks each form is filled in properly, the rules are the
checklist, and the report is the summary sheet for the principal.

## Words you will keep seeing

| Word | Plain meaning |
|------|---------------|
| **function** | A named recipe: give it inputs, it gives back an answer (`def name(inputs): ... return answer`). |
| **list** | An ordered row of things: `["w2", "photo_id"]`. |
| **dictionary (dict)** | Labelled boxes: `{"name": "Asha", "age": 30}`. You look things up by label. |
| **class** | A blueprint for making objects, like a blank application form. |
| **object** | One filled-in copy of a class: Asha's form. |
| **field** | One labelled slot on the form (`name`, `stated_monthly_income`...). |
| **self** | "This very object". Inside a class, `self.name` means "my own name". |
| **exception / raise** | A loud "STOP, something is wrong!" The program halts there unless someone catches it. |
| **try / except** | "Try this; if that error happens, do this instead of crashing." |
| **JSON** | A text format for data that every language understands. It looks like dicts and lists written as text. |
| **import** | Borrow code from another file. |
| **test** | A tiny program that checks our code gives the right answer. |

## File by file

### `app/rules.py`: the brain (you wrote part of this)
Four small functions. Each one takes numbers/lists and returns an answer. Same input
always gives the same output, with no AI and no guessing. That is on purpose: a lending
rule must be predictable.

- `calculate_dti(debt, income)`: DTI = debt divided by income. 25% means a quarter of income goes to debts.
  If income is 0 or less we return `None` ("no answer") instead of crashing on divide-by-zero.
- `needs_dti_review(dti)`: is the DTI missing, or above 43%? Then a human should look.
- `find_missing_documents(uploaded, required)`: loops over the required list and collects what is not uploaded.
- `is_income_consistent(stated, documented)`: is what the borrower *said* they earn close (within 10%) to what the *documents* show?

### `app/sample_data.py`
The list of required documents (`REQUIRED_DOCUMENTS`) and 3 hand-written example people. Mostly historical now.

### `app/models.py`: the `Borrower` class
```python
@dataclass
class Borrower:
    borrower_id: str
    name: str
    ...
```
- `@dataclass` is a shortcut: Python writes the boring setup code for us, so `Borrower(borrower_id="B-1", name="Asha", ...)` just works.
- `__post_init__` runs **automatically right after** a Borrower is made. We use it as a bouncer: blank id, blank name or negative debt -> `raise InvalidBorrowerError(...)`. So a broken Borrower can never exist anywhere in the program.
- `InvalidBorrowerError` is our own named error, so other code can say "catch *this specific* problem".

### `app/loader.py`: the clerk
`load_borrowers()` does five things:
1. `Path(path).read_text()`: reads the file as text.
2. `json.loads(text)`: turns the JSON text into real Python lists and dicts.
3. Checks the top level is a list.
4. For each entry, `Borrower(**entry)` makes a Borrower. (`**entry` means "unpack this dict into the labelled slots": `{"name": "A"}` becomes `name="A"`.)
5. If anything is wrong, it raises `BorrowerDataError` with a message saying **which entry** and **why**.

`try/except` is how it catches Python's own errors (file missing, bad JSON, wrong field names) and replaces them with clear messages.

### `app/generate_data.py`: the fake-people factory
Makes the 120 fake borrowers in `data/borrowers.json`. It uses a random-number generator with a fixed **seed (42)**, which means "random-looking, but identical every time". Each person gets a "story": clean, high debt, missing documents, income mismatch, zero stated income, or messy (several problems). Run it again any time with `python -m app.generate_data`.

### `app/report.py`: the printed summary
Takes the borrowers from `sample_data.py` and prints one block per person. (Later we will point it at the 120 loaded borrowers.)

### `app/portfolio.py`: one person, then everyone
- `review_flags(borrower)` runs the three rules on ONE borrower and returns a list of problem texts, e.g. `["DTI needs review", "missing documents"]`. An empty list `[]` means no problems.
- `summarize(borrowers)` loops over a list of borrowers, calls `review_flags` for each, and adds 1 to the right counters in a dictionary. It returns that dictionary.
- `main()` loads the 120 people with the loader, summarizes, and prints the numbers. Run it with `python -m app.portfolio`.
- Two ideas to notice: an empty list counts as False in an `if` (so `if missing:` means "if anything is missing"), and `+= 1` means "add 1 to what is already there".

### `tests/` and `pytest.ini`
- A test is a function starting with `test_` containing an `assert` ("this must be true").
- `@pytest.mark.parametrize` runs the same test once per row of a table: one test function, hundreds of checks.
- `pytest.raises(SomeError)` means "this code **must** raise that error, or the test fails". We use it to prove bad data is rejected.
- `tmp_path` gives a throwaway folder so tests can create files without touching real data.
- `pytest.ini` just tells Pytest where the tests are and where to find `app`.


## Sprint 3: the web API (so other programs can talk to MortgageMate)

Until now you ran Python files by hand. An **API** lets any program (a website, a phone app,
later an AI agent) use MortgageMate over the network by sending **HTTP requests**.

**HTTP in 30 seconds.** A client sends a *request*: a **method** (GET = read, POST = create), a **path**
(`/borrowers/B-002`) and sometimes data. The server sends back a *response*: a **status code** and data.
Codes to know: `200` ok, `201` created, `400` bad request, `404` not found, `409` conflict (already exists),
`413` too big, `415` wrong file type, `422` your data is invalid.

```
client --request--> [FastAPI: main.py] --> checks data (schemas.py) --> uses store.py + rules --> response
```

| File | Plain meaning |
|------|---------------|
| `app/main.py` | The **endpoints**: each `@app.get(...)` / `@app.post(...)` function answers one kind of request. |
| `app/schemas.py` | **Pydantic** models: the exact shape of data in and out. Wrong shape -> automatic 422, before our code runs. |
| `app/store.py` | A dictionary pretending to be a database ("in memory": gone when the server stops). Sprint 4 replaces it with PostgreSQL. |
| `tests/test_api.py` | Sends fake requests with `TestClient` and checks the responses. |

**Endpoints**

| Request | What it does |
|---------|--------------|
| `GET /health` | "Are you alive?" -> `{"status":"ok"}` |
| `POST /borrowers` | Create a borrower (201, 409 if the id exists, 422 if invalid). |
| `GET /borrowers?limit=&offset=&needs_review=` | List with **paging** (pages of N) and an optional filter. |
| `GET /borrowers/{id}` | One borrower, or 404. |
| `POST /borrowers/{id}/documents` | Upload a PDF/PNG/JPEG + its type. |
| `GET /borrowers/{id}/documents` | List that borrower's files. |
| `GET /borrowers/{id}/review` | Run our rules: DTI, missing documents, flags. |
| `GET /summary` | Counts across everyone. |

**Why the upload has so many checks** (this is real security, good to mention in interviews):
1. Only PDF/PNG/JPEG content types (415 otherwise).
2. The first bytes of the file must really look like that type ("magic bytes"): a program renamed `.pdf` is refused, because a client can lie in the header.
3. Max 5 MB, read in a way that never loads a huge file fully (413).
4. Empty files refused (400).
5. The filename is cleaned: `../../etc/passwd` becomes `passwd`, so a name can never point outside a folder.

**`create_app()`** builds a brand-new app each time. Tests use an empty one so they never affect each other;
the real server uses `seed=True` so the 120 fake borrowers are there for demos.

**Try it yourself:**
```
python -m uvicorn app.main:app --reload
```
then open <http://127.0.0.1:8000/docs>: an interactive page with a button for every endpoint.

## Sprint 4: a real database (data survives restarts)

Before: borrowers lived in a Python dictionary, so everything vanished when the server stopped.
Now: they can live in a **database**, a program built to store data safely and let many requests use it at once.

**Words to know**

| Word | Plain meaning |
|------|---------------|
| **table** | A spreadsheet-like grid. One row per thing, one column per fact. We have `borrowers` and `documents`. |
| **primary key** | The unique number that identifies a row (`id`). |
| **foreign key** | A column that points at a row in another table. `documents.borrower_pk` points at `borrowers.id`, so a document can never belong to a borrower that does not exist. |
| **SQL** | The language databases understand (`SELECT`, `INSERT`...). We do not write it by hand. |
| **SQLAlchemy** | A Python library that writes the SQL for us, and works with SQLite *and* PostgreSQL. |
| **ORM** | "Object-relational mapper": a Python class (`BorrowerRow`) stands for a table, an object stands for a row. |
| **session** | One short conversation with the database. |
| **transaction** | A group of changes that all succeed or are all undone. Half-finished work is never saved. |
| **migration (Alembic)** | A numbered script that changes the database structure. Everyone who runs `alembic upgrade head` gets the identical tables. Like Git, but for the database structure. |
| **SQLite / PostgreSQL** | SQLite is a database inside one file (no server, perfect for development). PostgreSQL is a real server used in production. |

**New files**

| File | What it does |
|------|--------------|
| `app/orm.py` | Describes the two tables as Python classes. |
| `app/db.py` | Builds the connection ("engine") from the `DATABASE_URL` setting. |
| `app/sql_store.py` | `SqlBorrowerStore`: same methods as the in-memory store, but saves to the database. |
| `app/store.py` | Now holds the in-memory store (with a lock and copies, see below) and the shared error types. |
| `alembic/` | The migration scripts. `0001` creates both tables. |

**The key idea: two stores, same methods.** `main.py` only calls `store.add(...)`, `store.get(...)` and so on. It does not know whether a dictionary or a database answers. That is why switching to a database changed almost nothing in the API. `tests/test_store_contract.py` runs the SAME tests against both, so they are proven to behave alike. `tests/conftest.py` makes every API test run once per backend too.

**Problems the database solves (and the tests prove)**
1. *Restarts:* data is still there after the server stops and starts (`test_data_survives_a_restart`).
2. *Two requests at the same instant:* both could see "B-7 is free" and both insert it. The database itself refuses the second (a `UNIQUE` rule), so exactly one wins (`test_ten_simultaneous_creates...`). The in-memory store now uses a lock for the same reason.
3. *Lost updates:* two uploads at once could erase each other's document type. A concurrency test caught this on SQLite; fixed with a lock (PostgreSQL also uses a row lock).
4. *Half-saved data:* `add_many` is one transaction: if one borrower in a batch is a duplicate, none are saved.
5. *Structure drift:* `test_migration_matches_the_python_table_descriptions` fails if someone changes `orm.py` without writing a migration.

**Two honest trade-offs (good to mention in an interview)**
- Money is stored as `Float`. Production systems use an exact decimal type; we kept float so values match what the rules were written for.
- File contents are stored inside the database for now. Sprint 5 (OCR) may move them to disk or object storage.

**Using it**
```
$env:DATABASE_URL = "sqlite:///mortgagemate.db"     # PowerShell; omit this line to stay in memory
alembic upgrade head                                 # create the tables (once)
python -m uvicorn app.main:app --reload              # the 120 borrowers load on first start only
```
On GitHub, every push also starts a real PostgreSQL server and runs the migrations and all the tests against it.

## How to run things
```
python -m pytest -q            # run all tests
python -m app.report           # print the report
python -m app.generate_data    # regenerate the 120 borrowers
```
(Use `.venv\Scripts\python.exe` instead of `python` if Python can't find pytest.)

## The one mistake that teaches the most
Inside a class you write `self.monthly_debt_payments`, not `monthly_debt_payments`.
Without `self.` Python thinks you mean a loose variable that doesn't exist -> `NameError`.
