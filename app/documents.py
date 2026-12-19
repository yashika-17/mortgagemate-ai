"""The document pipeline: bytes in, one analysis out.

    file bytes --> read text (extraction.py: PDF text, or OCR with picture cleaning)
               --> classify (classifier.py) --> checks --> a READABILITY verdict

Every document ends in exactly one of three states:

    OK            read cleanly, looks like what it was uploaded as. No person needed.
    NEEDS_REVIEW  read, but something is doubtful (blurry, low OCR confidence, wrong type, a page
                  cut off ...). A person should look. The reasons say what and how to fix it.
    UNREADABLE    nothing trustworthy could be read (blank, broken, locked, far too blurry or dark).
                  No text is kept, so nothing downstream can act on garbage.

The pipeline never rejects a document and never decides anything about a loan. It only
adds review reasons, and a person acts on them.
"""

import re
from dataclasses import dataclass, field

from app.classifier import UNKNOWN, classify_text
from app.extraction import OcrFunction, extract_text, tesseract_ocr

OK, NEEDS_REVIEW, UNREADABLE = "OK", "NEEDS_REVIEW", "UNREADABLE"

# Below this confidence a classification is "weak" and gets a review reason.
LOW_CONFIDENCE = 0.5

# The warning codes from extraction.py, and the plain-words reason each one turns into.
WARNING_REASONS = {
    "unreadable_file": "the file could not be opened (it may be damaged or not a real PDF, PNG or JPEG); please upload it again",
    "empty_file": "the file is empty; please upload it again",
    "encrypted_file": "the PDF is password protected; please upload an unlocked copy",
    "ocr_unavailable": "scanned page could not be read: OCR is not installed",
    "ocr_failed": "OCR failed on a scanned page; please upload a clearer copy",
    "page_unreadable": "a page could not be read",
    "page_limit_reached": "only the first pages were read",
}

# COMPLETENESS (scanned documents only). OCR can silently DROP a line (a glare patch, a cut-off edge, a
# shadow), and what is left is then read with high confidence. So for a scan of a known document type,
# the lines every such document has must be there, each with an amount. If one is missing, a person
# looks. Wording varies between employers and banks, so each line accepts several common labels.
# Text-layer PDFs are exact and are not checked.
REQUIRED_LINES = {
    "pay_stub": [
        ("gross pay", r"gross\s+(?:pay|earnings|wages)|total\s+earnings"),
        ("net pay", r"net\s+(?:pay|amount)|take[\s-]*home"),
    ],
    "bank_statement": [
        ("beginning balance", r"(?:beginning|opening|previous)\s+balance"),
        ("deposits", r"deposits"),
        ("withdrawals", r"withdrawals"),
        ("ending balance", r"(?:ending|closing|new)\s+balance"),
    ],
    "w2": [
        ("wages", r"wages"),
        ("federal income tax withheld", r"federal\s+income\s+tax"),
    ],
}


def missing_required_lines(doc_type: str, text: str) -> list[str]:
    """Names of the required lines that are not found (label followed, on the same line, by an amount)."""
    missing = []
    for name, label in REQUIRED_LINES.get(doc_type, []):
        if not re.search(rf"(?:{label})[^\n]{{0,60}}?\d[\d,]*\.\d\d", text, re.IGNORECASE):
            missing.append(name)
    return missing


# SPLIT AMOUNTS (scanned documents only). The classic OCR slip is a comma read as a full stop or a gap:
# "$8,400.00" comes out as "8.40 0.00". Two amounts side by side where the second is a single digit is
# the signature of it. (Ordinary columns of amounts do not look like this unless the second is under 10.)
SPLIT_AMOUNT = re.compile(r"(?<![\d,.])\d{1,3}\.\d{2}\s+\d\.\d{2}(?![\d,])")

# Warnings that mean "the FILE itself is no good", as opposed to "we could not read it here".
FILE_DEFECTS = {"unreadable_file", "empty_file", "encrypted_file"}


@dataclass
class DocumentAnalysis:
    extracted_text: str = ""
    extraction_method: str = "none"
    page_count: int = 0
    predicted_type: str = UNKNOWN
    confidence: float = 0.0
    needs_review: bool = False
    review_reasons: list[str] = field(default_factory=list)
    readability: str = OK
    # What was measured and noticed, for reports and for a person deciding what to do:
    # {"ocr_confidence": 93.1, "pages": [...quality numbers...], "issues": [{code, severity, message}]}
    quality: dict = field(default_factory=dict)


def analyze_document(
    content: bytes, content_type: str, declared_type: str, ocr: OcrFunction = tesseract_ocr
) -> DocumentAnalysis:
    """Extract, classify and check one uploaded file against what the uploader said it was."""
    extraction = extract_text(content, content_type, ocr)
    has_text = bool(extraction.text.strip())

    # Plain-words reasons, worst problems first. "info" issues (e.g. "page was straightened") are
    # kept in `quality` for the record but do not call for a human.
    reasons = [issue.message for issue in extraction.issues if issue.severity in ("fatal", "major")]
    reasons += [WARNING_REASONS.get(code, code) for code in extraction.warnings]

    if not has_text:
        classification = classify_text("")
        if not reasons:  # nothing explains it, so the file simply has no text
            reasons.append("no text found in the file")
    else:
        classification = classify_text(extraction.text)
        if classification.label == UNKNOWN:
            reasons.append("document type could not be determined from its text")
        elif classification.label != declared_type:
            reasons.append(f"uploaded as {declared_type} but the text looks like {classification.label}")
        elif classification.confidence < LOW_CONFIDENCE:
            reasons.append("document type matches but the evidence is weak")
        elif extraction.method in ("ocr", "mixed"):
            if SPLIT_AMOUNT.search(extraction.text):
                reasons.append("an amount looks split or misread (a comma may have been read as a gap); please check the numbers against the original")
            for name in missing_required_lines(declared_type, extraction.text):
                reasons.append(f"the scan looks incomplete: no '{name}' line with an amount was found (part of the page may be cut off, faded or misread); please check the original")

    # The verdict.
    if not has_text:
        # An OCR program that is simply not installed is OUR limitation, not a defect of the file.
        only_ocr_missing = set(extraction.warnings) == {"ocr_unavailable"} and not any(i.severity == "fatal" for i in extraction.issues)
        readability = NEEDS_REVIEW if only_ocr_missing else UNREADABLE
    else:
        readability = NEEDS_REVIEW if reasons else OK

    quality = {
        "ocr_confidence": None if extraction.ocr_confidence is None else round(extraction.ocr_confidence, 1),
        "pages": extraction.quality,
        "issues": [{"code": i.code, "severity": i.severity, "message": i.message} for i in extraction.issues],
        "warnings": list(extraction.warnings),
    }

    return DocumentAnalysis(
        extracted_text=extraction.text,
        extraction_method=extraction.method,
        page_count=extraction.pages,
        predicted_type=classification.label,
        confidence=classification.confidence,
        needs_review=readability != OK,
        review_reasons=reasons,
        readability=readability,
        quality=quality,
    )
