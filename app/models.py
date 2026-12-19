"""The Borrower class: one validated loan applicant.

A class bundles data (fields) with the functions that work on it (methods).
Compared with the plain dictionaries from Sprint 1, a class can refuse
bad data at the moment the object is created.
"""

from dataclasses import dataclass, field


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

    # __post_init__ runs automatically right after the object is created.
    # Raising an exception here means an invalid Borrower can never exist.
    def __post_init__(self) -> None:
        if not self.borrower_id.strip():
            raise InvalidBorrowerError("borrower_id must not be blank")
        if not self.name.strip():
            raise InvalidBorrowerError(f"{self.borrower_id}: name must not be blank")
        if self.monthly_debt_payments<0:
            raise InvalidBorrowerError(f"{self.borrower_id}: debt payments cannot be negative")
        # YOUR EXERCISE (Sprint 2): reject negative debt payments.
        # 1. Write an `if` that checks monthly_debt_payments is less than 0.
        # 2. Inside it: raise InvalidBorrowerError(f"{self.borrower_id}: ...message...")
        # Model it on the two checks above.
