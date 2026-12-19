"""The document pipeline: bytes in, one analysis out.

    file bytes --> extract text (extraction.py) --> classify (classifier.py) --> checks

The result says what we found and, just as important, WHETHER A HUMAN SHOULD LOOK.
The pipeline never rejects a document and never decides anything about a loan. It only
adds review reasons, and a person acts on them.
"""

from dataclasses import dataclass, field

from app.classifier import UNKNOWN, classify_text
from app.extraction import OcrFunction, extract_text, tesseract_ocr

# Below this confidence a classification is "weak" and gets a review reason.
LOW_CONFIDENCE = 0.5

# The warning codes from extraction.py, and the review reason each one turns into.
WARNING_REASONS = {
    "unreadable_file": "file could not be opened as a PDF",
    "encrypted_file": "PDF is password protected",
    "ocr_unavailable": "scanned page could not be read: OCR is not installed",
    "ocr_failed": "OCR failed on a scanned page",
    "page_unreadable": "a page could not be read",
    "page_limit_reached": "only the first pages were read",
}


@dataclass
class DocumentAnalysis:
    extracted_text: str = ""
    extraction_method: str = "none"
    page_count: int = 0
    predicted_type: str = UNKNOWN
    confidence: float = 0.0
    needs_review: bool = False
    review_reasons: list[str] = field(default_factory=list)


def analyze_document(
    content: bytes, content_type: str, declared_type: str, ocr: OcrFunction = tesseract_ocr
) -> DocumentAnalysis:
    """Extract, classify and check one uploaded file against what the uploader said it was."""
    extraction = extract_text(content, content_type, ocr)
    reasons = [WARNING_REASONS.get(code, code) for code in extraction.warnings]

    if not extraction.text.strip():
        classification = classify_text("")
        if not reasons:  # no warning explains it, so the file is simply blank
            reasons.append("no text found in the file")
    else:
        classification = classify_text(extraction.text)
        if classification.label == UNKNOWN:
            reasons.append("document type could not be determined from its text")
        elif classification.label != declared_type:
            reasons.append(
                f"uploaded as {declared_type} but the text looks like {classification.label}"
            )
        elif classification.confidence < LOW_CONFIDENCE:
            reasons.append("document type matches but the evidence is weak")

    return DocumentAnalysis(
        extracted_text=extraction.text,
        extraction_method=extraction.method,
        page_count=extraction.pages,
        predicted_type=classification.label,
        confidence=classification.confidence,
        needs_review=bool(reasons),
        review_reasons=reasons,
    )
