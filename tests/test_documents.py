"""Tests for Sprint 5: reading documents (extraction.py), guessing their type (classifier.py),
the pipeline that combines them (documents.py), and the upload API that uses it.

Most tests use a FAKE OCR function (a few lines of Python that returns pre-set text), so they
run anywhere, fast, without the real OCR program (Tesseract). One test at the bottom uses the
real Tesseract and is skipped automatically when it is not installed.
"""

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.classifier import MIN_SCORE, UNKNOWN, classify_text
from app.documents import analyze_document
from app.extraction import MAX_PAGES, OcrUnavailableError, _find_tesseract, extract_text, tesseract_ocr
from app.main import create_app
from app.sample_data import REQUIRED_DOCUMENTS
from app.sample_documents import CONTENT, make_pdf, make_png, make_scanned_pdf

DOC_TYPES = list(CONTENT)


def text_of(doc_type: str) -> str:
    return "\n".join(CONTENT[doc_type])


def fake_ocr_for(doc_type: str):
    """An OCR stand-in that 'reads' any picture as the text of `doc_type`."""
    return lambda png_bytes: text_of(doc_type)


def no_ocr(png_bytes: bytes) -> str:
    raise OcrUnavailableError("not installed")


# ---- classifier ----------------------------------------------------------
@pytest.mark.parametrize("doc_type", DOC_TYPES)
def test_classifier_recognises_each_sample_document(doc_type):
    result = classify_text(text_of(doc_type))
    assert result.label == doc_type
    assert result.confidence > 0.5
    assert result.matched  # it can say WHY


@pytest.mark.parametrize("text", ["", "   \n\t ", "hello world, nothing useful here", "gross"])
def test_classifier_says_unknown_when_evidence_is_thin(text):
    result = classify_text(text)
    assert result.label == UNKNOWN
    assert result.confidence <= 0.25


def test_classifier_ignores_case_and_extra_whitespace():
    messy = "GROSS    PAY: 1\nNET   pay: 2\n\nEARNINGS\tSTATEMENT"
    assert classify_text(messy).label == "pay_stub"


def test_classifier_matches_whole_words_only():
    # "dob" hides inside "adobe", "ytd" inside "xytdz": neither is a real match.
    assert classify_text("adobe xytdz adobeadobe").label == UNKNOWN


def test_classifier_refuses_to_pick_when_two_types_tie():
    # 6 points of pay-stub phrases against 6 points of bank-statement phrases.
    tie = "gross pay, net pay, beginning balance, ending balance"
    assert classify_text(tie).label == UNKNOWN


def test_classifier_confidence_stays_between_zero_and_one():
    for doc_type in DOC_TYPES:
        assert 0.0 <= classify_text(text_of(doc_type)).confidence <= 1.0
    assert MIN_SCORE > 0


# ---- extraction: the text-layer path -----------------------------------
@pytest.mark.parametrize("doc_type", DOC_TYPES)
def test_text_pdf_is_read_without_ocr(doc_type):
    result = extract_text(make_pdf(doc_type), "application/pdf", ocr=no_ocr)  # OCR must not be needed
    assert result.method == "text_layer"
    assert result.pages == 1
    assert result.ocr_pages == 0
    assert result.warnings == []
    assert CONTENT[doc_type][0] in result.text


# ---- extraction: the OCR path ------------------------------------------
def test_scanned_pdf_has_no_text_layer_and_goes_to_ocr():
    result = extract_text(make_scanned_pdf("w2"), "application/pdf", ocr=fake_ocr_for("w2"))
    assert result.method == "ocr"
    assert result.ocr_pages == 1
    assert "Wage and Tax Statement" in result.text


def test_ocr_receives_a_real_png_picture_of_the_page():
    received = []

    def spy(png_bytes):
        received.append(png_bytes)
        return "some text"

    extract_text(make_scanned_pdf("w2"), "application/pdf", ocr=spy)
    assert received[0].startswith(b"\x89PNG")


def test_png_upload_goes_straight_to_ocr():
    result = extract_text(make_png("photo_id"), "image/png", ocr=fake_ocr_for("photo_id"))
    assert result.method == "ocr"
    assert "DRIVER LICENSE" in result.text


def test_ocr_not_installed_becomes_a_warning_not_a_crash():
    result = extract_text(make_scanned_pdf("w2"), "application/pdf", ocr=no_ocr)
    assert result.method == "none"
    assert result.text == ""
    assert result.warnings == ["ocr_unavailable"]


def test_ocr_crashing_becomes_a_warning_not_a_crash():
    def broken(png_bytes):
        raise ValueError("the picture was weird")

    result = extract_text(make_png("w2"), "image/png", ocr=broken)
    assert result.warnings == ["ocr_failed"]
    assert result.method == "none"


