"""Measure how well the document pipeline copes with damaged files, and write a report.

Run it:

    python -m app.eval_pipeline                       # synthetic damaged documents -> docs/EVALUATION_REPORT_SYNTHETIC.*
    python -m app.eval_pipeline --folder data/real    # your own local documents  -> data/real/reports/ (git-ignored)

THE ONE NUMBER THAT MATTERS: "confident but wrong".
Every document ends as OK, NEEDS_REVIEW or UNREADABLE. The pipeline is allowed to be unsure; it is NOT
allowed to say "OK" about a document it got wrong. For the synthetic documents we know the truth, so
we can check, with no AI involved:

    * the text of an OK document still contains every key amount of the original, and
    * contains no amount that was NOT in the original (a misread digit would invent one), and
    * the document type found is the real type (when the file really is that type).

An OK document that fails any of these is "confident but wrong". The goal is exactly zero.

Outcomes per case:
    correct          OK, and everything checks out
    flagged          NEEDS_REVIEW (a person is asked to look; this is the safe answer for damaged files)
    unreadable       UNREADABLE (nothing trustworthy could be read; a plain reason is given)
    confident_wrong  OK but wrong (must be zero)
"""

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from app import degrade
from app.documents import NEEDS_REVIEW, OK, UNREADABLE, analyze_document
from app.extraction import OcrFunction, _find_tesseract, tesseract_ocr
from app.sample_documents import CONTENT, make_page_image

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "docs"
SYNTHETIC_REPORT = "EVALUATION_REPORT_SYNTHETIC"
REAL_DIR = ROOT / "data" / "real"
DOC_TYPES = ("pay_stub", "bank_statement")  # the types used for damage tests (W-2 / ID behave the same)

AMOUNT = re.compile(r"\d{1,3}(?:,\d{3})+\.\d{2}|\d+\.\d{2}")


def tesseract_available() -> bool:
    return _find_tesseract() is not None


def true_amounts(doc_type: str) -> set[str]:
    """Every money amount that really appears on the original sample document."""
    return set(AMOUNT.findall("\n".join(CONTENT[doc_type])))


@dataclass(frozen=True)
class Case:
    name: str
    doc_type: str            # what the document really is
    declared_type: str       # what the uploader claimed
    group: str               # clean / mild / moderate / severe / turned / broken / wrong_type
    kind: str                # the damage ("blur", "rotation", ...)
    content: bytes = field(repr=False, default=b"")
    content_type: str = "image/png"
    expect: str = "readable"  # "readable" or "must_flag"


@dataclass
class CaseResult:
    name: str
    group: str
    kind: str
    doc_type: str
    outcome: str              # correct / flagged / unreadable / confident_wrong
    readability: str
    predicted_type: str
    reasons: list[str]
    problems: list[str]       # why it counts as confident_wrong (empty otherwise)
    ocr_confidence: float | None = None
    text_kept: bool = False   # did the pipeline keep any text for this document?


# --------------------------------------------------------------------------- building the cases
def build_cases(doc_types=DOC_TYPES) -> list[Case]:
    cases: list[Case] = []
    for doc_type in doc_types:
        data, content_type = degrade.encode(make_page_image(doc_type).convert("RGB"))
        cases.append(Case(f"{doc_type}/clean", doc_type, doc_type, "clean", "clean", data, content_type))
        for kind in degrade.DAMAGE_KINDS:
            for level, label in degrade.SEVERITIES.items():
                data, content_type = degrade.damaged_document(doc_type, kind, level)
                cases.append(Case(f"{doc_type}/{kind}/{label}", doc_type, doc_type, label, kind, data, content_type,
                                  expect="readable" if level == 1 else "either"))
        for degrees in (90, 180, 270):
            data, content_type = degrade.turned_document(doc_type, degrees)
            cases.append(Case(f"{doc_type}/turned-{degrees}", doc_type, doc_type, "turned", f"turned_{degrees}", data, content_type))
            data, content_type = degrade.turned_document(doc_type, degrees, via_exif=True)
            cases.append(Case(f"{doc_type}/exif-{degrees}", doc_type, doc_type, "turned", f"exif_{degrees}", data, content_type))
        for name, (data, content_type, expect) in degrade.broken_files(doc_type).items():
            cases.append(Case(f"{doc_type}/broken/{name}", doc_type, doc_type, "broken", name, data, content_type, expect=expect))
    # Wrong document type: a perfectly good pay stub uploaded as a bank statement, and vice versa.
    from app.sample_documents import make_png

    for real, claimed in (("pay_stub", "bank_statement"), ("bank_statement", "pay_stub"), ("w2", "pay_stub")):
        cases.append(Case(f"{real}/uploaded-as-{claimed}", real, claimed, "wrong_type", "wrong_type", make_png(real), "image/png", expect="must_flag"))
    return cases


