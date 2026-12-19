"""Deterministic business rules: plain Python, same input -> same output, always.

These functions never approve or deny a loan. They only produce facts and
flags that a human reviewer uses.
"""

# A "constant": a value that never changes while the program runs.
# Writing it in CAPITALS is a Python convention that says "don't modify me".
# 0.43 (43%) is a common review guideline; for this simulation it only means
# "show this file to a human first", not "deny".
DTI_REVIEW_THRESHOLD = 0.43


def calculate_dti(monthly_debt: float, monthly_income: float) -> float | None:
    """Return debt-to-income ratio (e.g. 0.25 means 25%), or None if income is 0 or less."""
    if monthly_income <= 0:
        return None  # dividing by zero would crash; "no answer" is more honest
    return monthly_debt / monthly_income


def needs_dti_review(dti: float | None) -> bool:
    """True if a human should look at this DTI: it's missing or above the threshold."""
    if dti is None:
        return True
    return dti > DTI_REVIEW_THRESHOLD


def find_missing_documents(uploaded: list[str], required: list[str]) -> list[str]:
    """Return the required document types that are not in `uploaded`, in required order."""
    missing = []
    for doc_type in required:
        if doc_type not in uploaded:
            missing.append(doc_type)
    return missing


def is_income_consistent(stated: float, documented: float, tolerance: float = 0.10) -> bool | None:
    """True if documented income is within `tolerance` (10% by default) of stated income.

    Examples:
        stated 8500, documented 8400 -> difference 100 is 1.2% of 8500 -> True
        stated 6000, documented 4900 -> difference 1100 is 18.3% of 6000 -> False
        stated 0, documented 7200 -> can't compare against 0 -> False

    YOUR EXERCISE (Sprint 1): replace `return None` with a real implementation.
    Hints:
      1. If stated is 0 or less, return False.
      2. The difference must be positive whichever number is bigger: look up abs().
      3. Compare difference / stated with tolerance.
    """
    if stated <= 0:
        return False
    difference=abs(stated-documented)
    return (difference/stated)<=tolerance