def test_pdf_with_text_page_and_picture_page_is_mixed():
    document = pymupdf.open()
    document.new_page().insert_text((60, 90), "Form W-2 Wage and Tax Statement 2025", fontsize=14)
    picture_page = document.new_page()
    picture_page.insert_image(picture_page.rect, stream=make_png("w2"))
    content = document.tobytes()
    document.close()

    result = extract_text(content, "application/pdf", ocr=fake_ocr_for("w2"))
    assert result.method == "mixed"
    assert (result.pages, result.ocr_pages) == (2, 1)


# ---- extraction: hostile and broken files -------------------------------
@pytest.mark.parametrize("junk", [b"%PDF-1.4 fake pdf body", b"%PDF-", b"%PDF-\x00\xff" * 50])
def test_corrupt_pdf_is_a_warning_not_a_crash(junk):
    result = extract_text(junk, "application/pdf", ocr=no_ocr)
    assert result.text == ""
    assert result.method == "none"
    assert result.warnings  # something explains why


def test_password_protected_pdf_is_reported():
    document = pymupdf.open()
    document.new_page().insert_text((60, 90), "secret " * 10, fontsize=14)
    content = document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="pw")
    document.close()

    result = extract_text(content, "application/pdf", ocr=no_ocr)
    assert result.warnings == ["encrypted_file"]
    assert result.text == ""


def test_long_pdf_is_read_only_up_to_the_page_limit():
    document = pymupdf.open()
    for number in range(MAX_PAGES + 5):
        document.new_page().insert_text((60, 90), f"Gross pay page number {number} of the long file", fontsize=14)
    content = document.tobytes()
    document.close()

    result = extract_text(content, "application/pdf", ocr=no_ocr)
    assert result.pages == MAX_PAGES + 5
    assert "page_limit_reached" in result.warnings
    assert f"page number {MAX_PAGES - 1} " in result.text
    assert f"page number {MAX_PAGES} " not in result.text


def test_ocr_is_never_called_on_more_than_the_page_limit():
    document = pymupdf.open()
    for _ in range(MAX_PAGES + 5):
        page = document.new_page()
        page.insert_image(page.rect, stream=make_png("w2"))
    content = document.tobytes()
    document.close()
    calls = []

    result = extract_text(content, "application/pdf", ocr=lambda png: calls.append(1) or "text " * 10)
    # Sprint 6.5: every page is read twice (two cleaned versions must agree), but only MAX_PAGES pages.
    assert len(calls) == MAX_PAGES * 2
    assert result.ocr_pages == MAX_PAGES


# ---- the pipeline: extract + classify + review reasons ------------------
@pytest.mark.parametrize("doc_type", DOC_TYPES)
def test_matching_document_needs_no_review(doc_type):
    analysis = analyze_document(make_pdf(doc_type), "application/pdf", doc_type, ocr=no_ocr)
    assert analysis.predicted_type == doc_type
    assert analysis.needs_review is False
    assert analysis.review_reasons == []


def test_wrong_declared_type_is_flagged_with_both_types_named():
    analysis = analyze_document(make_pdf("pay_stub"), "application/pdf", "w2", ocr=no_ocr)
    assert analysis.predicted_type == "pay_stub"
    assert analysis.needs_review is True
    assert "w2" in analysis.review_reasons[0] and "pay_stub" in analysis.review_reasons[0]


def test_unrecognisable_text_is_flagged():
    document = pymupdf.open()
    document.new_page().insert_text((60, 90), "Dear friend, here is a recipe for soup and bread.", fontsize=12)
    content = document.tobytes()
    document.close()

    analysis = analyze_document(content, "application/pdf", "w2", ocr=no_ocr)
    assert analysis.predicted_type == UNKNOWN
    assert analysis.needs_review is True


def test_blank_file_is_flagged():
    document = pymupdf.open()
    document.new_page()
    content = document.tobytes()
    document.close()

    # A blank page has no text layer, so it goes to OCR, which finds nothing either.
    analysis = analyze_document(content, "application/pdf", "w2", ocr=lambda png: "")
    assert analysis.needs_review is True
    # Sprint 6.5: a blank page is now named as blank (a clearer reason) and ends as UNREADABLE.
    assert analysis.review_reasons == ["the page looks blank; please upload the page that has the content"]
    assert analysis.readability == "UNREADABLE"


def test_unreadable_scan_without_ocr_is_flagged_for_a_human():
    analysis = analyze_document(make_scanned_pdf("w2"), "application/pdf", "w2", ocr=no_ocr)
    assert analysis.needs_review is True
    assert any("OCR is not installed" in reason for reason in analysis.review_reasons)


def test_scanned_document_read_by_ocr_is_clean_when_it_matches():
    analysis = analyze_document(make_scanned_pdf("w2"), "application/pdf", "w2", ocr=fake_ocr_for("w2"))
    assert analysis.extraction_method == "ocr"
    assert analysis.needs_review is False


