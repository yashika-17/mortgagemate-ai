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