# --------------------------------------------------------------------------- judging one case
def judge_case(case: Case, ocr: OcrFunction = tesseract_ocr) -> CaseResult:
    analysis = analyze_document(case.content, case.content_type, case.declared_type, ocr)
    problems: list[str] = []

    if analysis.readability == OK:
        # The pipeline claims this document is fine. Check the claim against the truth.
        if case.declared_type != case.doc_type:
            problems.append(f"uploaded as {case.declared_type} but really {case.doc_type}, and this was not noticed")
        if case.expect == "must_flag":
            problems.append("a broken or mismatched file was accepted as OK")
        if analysis.predicted_type != case.doc_type:
            problems.append(f"type read as {analysis.predicted_type}, really {case.doc_type}")
        if case.doc_type in CONTENT and case.expect != "must_flag":
            found = set(AMOUNT.findall(analysis.extracted_text))
            truth = true_amounts(case.doc_type)
            missing = sorted(truth - found)
            invented = sorted(found - truth)
            if missing:
                problems.append("amounts missing from the text: " + ", ".join(missing))
            if invented:
                problems.append("amounts in the text that are not in the original: " + ", ".join(invented))

    if analysis.readability == OK:
        outcome = "confident_wrong" if problems else "correct"
    elif analysis.readability == UNREADABLE:
        outcome = "unreadable"
    else:
        outcome = "flagged"
    return CaseResult(
        name=case.name, group=case.group, kind=case.kind, doc_type=case.doc_type, outcome=outcome,
        readability=analysis.readability, predicted_type=analysis.predicted_type,
        reasons=list(analysis.review_reasons), problems=problems,
        ocr_confidence=analysis.quality.get("ocr_confidence"),
        text_kept=bool(analysis.extracted_text.strip()),
    )


def run_cases(cases: list[Case], ocr: OcrFunction = tesseract_ocr, workers: int = 4) -> list[CaseResult]:
    """Judge many cases at once. Tesseract is told to use ONE thread per run so several runs share the CPU."""
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(lambda case: judge_case(case, ocr), cases))


# --------------------------------------------------------------------------- summary and report
GROUP_ORDER = ["clean", "mild", "moderate", "severe", "turned", "broken", "wrong_type"]
GROUP_TITLES = {
    "clean": "Undamaged", "mild": "Mild damage", "moderate": "Moderate damage", "severe": "Severe damage",
    "turned": "Turned pages (90/180/270 degrees, and EXIF rotation)", "broken": "Broken files",
    "wrong_type": "Wrong document type",
}
OUTCOMES = ["correct", "flagged", "unreadable", "confident_wrong"]


def summarise(results: list[CaseResult]) -> dict:
    by_group: dict[str, Counter] = {}
    for result in results:
        by_group.setdefault(result.group, Counter())[result.outcome] += 1
    totals = Counter(result.outcome for result in results)
    return {
        "total": len(results),
        "totals": {name: totals.get(name, 0) for name in OUTCOMES},
        "by_group": {group: {name: by_group[group].get(name, 0) for name in OUTCOMES} for group in GROUP_ORDER if group in by_group},
        "confident_wrong_cases": [
            {"name": r.name, "problems": r.problems} for r in results if r.outcome == "confident_wrong"
        ],
    }


