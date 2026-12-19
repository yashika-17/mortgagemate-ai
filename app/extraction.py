"""Get text out of an uploaded file. Two paths:

    1. TEXT LAYER   A normal PDF (made by Word, a payroll system, a bank) stores its letters
                    as text. We just read them out with PyMuPDF. Fast and exact.
    2. OCR          A scanned PDF or a photo (PNG/JPEG) is only a PICTURE of text: there are no
                    letters inside, just pixels. OCR ("optical character recognition") looks at
                    the picture and guesses the letters. Slower, and sometimes wrong.

For each PDF page we try the text layer first and fall back to OCR only for pages that have
(almost) no text. That keeps the exact path exact and the guessing path small.

An uploaded file is UNTRUSTED input. A broken or hostile PDF must not crash the server or eat
all its memory, so every step is limited (page count, picture size, text length, OCR time)
and failures become a WARNING on the result instead of an exception.
"""

import io
import os
import shutil
from dataclasses import dataclass, field
from typing import Callable

MAX_PAGES = 20             # a loan document is a few pages; anything longer is read only in part
MIN_TEXT_CHARS = 25        # fewer letters than this on a page => treat it as a picture and OCR it
MAX_TEXT_CHARS = 100_000   # never keep more than this much text per document
OCR_DPI = 200              # sharper pictures read better, but cost more time and memory
MAX_OCR_SIDE_PX = 4000     # never render a page picture taller/wider than this
OCR_TIMEOUT_SECONDS = 30   # OCR on a hostile or huge image must not run forever


class OcrUnavailableError(RuntimeError):
    """The OCR program (Tesseract) is not installed on this machine."""


@dataclass
class Extraction:
    text: str = ""
    method: str = "none"        # "text_layer", "ocr", "mixed" (both), or "none"
    pages: int = 0              # pages in the file
    ocr_pages: int = 0          # how many of them needed OCR
    warnings: list[str] = field(default_factory=list)  # short codes, e.g. "ocr_unavailable"


# An OCR function takes the bytes of one PNG picture and returns the text in it.
# Passing it in (instead of hard-wiring Tesseract) lets the tests use a fake one.
OcrFunction = Callable[[bytes], str]


WINDOWS_TESSERACT = r"C:\Program Files\Tesseract-OCR\tesseract.exe"  # where its installer puts it


def _find_tesseract() -> str | None:
    """Where is the Tesseract program? Ask, in order: TESSERACT_CMD, the PATH, the Windows default."""
    for candidate in (os.environ.get("TESSERACT_CMD"), shutil.which("tesseract"), WINDOWS_TESSERACT):
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def tesseract_ocr(png_bytes: bytes) -> str:
    """The real OCR: Tesseract, called through the pytesseract package."""
    import pytesseract
    from PIL import Image

    program = _find_tesseract()
    if program is None:
        raise OcrUnavailableError("Tesseract is not installed")
    pytesseract.pytesseract.tesseract_cmd = program

    try:
        with Image.open(io.BytesIO(png_bytes)) as image:
            return pytesseract.image_to_string(image, timeout=OCR_TIMEOUT_SECONDS)
    except pytesseract.TesseractNotFoundError:
        raise OcrUnavailableError("Tesseract is not installed") from None


def _clip(text: str) -> str:
    return text[:MAX_TEXT_CHARS]


def extract_text(content: bytes, content_type: str, ocr: OcrFunction = tesseract_ocr) -> Extraction:
    """Read the text of a PDF, PNG or JPEG. Never raises for a bad file: see `warnings`."""
    if content_type == "application/pdf":
        return _extract_pdf(content, ocr)
    return _extract_image(content, ocr)


def _run_ocr(png_bytes: bytes, ocr: OcrFunction, result: Extraction) -> str:
    """Call OCR; turn any failure into a warning and an empty string."""
    try:
        return ocr(png_bytes)
    except OcrUnavailableError:
        if "ocr_unavailable" not in result.warnings:
            result.warnings.append("ocr_unavailable")
    except Exception:  # noqa: BLE001 - OCR libraries raise many kinds of errors on bad pictures
        if "ocr_failed" not in result.warnings:
            result.warnings.append("ocr_failed")
    return ""


def _extract_image(content: bytes, ocr: OcrFunction) -> Extraction:
    result = Extraction(pages=1, ocr_pages=1, method="ocr")
    # Tesseract wants a picture it can open; a PNG/JPEG already is one.
    result.text = _clip(_run_ocr(content, ocr, result).strip())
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

                # No usable text layer: draw the page as a picture and OCR it.
                zoom = min(OCR_DPI / 72, MAX_OCR_SIDE_PX / max(page.rect.width, page.rect.height, 1))
                pixmap = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
                result.ocr_pages += 1
                ocr_text = _run_ocr(pixmap.tobytes("png"), ocr, result).strip()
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
