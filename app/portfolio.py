"""Look at ONE borrower (review_flags) and at ALL borrowers together (summarize).

Flow of this file, in one line:
    loader gives us Borrower objects -> review_flags checks one -> summarize counts all.

Run it to see the summary for the 120 fake borrowers:
    python -m app.portfolio
"""

from app.loader import load_borrowers
from app.models import Borrower
from app.rules import (
    calculate_dti,
    find_missing_documents,
    is_income_consistent,
    needs_dti_review,
)
from app.sample_data import REQUIRED_DOCUMENTS

# The three possible problems. We store each text ONCE here and reuse it below,
# so we can never mistype one of them in one place and not another.
FLAG_DTI = "DTI needs review"
FLAG_DOCS = "missing documents"
FLAG_INCOME = "income mismatch"


def review_flags(borrower: Borrower) -> list[str]:
    """Check ONE borrower with our rules. Return the list of problems found.

    An empty list [] means "no problems found". Note the word "flags": we only
    point at things a human should look at. We never approve or deny a loan.
    """
    # Rule 1: debt-to-income ratio. We use DOCUMENTED income (what the pay stub
    # proves), not stated income (what the borrower claims).
    dti = calculate_dti(borrower.monthly_debt_payments, borrower.documented_monthly_income)

    # Rule 2: which required documents have not been uploaded?
    missing = find_missing_documents(borrower.uploaded_documents, REQUIRED_DOCUMENTS)

    # Start with an empty list and add a text for each problem we find.
    flags = []

    if needs_dti_review(dti):
        flags.append(FLAG_DTI)  # .append(x) puts x at the end of the list

    # An empty list counts as False in an `if`; a list with items counts as True.
    # So this reads: "if there is anything in the missing list".
    if missing:
        flags.append(FLAG_DOCS)

    # is_income_consistent returns True or False (never None any more).
    # `not` flips it: we flag when the incomes are NOT consistent.
    if not is_income_consistent(borrower.stated_monthly_income, borrower.documented_monthly_income):
        flags.append(FLAG_INCOME)

    return flags


def summarize(borrowers: list[Borrower]) -> dict:
    """Check EVERY borrower and count how many have each kind of problem."""
    # A dictionary of counters. Each starts at 0 and goes up as we find things.
    counts = {
        "total": 0,              # how many borrowers we looked at
        "ready": 0,              # no flags at all
        "needs_review": 0,       # at least one flag
        "high_dti": 0,           # has the DTI flag
        "missing_documents": 0,  # has the documents flag
        "income_mismatch": 0,    # has the income flag
    }

    # The loop runs the indented block once for each borrower in the list.
    for borrower in borrowers:
        flags = review_flags(borrower)  # reuse the function above for this one person

        counts["total"] += 1  # `+= 1` means "add 1 to what is already there"

        # A borrower is in exactly ONE of these two groups.
        if flags:
            counts["needs_review"] += 1
        else:
            counts["ready"] += 1

        # A borrower can be in SEVERAL of these (someone can have all three problems),
        # so these are separate `if`s, not if/elif.
        # `x in flags` is True when the text x is somewhere in the list.
        if FLAG_DTI in flags:
            counts["high_dti"] += 1
        if FLAG_DOCS in flags:
            counts["missing_documents"] += 1
        if FLAG_INCOME in flags:
            counts["income_mismatch"] += 1

    return counts


def main() -> None:
    borrowers = load_borrowers()  # reads data/borrowers.json -> 120 Borrower objects
    result = summarize(borrowers)

    print(f"Checked {result['total']} synthetic borrowers (no lending decisions made)\n")
    print(f"  Ready for underwriter : {result['ready']}")
    print(f"  Need human review     : {result['needs_review']}")
    print("  Of those, flagged for:")
    print(f"    DTI above threshold : {result['high_dti']}")
    print(f"    Missing documents   : {result['missing_documents']}")
    print(f"    Income mismatch     : {result['income_mismatch']}")
    print("  (one person can be in several groups, so these add up to more than the review total)")

    # Show a few concrete examples so the numbers feel real.
    print("\nFirst 8 borrowers:")
    for borrower in borrowers[:8]:  # [:8] means "just the first 8"
        flags = review_flags(borrower)
        status = ", ".join(flags) if flags else "ready"  # join glues list items into one text
        print(f"  {borrower.borrower_id}  {borrower.name:<16} {status}")


# Runs main() only when you start this file directly, not when another file imports it.
if __name__ == "__main__":
    main()
