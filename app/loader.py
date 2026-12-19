"""Load borrowers from a JSON file into validated Borrower objects.

JSON is the text format most APIs and files use. Python's `json` module turns
it into lists and dicts, and we turn each dict into a Borrower.
"""

import json
from pathlib import Path

from app.models import Borrower, InvalidBorrowerError

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "borrowers.json"


class BorrowerDataError(Exception):
    """Raised when the borrower file is missing, unreadable or malformed."""


def load_borrowers(path: Path | str = DEFAULT_PATH) -> list[Borrower]:
    """Read `path` and return one Borrower per entry. Fail loudly and clearly."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise BorrowerDataError(f"file not found: {path}") from None

    try:
        entries = json.loads(text)
    except json.JSONDecodeError as error:
        raise BorrowerDataError(f"{path} is not valid JSON: {error}") from error

    if not isinstance(entries, list):
        raise BorrowerDataError(f"{path}: expected a list of borrowers at the top level")

    borrowers = []
    seen_ids = set()  # a set remembers what we have seen and answers "seen this before?" instantly
    for position, entry in enumerate(entries, start=1):
        try:
            borrowers.append(Borrower(**entry))
        except TypeError as error:  # missing or unexpected field names
            raise BorrowerDataError(f"entry {position}: {error}") from error
        except InvalidBorrowerError as error:  # impossible values
            raise BorrowerDataError(f"entry {position}: {error}") from error

        if borrowers[-1].borrower_id in seen_ids:
            raise BorrowerDataError(f"entry {position}: duplicate borrower_id {borrowers[-1].borrower_id}")
        seen_ids.add(borrowers[-1].borrower_id)
    return borrowers
