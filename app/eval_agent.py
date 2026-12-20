"""How often can the agent use the AI's wording, and how often does it fall back to our own?

    python -m app.eval_agent

Needs the AI switched on (see .env.example). It runs the agent on made-up borrowers, one for each
different combination of problems found in our 120 fake files, and makes 1 or 2 model calls per borrower.
Nothing is saved or sent. Every message is printed, because the checks prove that a message follows the
rules, not that it reads well: that part is for a person to judge.
"""

import sys
from datetime import date

from app.agent import build_agent, run_agent
from app.gaps import find_gaps
from app.llm import llm_from_environment, load_llm_settings
from app.loader import load_borrowers
from app.policy_index import default_index
from app.store import InMemoryBorrowerStore


def different_cases(borrowers: list) -> list:
    """The first borrower for each distinct set of requests."""
    cases = {}
    for borrower in borrowers:
        gaps, _ = find_gaps(borrower, [], date.today())
        if gaps:
            cases.setdefault(tuple(gap.code for gap in gaps), borrower)
    return list(cases.values())


def score(llm, borrowers: list) -> dict:
    store = InMemoryBorrowerStore()
    store.add_many(borrowers)
    agent = build_agent(store, default_index(), llm)
    counts = {"cases": len(borrowers), "first_try": 0, "second_try": 0, "fixed_wording": 0}
    for borrower in borrowers:
        result = run_agent(agent, borrower.borrower_id)
        if result.draft.written_by == "template":
            counts["fixed_wording"] += 1
        elif any("attempt 2" in step for step in result.steps):
            counts["second_try"] += 1
        else:
            counts["first_try"] += 1
        print(f"\n=== {[gap.code for gap in result.gaps]}")
        print("\n".join(f"  . {step}" for step in result.steps if step.startswith(("checks", "used"))))
        print(result.draft.body)
    return counts


def main() -> int:
    load_llm_settings()
    llm = llm_from_environment()
    if llm is None:
        print("The model is off. Set MORTGAGEMATE_LLM=on and provide credentials (see .env.example).")
        return 1
    counts = score(llm, different_cases(load_borrowers()))
    print(f"\nmodel {llm.model}: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
