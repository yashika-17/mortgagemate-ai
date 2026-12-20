"""Measure the policy search against an answer key (data/policy_questions.json).

    python -m app.eval_policy              # free, local: is the right section found?
    python -m app.eval_policy --ask-model  # also grades the model's answers (needs credentials, costs money)

The questions are split in two. Settings (like MIN_COVERAGE) may only be chosen by looking at the
"dev" half. The "test" half is the exam: questions the settings were not tuned on. Judging yourself on
the questions you practised with always looks better than reality.

  hit@k    the right section is among the first k results
  MRR      1 if the right section is first, 1/2 if second, 1/3 if third ... averaged
  answered   answerable questions we did not wrongly turn away
  refused    unanswerable questions we correctly said "not found" to
"""

import argparse
import json
import sys
from pathlib import Path

from app.policy_index import MIN_COVERAGE, PolicyIndex, default_index

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS_FILE = ROOT / "data" / "policy_questions.json"
REPORT_FILE = ROOT / "docs" / "EVALUATION_REPORT_POLICY.md"


def load_questions(split: str) -> list[dict]:
    rows = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    return [row for row in rows if row["split"] == split]


def score_search(index: PolicyIndex, questions: list[dict], mode: str) -> dict:
    ranks = []
    for row in questions:
        if row["section"]:
            found = [hit.chunk.section_id for hit in index.search(row["question"], limit=10, mode=mode)]
            ranks.append(found.index(row["section"]) + 1 if row["section"] in found else None)
    total = len(ranks)
    return {
        "questions": total,
        **{f"hit@{k}": sum(1 for r in ranks if r and r <= k) / total for k in (1, 3, 4)},
        "MRR": sum(1 / r for r in ranks if r) / total,
    }


def score_refusals(index: PolicyIndex, questions: list[dict], minimum: float = MIN_COVERAGE) -> dict:
    result = {"answerable": 0, "answered": 0, "unanswerable": 0, "refused": 0, "wrongly_refused": [], "wrongly_answered": []}
    for row in questions:
        accepted = index.is_answerable(index.search(row["question"]), minimum)
        if row["section"]:
            result["answerable"] += 1
            result["answered"] += accepted
            if not accepted:
                result["wrongly_refused"].append(row["question"])
        else:
            result["unanswerable"] += 1
            result["refused"] += not accepted
            if accepted:
                result["wrongly_answered"].append(row["question"])
    return result


def build_report(index: PolicyIndex) -> str:
    lines = [
        "# Policy search evaluation",
        "",
        "Made by `python -m app.eval_policy`. The policies are fictional, and the questions were written by the same",
        "author as the policies, so real users' wording will score lower than this.",
        f"Settings were chosen on the dev half only (coverage limit {MIN_COVERAGE}). **Judge by the test half.**",
        "",
        f"{len(index.chunks)} sections are searched.",
        "",
        "## Is the right section found?",
        "",
        "| Split | Search | Questions | 1st place | in first 3 | in first 4 | MRR |",
        "|---|---|--:|--:|--:|--:|--:|",
    ]
    for split in ("dev", "test"):
        for mode in ("keyword", "vector", "hybrid"):
            s = score_search(index, load_questions(split), mode)
            lines.append(
                f"| {split} | {mode} | {s['questions']} | {s['hit@1']:.0%} | {s['hit@3']:.0%} | {s['hit@4']:.0%} | {s['MRR']:.2f} |"
            )
    lines += ["", "## Does it know when not to answer?", ""]
    for split in ("dev", "test"):
        r = score_refusals(index, load_questions(split))
        lines.append(
            f"- **{split}**: answered {r['answered']} of {r['answerable']} answerable questions; "
            f"said \"not found\" to {r['refused']} of {r['unanswerable']} unanswerable ones."
        )
        lines += [f"  - wrongly turned away: {q}" for q in r["wrongly_refused"]]
        lines += [f"  - should have said not found: {q}" for q in r["wrongly_answered"]]
    return "\n".join(lines) + "\n"


def score_answers(index: PolicyIndex, questions: list[dict], llm) -> dict:
    """Grade full answers: did it cite the right section, and did it stay quiet when it should?"""
    from app.policy_qa import answer_question

    result = {"answerable": 0, "right_section_cited": 0, "unanswerable": 0, "declined": 0, "statuses": {}, "look_at": []}
    for row in questions:
        answer = answer_question(row["question"], index, llm)
        result["statuses"][answer.status] = result["statuses"].get(answer.status, 0) + 1
        if row["section"]:
            result["answerable"] += 1
            good = any(s.section_id == row["section"] for s in answer.statements)
            result["right_section_cited"] += good
        else:
            result["unanswerable"] += 1
            good = not answer.statements
            result["declined"] += good
        if not good or answer.status == "needs_review":
            result["look_at"].append((row["question"], answer.status, [s.text for s in answer.statements], answer.reasons))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure policy search (and optionally the model's answers).")
    parser.add_argument("--ask-model", action="store_true", help="also grade real model answers (costs money)")
    options = parser.parse_args(argv)

    index = default_index()
    report = build_report(index)
    REPORT_FILE.write_text(report, encoding="utf-8", newline="\n")
    print(report)

    if options.ask_model:
        from app.llm import llm_from_environment, load_llm_settings

        load_llm_settings()
        llm = llm_from_environment()
        if llm is None:
            print("The model is switched off. Set MORTGAGEMATE_LLM=on and provide credentials.")
            return 1
        print(json.dumps({"model": llm.model, "split": "test", **score_answers(index, load_questions("test"), llm)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
