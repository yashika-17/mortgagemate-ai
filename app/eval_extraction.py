"""Grade an extraction model against the answer key (EXPECTED_FIELDS in sample_documents.py).

"Does it work?" is not an opinion question for an LLM feature; it is a measurement. Before you change
the model, the prompt or the effort level, run this and compare the numbers:

    python -m app.eval_extraction

It needs real model credentials (MORTGAGEMATE_LLM=on plus ANTHROPIC_API_KEY, or a sign-in made with `ant auth login`)
and makes one model call per document type, so it costs a few cents. It reads the sample PDFs
straight from text (no OCR involved), so it measures only the LLM step.

Two numbers per document type:
  accuracy  fields whose TRUSTED value equals the answer key (None must stay None)
  clean     whether our checks passed it with no review reasons
A good result is high accuracy AND clean. Wrong-but-flagged is acceptable (a human catches it);
wrong-and-trusted is the dangerous case, so it is counted separately as "trusted_wrong".
"""

import sys

from app.extraction import extract_text
from app.field_extraction import SPECS, extract_fields
from app.llm import llm_from_environment
from app.sample_documents import EXPECTED_FIELDS, make_pdf


def same(actual, expected) -> bool:
    if expected is None or actual is None:
        return expected is actual
    if isinstance(expected, str):
        return str(actual).strip().lower() == expected.strip().lower()
    return abs(float(actual) - float(expected)) < 0.005


def score(llm) -> dict:
    """Run every sample document through the extractor; return per-type counts."""
    report = {}
    for doc_type in SPECS:
        text = extract_text(make_pdf(doc_type), "application/pdf").text
        result = extract_fields(text, doc_type, llm)
        expected = {name: value for name, (value, _quote) in EXPECTED_FIELDS[doc_type].items()}
        correct = trusted_wrong = 0
        for name, want in expected.items():
            got = result.fields[name].value if name in result.fields else None
            if same(got, want):
                correct += 1
            elif got is not None:
                trusted_wrong += 1
        report[doc_type] = {
            "fields": len(expected),
            "correct": correct,
            "trusted_wrong": trusted_wrong,
            "clean": result.status == "ok",
            "status": result.status,
            "reasons": result.reasons,
        }
    return report


def main() -> int:
    llm = llm_from_environment()
    if llm is None:
        print("No model credentials found. Set MORTGAGEMATE_LLM=on and provide credentials (ANTHROPIC_API_KEY, or `ant auth login`).")
        return 1
    print(f"model: {llm.model}")
    report = score(llm)
    for doc_type, row in report.items():
        print(f"{doc_type:15} accuracy {row['correct']}/{row['fields']}  trusted_wrong {row['trusted_wrong']}  status {row['status']}")
        for reason in row["reasons"]:
            print(f"    - {reason}")
    return 0 if all(r["trusted_wrong"] == 0 for r in report.values()) else 2


if __name__ == "__main__":
    sys.exit(main())