def render_markdown(summary: dict, results: list[CaseResult], title: str, note: str) -> str:
    totals = summary["totals"]
    lines = [f"# {title}", "", note, "", f"Generated {date.today().isoformat()}. {summary['total']} documents.", ""]
    lines += ["## Overall", "", "| Correct | Flagged for review | Unreadable | Confident but wrong |", "|---:|---:|---:|---:|",
              f"| {totals['correct']} | {totals['flagged']} | {totals['unreadable']} | **{totals['confident_wrong']}** |", ""]
    lines += ["## By kind of damage", "", "| Group | Documents | Correct | Flagged | Unreadable | Confident but wrong |", "|---|---:|---:|---:|---:|---:|"]
    for group, counts in summary["by_group"].items():
        lines.append(f"| {GROUP_TITLES[group]} | {sum(counts.values())} | {counts['correct']} | {counts['flagged']} | {counts['unreadable']} | {counts['confident_wrong']} |")
    lines.append("")
    if summary["confident_wrong_cases"]:
        lines += ["## Confident but wrong (must be empty)", ""]
        lines += [f"- `{c['name']}`: {'; '.join(c['problems'])}" for c in summary["confident_wrong_cases"]]
        lines.append("")
    lines += ["## Every case", "", "| Case | Result | Verdict | First reason |", "|---|---|---|---|"]
    for r in results:
        reason = (r.reasons[0] if r.reasons else "").replace("|", "/")
        lines.append(f"| `{r.name}` | {r.outcome} | {r.readability} | {reason} |")
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- real documents (your own folder)
def anonymous_id(path: Path) -> str:
    """A short fingerprint of the file name: reports never print real file names."""
    return "doc-" + hashlib.sha256(path.name.encode()).hexdigest()[:8]


def run_folder(folder: Path, ocr: OcrFunction = tesseract_ocr) -> list[dict]:
    """Run the pipeline over your own files. There is no answer key, so we cannot count 'wrong';
    we report what the pipeline decided and why, with hashed ids instead of file names."""
    kinds = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
    rows = []
    for path in sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in kinds and "reports" not in p.parts):
        analysis = analyze_document(path.read_bytes(), kinds[path.suffix.lower()], "unknown", ocr)
        rows.append({
            "id": anonymous_id(path),
            "readability": analysis.readability,
            "predicted_type": analysis.predicted_type,
            "ocr_confidence": analysis.quality.get("ocr_confidence"),
            "reasons": [r for r in analysis.review_reasons if not r.startswith("uploaded as unknown")],
        })
    return rows


def render_folder_markdown(rows: list[dict]) -> str:
    counts = Counter(row["readability"] for row in rows)
    lines = ["# Report for local documents", "",
             "File names are replaced by short ids. This report stays on your computer (git-ignored).", "",
             f"{len(rows)} documents: {counts[OK]} OK, {counts[NEEDS_REVIEW]} needs review, {counts[UNREADABLE]} unreadable.", "",
             "| Id | Verdict | Looks like | OCR confidence | Reasons |", "|---|---|---|---|---|"]
    for row in rows:
        lines.append(f"| {row['id']} | {row['readability']} | {row['predicted_type']} | {row['ocr_confidence'] or ''} | {'; '.join(row['reasons']).replace('|', '/')} |")
    lines.append("")
    lines.append("There is no answer key for real documents, so 'confident but wrong' cannot be counted here: check the OK ones yourself.")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate the document pipeline and write a report.")
    parser.add_argument("--folder", type=Path, help="evaluate your own documents in this folder (report goes inside it, git-ignored)")
    parser.add_argument("--out", type=Path, help="where to write the synthetic report (default: docs/)")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args(argv)

    if not tesseract_available():
        print("Tesseract is not installed, so the scanned-document evaluation cannot run. See README (OCR).", file=sys.stderr)
        return 2

    if args.folder:
        rows = run_folder(args.folder)
        out = args.folder / "reports"
        out.mkdir(parents=True, exist_ok=True)
        (out / "report.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
        (out / "report.md").write_text(render_folder_markdown(rows), encoding="utf-8")
        print(f"{len(rows)} documents -> {out}")
        return 0

    results = run_cases(build_cases(), workers=args.workers)
    summary = summarise(results)
    out = args.out or DOCS_DIR
    out.mkdir(parents=True, exist_ok=True)
    note = ("All documents here are SYNTHETIC (fake people, fake numbers) and were damaged by `app/degrade.py` with a fixed seed. "
            "Real photographs will behave differently: see the known limitations in the README.")
    (out / f"{SYNTHETIC_REPORT}.md").write_text(render_markdown(summary, results, "Synthetic robustness report", note), encoding="utf-8")
    (out / f"{SYNTHETIC_REPORT}.json").write_text(json.dumps({"summary": summary, "cases": [asdict(r) for r in results]}, indent=2), encoding="utf-8")
    print(json.dumps(summary["totals"]), "total", summary["total"])
    return 1 if summary["totals"]["confident_wrong"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
