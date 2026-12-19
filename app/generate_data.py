"""Make data/borrowers.json: 120 synthetic (fake) borrowers.

Run from the project folder:  python -m app.generate_data

Why a script instead of typing 120 people by hand? A script is fast, and
because we fix the random "seed" below, it makes the SAME 120 people every
time. Same data every run means tests and reports give the same answers.
"""

import json
import random
from pathlib import Path

from app.sample_data import REQUIRED_DOCUMENTS

SEED = 42          # the starting point of the random numbers; change it = different people
HOW_MANY = 120
OUTPUT = Path(__file__).resolve().parent.parent / "data" / "borrowers.json"

FIRST_NAMES = ["Asha", "Daniel", "Mei", "Tomas", "Priya", "Lucas", "Fatima", "Omar", "Sofia",
               "Kenji", "Amara", "Diego", "Hana", "Ivan", "Leila", "Marcus", "Nina", "Raj",
               "Elena", "Samuel"]
LAST_NAMES = ["Verma", "Ortiz", "Chen", "Novak", "Nair", "Silva", "Khan", "Haddad", "Rossi",
              "Tanaka", "Okafor", "Garcia", "Kim", "Petrov", "Rahimi", "Brown", "Larsen",
              "Patel", "Costa", "Reyes"]

# The first 5 borrowers are the hand-written ones from earlier, kept exactly as they were.
HAND_WRITTEN = [
    ("B-001", "Asha Verma", 8500.00, 8400.00, 2100.00, ["pay_stub", "bank_statement", "w2", "photo_id"]),
    ("B-002", "Daniel Ortiz", 6000.00, 4900.00, 2950.00, ["pay_stub", "photo_id"]),
    ("B-003", "Mei Chen", 0.00, 7200.00, 1800.00, ["pay_stub", "bank_statement", "w2"]),
    ("B-004", "Tomas Novak", 5200.00, 5300.00, 0.00, ["pay_stub", "bank_statement", "w2", "photo_id"]),
    ("B-005", "Priya Nair", 9800.00, 9000.00, 4400.00, []),
]


def make_borrower(number: int, rng: random.Random) -> dict:
    """Build one fake borrower. `rng` is our seeded random-number generator."""
    income = round(rng.uniform(2500, 15000), 2)

    # Each fake person gets ONE "story", picked by weighted chance.
    # Most files are clean; some have exactly one kind of problem; a few have several.
    story = rng.choices(
        ["clean", "high_debt", "missing_docs", "income_mismatch", "zero_stated_income", "messy"],
        weights=[50, 12, 14, 12, 4, 8],
    )[0]

    stated = income
    documented = income
    debt = round(income * rng.uniform(0.05, 0.38), 2)  # a healthy debt-to-income ratio
    uploaded = list(REQUIRED_DOCUMENTS)

    if story in ("high_debt", "messy"):
        debt = round(income * rng.uniform(0.45, 0.85), 2)
    if story in ("missing_docs", "messy"):
        how_many_missing = rng.randint(1, len(REQUIRED_DOCUMENTS))  # 1..4, so 4 = nothing uploaded
        for doc in rng.sample(REQUIRED_DOCUMENTS, how_many_missing):
            uploaded.remove(doc)
    if story in ("income_mismatch", "messy"):
        documented = round(income * rng.uniform(0.60, 0.85), 2)  # documents show much less
    if story == "zero_stated_income":
        stated = 0.0  # data-entry mistake
    if story == "clean":
        documented = round(income * rng.uniform(0.95, 1.05), 2)  # small normal differences

    rng.shuffle(uploaded)  # documents arrive in any order
    return {
        "borrower_id": f"B-{number:03d}",   # 7 -> "B-007"
        "name": f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}",
        "stated_monthly_income": stated,
        "documented_monthly_income": documented,
        "monthly_debt_payments": debt,
        "uploaded_documents": uploaded,
    }


def main() -> None:
    rng = random.Random(SEED)
    people = [
        {
            "borrower_id": b_id,
            "name": name,
            "stated_monthly_income": stated,
            "documented_monthly_income": documented,
            "monthly_debt_payments": debt,
            "uploaded_documents": docs,
        }
        for b_id, name, stated, documented, debt, docs in HAND_WRITTEN
    ]
    for number in range(len(HAND_WRITTEN) + 1, HOW_MANY + 1):
        people.append(make_borrower(number, rng))

    OUTPUT.write_text(json.dumps(people, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(people)} borrowers to {OUTPUT}")


if __name__ == "__main__":
    main()