# ---- the API --------------------------------------------------------------
GOOD = {
    "borrower_id": "T-1",
    "name": "Test Person",
    "stated_monthly_income": 5000,
    "documented_monthly_income": 5000,
    "monthly_debt_payments": 1000,
}


@pytest.fixture
def client(new_store):
    return TestClient(create_app(store=new_store(), ocr=no_ocr))


def upload(client, doc_type, content, content_type="application/pdf", filename="doc.pdf"):
    return client.post(
        "/borrowers/T-1/documents",
        data={"doc_type": doc_type},
        files={"file": (filename, content, content_type)},
    )


def test_upload_returns_the_analysis(client):
    client.post("/borrowers", json=GOOD)
    body = upload(client, "pay_stub", make_pdf("pay_stub")).json()
    assert body["extraction_method"] == "text_layer"
    assert body["predicted_type"] == "pay_stub"
    assert body["needs_review"] is False
    assert body["review_reasons"] == []
    assert "extracted_text" not in body  # the text has its own endpoint


def test_mismatched_upload_is_still_stored_but_flagged(client):
    client.post("/borrowers", json=GOOD)
    response = upload(client, "w2", make_pdf("pay_stub"))
    assert response.status_code == 201  # we never reject: a human decides
    assert response.json()["needs_review"] is True
    assert len(client.get("/borrowers/T-1/documents").json()) == 1


def test_analysis_survives_being_listed_again(client):
    client.post("/borrowers", json=GOOD)
    upload(client, "w2", make_pdf("pay_stub"))
    listed = client.get("/borrowers/T-1/documents").json()[0]
    assert listed["predicted_type"] == "pay_stub"
    assert listed["needs_review"] is True


def test_extracted_text_endpoint(client):
    client.post("/borrowers", json=GOOD)
    document_id = upload(client, "w2", make_pdf("w2")).json()["document_id"]
    body = client.get(f"/borrowers/T-1/documents/{document_id}/text").json()
    assert body["extraction_method"] == "text_layer"
    assert "Wage and Tax Statement" in body["text"]


def test_extracted_text_unknown_document_is_404(client):
    client.post("/borrowers", json=GOOD)
    assert client.get("/borrowers/T-1/documents/nope/text").status_code == 404
    assert client.get("/borrowers/NOPE/documents/x/text").status_code == 404


def test_extracted_text_belongs_to_its_own_borrower(client):
    client.post("/borrowers", json=GOOD)
    client.post("/borrowers", json={**GOOD, "borrower_id": "T-2"})
    document_id = upload(client, "w2", make_pdf("w2")).json()["document_id"]
    assert client.get(f"/borrowers/T-2/documents/{document_id}/text").status_code == 404


def test_review_lists_documents_needing_review(client):
    client.post("/borrowers", json=GOOD)
    for doc_type in REQUIRED_DOCUMENTS:
        upload(client, doc_type, make_pdf(doc_type))
    clean = client.get("/borrowers/T-1/review").json()
    assert clean["documents_needing_review"] == []
    assert clean["needs_human_review"] is False

    bad_id = upload(client, "w2", make_pdf("bank_statement")).json()["document_id"]
    flagged = client.get("/borrowers/T-1/review").json()
    assert flagged["documents_needing_review"] == [bad_id]
    assert flagged["needs_human_review"] is True


def test_scanned_upload_uses_the_ocr_given_to_the_app(new_store):
    client = TestClient(create_app(store=new_store(), ocr=fake_ocr_for("photo_id")))
    client.post("/borrowers", json=GOOD)
    body = upload(client, "photo_id", make_png("photo_id"), "image/png", "id.png").json()
    assert body["extraction_method"] == "ocr"
    assert body["predicted_type"] == "photo_id"
    assert body["needs_review"] is False


def test_upload_with_a_broken_pdf_does_not_crash_the_server(client):
    client.post("/borrowers", json=GOOD)
    response = upload(client, "w2", b"%PDF-1.4 this is not really a pdf")
    assert response.status_code == 201
    assert response.json()["needs_review"] is True


# ---- real Tesseract (skipped when it is not installed) -------------------
def tesseract_installed() -> bool:
    return _find_tesseract() is not None


@pytest.mark.skipif(not tesseract_installed(), reason="Tesseract OCR is not installed")
@pytest.mark.parametrize("doc_type", DOC_TYPES)
def test_real_ocr_reads_and_classifies_a_scanned_document(doc_type):
    analysis = analyze_document(make_scanned_pdf(doc_type), "application/pdf", doc_type, ocr=tesseract_ocr)
    assert analysis.extraction_method == "ocr"
    assert analysis.predicted_type == doc_type
    assert analysis.needs_review is False
