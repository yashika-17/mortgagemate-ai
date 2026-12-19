"""Make SYNTHETIC sample documents (fake people, fake numbers) for tests and demos.

Run it once to write them into data/samples/:

    python -m app.sample_documents

Each document type comes in three forms:
    <type>.pdf          a normal PDF with a text layer (the easy path)
    <type>_scanned.pdf  a PDF that is only a PICTURE of the page (needs OCR)
    <type>.png          a photo/scan saved as an image (needs OCR)

Nothing here is real. The names, numbers and ids are invented.
"""

from pathlib import Path

import io

import pymupdf
from PIL import Image

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "data" / "samples"

# The text of each fake document, one line per row.
CONTENT = {
    "pay_stub": [
        "EARNINGS STATEMENT",
        "Employer: Example Widgets Inc.",
        "Employee: Asha Verma",
        "Pay period: 01/01/2026 - 01/15/2026     Pay date: 01/20/2026",
        "Hours worked: 80",
        "Gross pay: $4,200.00",
        "Federal withholding: $610.00",
        "Net pay: $3,310.00",
        "Year to date gross: $4,200.00",
    ],
    "bank_statement": [
        "EXAMPLE BANK  -  ACCOUNT STATEMENT",
        "Account holder: Asha Verma     Account number: XXXX-0000",
        "Statement period: 12/01/2026 - 12/31/2026",
        "Beginning balance: $5,120.55",
        "Deposits: $8,400.00",
        "Withdrawals: $6,950.10",
        "Ending balance: $6,570.45",
        "Checking and savings summary",
    ],
    "w2": [
        "Form W-2  Wage and Tax Statement  2025",
        "Employer identification number: 00-0000000",
        "Employee's social security number: XXX-XX-0000",
        "Box 1  Wages, tips, other compensation: $100,800.00",
        "Federal income tax withheld: $14,200.00",
        "Social security wages: $100,800.00",
        "Medicare wages: $100,800.00",
    ],
    "photo_id": [
        "EXAMPLE STATE  DRIVER LICENSE",
        "DL No: S0000000",
        "Name: Asha Verma",
        "Date of birth: 01/01/1990     Sex: F",
        "Height: 5-06     Eyes: BRN     Class: C",
        "Issued: 01/01/2024     Expires: 01/01/2030",
    ],
}


# What a PERFECT reader should extract from each sample document: field -> (value, a quote from the
# document that proves it). None means "the document does not say". Used by the tests (as a fake LLM
# that always answers correctly) and by app/eval_extraction.py (as the answer key to grade a real one).
EXPECTED_FIELDS = {
    "pay_stub": {
        "employee_name": ("Asha Verma", "Employee: Asha Verma"),
        "employer_name": ("Example Widgets Inc.", "Employer: Example Widgets Inc."),
        "pay_period_start": ("2026-01-01", "Pay period: 01/01/2026 - 01/15/2026"),
        "pay_period_end": ("2026-01-15", "Pay period: 01/01/2026 - 01/15/2026"),
        "gross_pay": (4200.0, "Gross pay: $4,200.00"),
        "net_pay": (3310.0, "Net pay: $3,310.00"),
        "ytd_gross": (4200.0, "Year to date gross: $4,200.00"),
    },
    "bank_statement": {
        "account_holder": ("Asha Verma", "Account holder: Asha Verma"),
        "statement_start": ("2026-12-01", "Statement period: 12/01/2026 - 12/31/2026"),
        "statement_end": ("2026-12-31", "Statement period: 12/01/2026 - 12/31/2026"),
        "beginning_balance": (5120.55, "Beginning balance: $5,120.55"),
        "total_deposits": (8400.0, "Deposits: $8,400.00"),
        "total_withdrawals": (6950.10, "Withdrawals: $6,950.10"),
        "ending_balance": (6570.45, "Ending balance: $6,570.45"),
    },
    "w2": {
        "tax_year": (2025, "Wage and Tax Statement  2025"),
        "employer_name": (None, None),
        "employee_name": (None, None),
        "wages": (100800.0, "Wages, tips, other compensation: $100,800.00"),
        "federal_tax_withheld": (14200.0, "Federal income tax withheld: $14,200.00"),
    },
    "photo_id": {
        "full_name": ("Asha Verma", "Name: Asha Verma"),
        "date_of_birth": ("1990-01-01", "Date of birth: 01/01/1990"),
        "expiration_date": ("2030-01-01", "Expires: 01/01/2030"),
    },
}


def _draw_page(doc_type: str) -> pymupdf.Document:
    """A one-page PDF whose letters are real text."""
    document = pymupdf.open()
    page = document.new_page()  # a US-letter sized blank page
    y = 90
    for line in CONTENT[doc_type]:
        page.insert_text((60, y), line, fontsize=14)
        y += 28
    return document


def make_pdf(doc_type: str) -> bytes:
    """A PDF with a text layer."""
    with _draw_page(doc_type) as document:
        return document.tobytes()


def make_page_image(doc_type: str, dpi: int = 200) -> Image.Image:
    """The sample page as a Pillow picture (used by app/degrade.py to damage it)."""
    with _draw_page(doc_type) as document:
        picture = Image.open(io.BytesIO(document[0].get_pixmap(dpi=dpi).tobytes("png")))
        picture.load()
        return picture


def make_png(doc_type: str) -> bytes:
    """The same page as a picture (PNG)."""
    with _draw_page(doc_type) as document:
        return document[0].get_pixmap(dpi=200).tobytes("png")


def make_scanned_pdf(doc_type: str) -> bytes:
    """A PDF that contains only a picture of the page: no text layer at all."""
    with _draw_page(doc_type) as source:
        # JPEG keeps the file small (a PNG page picture inside a PDF came out at 11 MB).
        picture = source[0].get_pixmap(dpi=150).tobytes("jpeg", jpg_quality=70)
    document = pymupdf.open()
    page = document.new_page()
    page.insert_image(page.rect, stream=picture)
    try:
        return document.tobytes()
    finally:
        document.close()


def write_samples(folder: Path = SAMPLES_DIR) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for doc_type in CONTENT:
        for name, data in (
            (f"{doc_type}.pdf", make_pdf(doc_type)),
            (f"{doc_type}_scanned.pdf", make_scanned_pdf(doc_type)),
            (f"{doc_type}.png", make_png(doc_type)),
        ):
            path = folder / name
            path.write_bytes(data)
            written.append(path)
    return written


if __name__ == "__main__":
    for path in write_samples():
        print("wrote", path.name, path.stat().st_size, "bytes")
