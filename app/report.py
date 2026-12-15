"""Print a review report for every synthetic borrower.

Run from the project folder:  python -m app.report
"""

from app.rules import (
    calculate_dti,
    find_missing_documents,
    is_income_consistent,
    needs_dti_review,
)
from app.sample_data import BORROWERS, REQUIRED_DOCUMENTS


def build_report_lines(borrower: dict) -> list[str]:
    """Turn one borrower's data into a few human-readable lines."""
    dti = calculate_dti(borrower["monthly_debt_payments"], borrower["documented_monthly_income"])
    missing = find_missing_documents(borrower["uploaded_documents"], REQUIRED_DOCUMENTS)
    consistent = is_income_consistent(
        borrower["stated_monthly_income"], borrower["documented_monthly_income"]
    )

    dti_text = "n/a" if dti is None else f"{dti:.1%}"  # :.1% shows 0.2471 as 24.7%
    missing_text = ", ".join(missing) if missing else "none"
    consistent_text = "TODO (exercise not done)" if consistent is None else str(consistent)

    flags = []
    if needs_dti_review(dti):
        flags.append("DTI needs review")
    if missing:
        flags.append("missing documents")
    if consistent is False:
        flags.append("income mismatch")

    status = "NEEDS HUMAN REVIEW: " + "; ".join(flags) if flags else "ready for underwriter"

    return [
        f"{borrower['borrower_id']}  {borrower['name']}",
        f"  DTI:               {dti_text}",
        f"  Missing documents: {missing_text}",
        f"  Income consistent: {consistent_text}",
        f"  Status:            {status}",
    ]


def main() -> None:
    print("MortgageMate AI: loan file check (synthetic data, no lending decisions)\n")
    for borrower in BORROWERS:
        for line in build_report_lines(borrower):
            print(line)
        print()


# This block runs only when the file is executed directly,
# not when another file imports it.
if __name__ == "__main__":
    main()
