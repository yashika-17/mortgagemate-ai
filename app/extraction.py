"""Get text out of an uploaded file. Two paths:

    1. TEXT LAYER   A normal PDF (made by Word, a payroll system, a bank) stores its letters
                    as text. We just read them out with PyMuPDF. Fast and exact.
    2. OCR          A scanned PDF or a photo (PNG/JPEG) is only a PICTURE of text: there are no
                    letters inside, just pixels. OCR ("optical character recognition") looks at
                    the picture and guesses the letters. Slower, and sometimes wrong.

For each PDF page we try the text layer first and fall back to OCR only for pages that have
(almost) no text. That keeps the exact path exact and the guessing path small.

The OCR path (Sprint 6.5) no longer just calls OCR once. app/page_reader.py first MEASURES the
picture (blur, noise, tilt, light ...), cleans it, tries OCR on several cleaned versions, keeps the
best, and throws the text away if it looks like garbage. Every problem it finds is returned as a
plain-words "issue" so the person who uploaded the file can be told what to fix.

An uploaded file is UNTRUSTED input. A broken or hostile PDF must not crash the server or eat
all its memory, so every step is limited (page count, picture size, text length, OCR time)
and failures become a WARNING on the result instead of an exception.
"""

import io
import os
import shutil
from dataclasses import dataclass, field

from app.image_quality import Issue
from app.page_reader import OcrFunction, OcrResult, OcrUnavailableError, read_page

__all__ = ["Extraction", "OcrFunction", "OcrResult", "OcrUnavailableError", "extract_text", "tesseract_ocr"]

MAX_PAGES = 20             # a loan document is a few pages; anything longer is read only in part
MIN_TEXT_CHARS = 25        # fewer letters than this on a page => treat it as a picture and OCR it
MAX_TEXT_CHARS = 100_000   # never keep more than this much text per document
OCR_DPI = 200              # sharper pictures read better, but cost more time and memory
MAX_OCR_SIDE_PX = 4000     # never render a page picture taller/wider than this
OCR_TIMEOUT_SECONDS = 30   # OCR on a hostile or huge image must not run forever
LOW_WORD_CONFIDENCE = 85   # a number read with less confidence than this counts as "shaky"


@dataclass
class Extraction:
    text: str = ""
    method: str = "none"        # "text_layer", "ocr", "mixed" (both), or "none"
    pages: int = 0              # pages in the file
    ocr_pages: int = 0          # how many of them needed OCR
    warnings: list[str] = field(default_factory=list)  # short codes, e.g. "ocr_unavailable"
    issues: list[Issue] = field(default_factory=list)  # plain-words problems with the picture(s)
    ocr_confidence: float | None = None   # lowest OCR confidence over the OCR pages (0-100)
    quality: list[dict] = field(default_factory=list)  # measured quality of each OCR page


WINDOWS_TESSERACT = r"C:\Program Files\Tesseract-OCR\tesseract.exe"  # where its installer puts it


def _find_tesseract() -> str | None:
    """Where is the Tesseract program? Ask, in order: TESSERACT_CMD, the PATH, the Windows default."""
    for candidate in (os.environ.get("TESSERACT_CMD"), shutil.which("tesseract"), WINDOWS_TESSERACT):
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def tesseract_ocr(png_bytes: bytes) -> OcrResult:
    """The real OCR: Tesseract, called through the pytesseract package.

    Besides the text we ask for each word's confidence, so callers can tell a clean read from a guess.
    """
    import pytesseract
    from PIL import Image

    program = _find_tesseract()
    if program is None:
        raise OcrUnavailableError("Tesseract is not installed")
    pytesseract.pytesseract.tesseract_cmd = program

    try:
        with Image.open(io.BytesIO(png_bytes)) as image:
            data = pytesseract.image_to_data(image, timeout=OCR_TIMEOUT_SECONDS, output_type=pytesseract.Output.DICT)
    except pytesseract.TesseractNotFoundError:
        raise OcrUnavailableError("Tesseract is not installed") from None

    lines: dict[tuple, list[str]] = {}
    weighted_total = 0.0  # confidence x number of letters, summed
    letters = 0
    shaky = 0
    for index, word in enumerate(data["text"]):
        word = word.strip()
        confidence = float(data["conf"][index])
        if not word or confidence < 0:
            continue
        key = (data["block_num"][index], data["par_num"][index], data["line_num"][index])
        lines.setdefault(key, []).append(word)
        # Longer words count for more: a one-letter code ("F", "C") is much harder for OCR than a whole
        # word and would otherwise drag the average of a clean page down.
        weighted_total += confidence * len(word)
        letters += len(word)
        if any(char.isdigit() for char in word) and confidence < LOW_WORD_CONFIDENCE:
            shaky += 1
    text = "\n".join(" ".join(words) for words in lines.values())
    mean = weighted_total / letters if letters else 0.0
    return OcrResult(text=text, confidence=mean, shaky_numbers=shaky)


