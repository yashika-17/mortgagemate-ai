"""The Borrower class: one validated loan applicant.

A class bundles data (fields) with the functions that work on it (methods).
Compared with the plain dictionaries from Sprint 1, a class can refuse
bad data at the moment the object is created.
"""

import math
import re
from dataclasses import dataclass, field

# A deliberately plain shape: something@something.something, no spaces, no line breaks.
# (Line breaks matter: an address containing "\r\n" could inject extra e-mail headers.)
EMAIL_SHAPE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$")
MAX_EMAIL_LENGTH = 254


def is_valid_email(address: str) -> bool:
    return isinstance(address, str) and len(address) <= MAX_EMAIL_LENGTH and EMAIL_SHAPE.fullmatch(address) is not None


# The three money fields, so we can check them all with one loop.
MONEY_FIELDS = ("stated_monthly_income", "documented_monthly_income", "monthly_debt_payments")


class InvalidBorrowerError(ValueError):
    """Raised when borrower data is impossible (e.g. a blank id or negative debt).

    We make our own exception type so callers can catch exactly this problem
    and nothing else. It inherits from ValueError, Python's "bad value" error.
    """


# @dataclass writes __init__ for us: Borrower("B-1", "Asha", ...) just works,
# and printing a Borrower shows all its fields.
@dataclass
class Borrower:
    borrower_id: str
    name: str
    stated_monthly_income: float
    documented_monthly_income: float
    monthly_debt_payments: float
    uploaded_documents: list[str] = field(default_factory=list)
    email: str = ""  # Sprint 9: where approved messages go. "" = unknown, so nothing can be sent.
    owner_id: str = ""  # Sprint 12: the user who created this file. "" = shared sample data (staff only).

    # __post_init__ runs automatically right after the object is created.
    # Raising an exception here means an invalid Borrower can never exist.
    def __post_init__(self) -> None:
        # Step 1: are the values the right KIND of thing? (Do this first, because
        # comparing a text to a number later would crash with a confusing error.)
        if not isinstance(self.borrower_id, str) or not self.borrower_id.strip():
            raise InvalidBorrowerError("borrower_id must be non-blank text")
        if not isinstance(self.name, str) or not self.name.strip():
            raise InvalidBorrowerError(f"{self.borrower_id}: name must be non-blank text")

        for field_name in MONEY_FIELDS:
            value = getattr(self, field_name)  # getattr(obj, "x") is the same as obj.x
            # bool is secretly a number in Python (True == 1), so we exclude it by hand.
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise InvalidBorrowerError(f"{self.borrower_id}: {field_name} must be a number")
            # NaN ("not a number") and infinity are numbers to Python, but never real money.
            if math.isnan(value) or math.isinf(value):
                raise InvalidBorrowerError(f"{self.borrower_id}: {field_name} must be a finite number")

        if not isinstance(self.uploaded_documents, list) or not all(
            isinstance(doc, str) for doc in self.uploaded_documents
        ):
            raise InvalidBorrowerError(f"{self.borrower_id}: uploaded_documents must be a list of text")

        if self.email != "" and not is_valid_email(self.email):
            raise InvalidBorrowerError(f"{self.borrower_id}: email is not a valid address")

        # Step 2: are the values SENSIBLE? (Your negative-debt rule from the exercise.)
        # Income is not checked here on purpose: a stated income of 0 is a real
        # data-entry case the rules in rules.py must flag, not crash on.
        if self.monthly_debt_payments < 0:
            raise InvalidBorrowerError(f"{self.borrower_id}: debt payments cannot be negative")