def _clip(text: str) -> str:
    return text[:MAX_TEXT_CHARS]


SIGNATURES = (
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)


def sniff_type(content: bytes) -> str | None:
    """What the bytes REALLY are, from their first few bytes ("magic numbers"), whatever the label says."""
    for signature, kind in SIGNATURES:
        if content.startswith(signature):
            return kind
    return None


def extract_text(content: bytes, content_type: str, ocr: OcrFunction = tesseract_ocr) -> Extraction:
    """Read the text of a PDF, PNG or JPEG. Never raises for a bad file: see `warnings` and `issues`.

    The file's real type is taken from its bytes, not from its label: a PNG called "scan.pdf" is
    perfectly readable, so we read it (and mention the mix-up) instead of failing.
    """
    if not content:
        return Extraction(warnings=["empty_file"])
    real_type = sniff_type(content)
    if real_type is None:
        return Extraction(warnings=["unreadable_file"])
    result = _extract_pdf(content, ocr) if real_type == "application/pdf" else _extract_image(content, ocr)
    if real_type != content_type:
        result.issues.append(Issue("mislabelled", "info", f"the file was labelled {content_type} but is really {real_type}; it was read as {real_type}"))
    return result


def _add_page(result: Extraction, content: bytes, ocr: OcrFunction, page_label: str = "") -> str:
    """Read one picture through the page reader and fold its findings into `result`. Returns its text."""
    page = read_page(content, ocr)
    if page.ocr_unavailable and "ocr_unavailable" not in result.warnings:
        result.warnings.append("ocr_unavailable")
    if page.ocr_failed and not page.text and "ocr_failed" not in result.warnings:
        result.warnings.append("ocr_failed")
    for issue in page.issues:
        message = f"{page_label}{issue.message}" if page_label else issue.message
        if not any(existing.message == message for existing in result.issues):
            result.issues.append(Issue(issue.code, issue.severity, message))
    if page.quality:
        result.quality.append(page.quality)
    if page.confidence is not None and page.text:
        result.ocr_confidence = page.confidence if result.ocr_confidence is None else min(result.ocr_confidence, page.confidence)
    return page.text


def _extract_image(content: bytes, ocr: OcrFunction) -> Extraction:
    result = Extraction(pages=1, ocr_pages=1, method="ocr")
    result.text = _clip(_add_page(result, content, ocr).strip())
    if not result.text:
        result.method = "none"
    return result


def _extract_pdf(content: bytes, ocr: OcrFunction) -> Extraction:
    import pymupdf as fitz  # PyMuPDF; imported here so the rest of the app loads even without it

    result = Extraction()
    try:
        document = fitz.open(stream=content, filetype="pdf")
    except Exception:  # noqa: BLE001 - a corrupt PDF can raise several kinds of error
        result.warnings.append("unreadable_file")
        return result

    with document:
        if document.needs_pass:
            result.warnings.append("encrypted_file")
            return result

        result.pages = document.page_count
        if document.page_count > MAX_PAGES:
            result.warnings.append("page_limit_reached")

        parts: list[str] = []
        used_text_layer = False
        for index in range(min(document.page_count, MAX_PAGES)):
            try:
                page = document[index]
                page_text = page.get_text().strip()
                if len(page_text) >= MIN_TEXT_CHARS:
                    used_text_layer = True
                    parts.append(page_text)
                    continue

                # No usable text layer: draw the page as a picture and read it like a photo.
                zoom = min(OCR_DPI / 72, MAX_OCR_SIDE_PX / max(page.rect.width, page.rect.height, 1))
                pixmap = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
                result.ocr_pages += 1
                label = f"page {index + 1}: " if document.page_count > 1 else ""
                ocr_text = _add_page(result, pixmap.tobytes("png"), ocr, label).strip()
                parts.append(ocr_text or page_text)
            except Exception:  # noqa: BLE001 - one damaged page should not lose the others
                result.warnings.append("page_unreadable")

        result.text = _clip("\n\n".join(p for p in parts if p))

    if used_text_layer and result.ocr_pages:
        result.method = "mixed"
    elif used_text_layer:
        result.method = "text_layer"
    elif result.ocr_pages and result.text:
        result.method = "ocr"
    return result
