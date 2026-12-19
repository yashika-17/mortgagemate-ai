"""The page reader, the readability verdict and the file-type checks (Sprint 6.5), using a FAKE OCR.

The fake lets us create situations a real OCR would only produce by luck: two readings that disagree,
one that returns garbage, one that crashes. The real OCR is tested in tests/test_robustness.py.
"""

import pytest

from app import degrade
from app.documents import NEEDS_REVIEW, OK, UNREADABLE, analyze_document, missing_required_lines
from app.extraction import extract_text, sniff_type
from app.page_reader import OcrResult, OcrUnavailableError, numbers_in, read_page, real_words
from app.sample_documents import CONTENT, make_pdf, make_png, make_scanned_pdf

PAY_STUB = "\n".join(CONTENT["pay_stub"])
BANK = "\n".join(CONTENT["bank_statement"])


def scripted(*answers):
    """A fake OCR that gives the listed answers in order (then repeats the last one) and counts its calls."""
    calls = []

    def ocr(png):
        calls.append(png)
        answer = answers[min(len(calls) - 1, len(answers) - 1)]
        if isinstance(answer, Exception):
            raise answer
        return answer

    ocr.calls = calls
    return ocr


GOOD = OcrResult(PAY_STUB, 95.0)


def test_two_readings_that_agree_are_accepted():
    ocr = scripted(GOOD)
    page = read_page(make_png("pay_stub"), ocr)
    assert page.text == PAY_STUB
    assert len(ocr.calls) == 2  # the second cleaned version is the "second opinion"
    assert [i for i in page.issues if i.severity != "info"] == []


def test_readings_that_disagree_on_a_number_are_flagged_but_the_text_is_kept():
    different = OcrResult(PAY_STUB.replace("3,310.00", "3.31 0.00"), 95.0)
    page = read_page(make_png("pay_stub"), scripted(GOOD, different, different.__class__(PAY_STUB.replace("4,200.00", "4,700.00"), 95.0)))
    assert page.text
    assert any(i.code == "readings_disagree" and i.severity == "major" for i in page.issues)


def test_one_usable_reading_is_flagged_as_unconfirmed():
    page = read_page(make_png("pay_stub"), scripted(GOOD, OcrResult("", 0.0), OcrResult("", 0.0)))
    assert page.text
    assert any(i.code == "unconfirmed" for i in page.issues)


def test_garbage_is_thrown_away_not_returned():
    page = read_page(make_png("pay_stub"), scripted(OcrResult("Tiiii eeee ||| ~~ ...", 41.0)))
    assert page.text == ""
    assert any(i.code == "unreadable_text" and i.severity == "fatal" for i in page.issues)


def test_text_the_ocr_itself_doubts_is_thrown_away():
    page = read_page(make_png("pay_stub"), scripted(OcrResult(PAY_STUB, 40.0)))
    assert page.text == ""


def test_low_but_not_hopeless_confidence_keeps_the_text_and_asks_for_a_check():
    page = read_page(make_png("pay_stub"), scripted(OcrResult(PAY_STUB, 66.0)))
    assert page.text
    assert any(i.code == "low_confidence" for i in page.issues)


def test_a_plain_string_from_the_ocr_still_works():
    page = read_page(make_png("pay_stub"), scripted(PAY_STUB))
    assert page.text == PAY_STUB


def test_other_orientations_are_tried_when_the_first_gives_garbage():
    ocr = scripted(OcrResult("", 0.0), GOOD)
    page = read_page(make_png("pay_stub"), ocr)
    assert page.text == PAY_STUB
    assert len(ocr.calls) >= 3  # upright (garbage), upside-down (good), then a second opinion


def test_a_hopeless_picture_gets_one_attempt_only():
    data, _ = degrade.damaged_document("pay_stub", "blur", 3)
    ocr = scripted(OcrResult("", 0.0))
    page = read_page(data, ocr)
    assert len(ocr.calls) == 1
    assert page.text == ""
    # The reason names the picture's real problem, not a vague "could not read".
    assert any("blurry" in i.message for i in page.issues)


def test_a_missing_ocr_program_is_reported_not_raised():
    page = read_page(make_png("pay_stub"), scripted(OcrUnavailableError("no tesseract")))
    assert page.ocr_unavailable and page.text == ""


def test_an_ocr_crash_is_survived():
    page = read_page(make_png("pay_stub"), scripted(RuntimeError("boom")))
    assert page.ocr_failed and page.text == ""


def test_a_blank_page_is_not_sent_to_the_ocr_at_all():
    from PIL import Image

    data, _ = degrade.encode(Image.new("RGB", (1240, 1754), "white"))
    ocr = scripted(GOOD)
    page = read_page(data, ocr)
    assert ocr.calls == [] and page.text == ""
    assert page.issues[0].code == "blank"


def test_bytes_that_are_not_a_picture_are_survived():
    page = read_page(b"definitely not a picture", scripted(OcrResult("", 0.0)))
    assert page.text == "" and page.issues[0].code == "unreadable_image"


def test_numbers_in_compares_amounts_dates_and_ids():
    assert numbers_in("Gross $4,200.00 on 01/15/2026, id 12.") == {"4,200.00", "01/15/2026"}
    assert numbers_in("Gross $4,200.00.") == numbers_in("Gross 4,200.00")
    assert numbers_in("$3,310.00") != numbers_in("3.31 0.00")


def test_real_words_tells_text_from_noise():
    assert real_words(PAY_STUB) > 20
    assert real_words("Tiiii eeee ||| ~~ ... ,,, 1 2") < 3


# ---- file type checks -----------------------------------------------------------
def test_the_real_file_type_is_taken_from_the_bytes():
    assert sniff_type(make_pdf("w2")) == "application/pdf"
    assert sniff_type(make_png("w2")) == "image/png"
    assert sniff_type(degrade.encode(__import__("app.sample_documents", fromlist=["x"]).make_page_image("w2").convert("RGB"), "JPEG")[0]) == "image/jpeg"
    assert sniff_type(b"hello") is None


def test_a_picture_labelled_as_a_pdf_is_read_and_the_mixup_is_noted():
    result = extract_text(make_png("pay_stub"), "application/pdf", ocr=scripted(GOOD))
    assert result.text == PAY_STUB
    assert any(i.code == "mislabelled" and i.severity == "info" for i in result.issues)


def test_empty_and_unknown_files_have_clear_warnings():
    assert extract_text(b"", "application/pdf").warnings == ["empty_file"]
    assert extract_text(b"hello world", "image/png").warnings == ["unreadable_file"]


# ---- the readability verdict -----------------------------------------------------
def test_a_clean_text_pdf_is_ok():
    analysis = analyze_document(make_pdf("pay_stub"), "application/pdf", "pay_stub")
    assert analysis.readability == OK and not analysis.needs_review and analysis.review_reasons == []


def test_a_scan_read_cleanly_is_ok_and_records_its_quality():
    analysis = analyze_document(make_scanned_pdf("pay_stub"), "application/pdf", "pay_stub", ocr=scripted(GOOD))
    assert analysis.readability == OK
    assert analysis.quality["ocr_confidence"] == 95.0
    assert analysis.quality["pages"][0]["size"][0] > 1000


@pytest.mark.parametrize("content,content_type", [(b"", "application/pdf"), (b"%PDF-1.4 broken", "application/pdf"), (b"junk", "image/png")])
def test_broken_files_are_unreadable_with_a_reason(content, content_type):
    analysis = analyze_document(content, content_type, "w2")
    assert analysis.readability == UNREADABLE and analysis.needs_review
    assert analysis.extracted_text == ""
    assert analysis.review_reasons


def test_a_password_protected_pdf_is_unreadable_and_says_so():
    content = degrade.broken_files("w2")["password_protected_pdf"][0]
    analysis = analyze_document(content, "application/pdf", "w2")
    assert analysis.readability == UNREADABLE
    assert "password protected" in analysis.review_reasons[0]


def test_garbage_ocr_ends_as_unreadable_with_no_text():
    analysis = analyze_document(make_png("w2"), "image/png", "w2", ocr=scripted(OcrResult("~~ || ..", 30.0)))
    assert analysis.readability == UNREADABLE and analysis.extracted_text == ""


def test_a_missing_ocr_program_needs_review_rather_than_blaming_the_file():
    analysis = analyze_document(make_png("w2"), "image/png", "w2", ocr=scripted(OcrUnavailableError("x")))
    assert analysis.readability == NEEDS_REVIEW
    assert "OCR is not installed" in analysis.review_reasons[0]


def test_a_wrong_type_needs_review():
    analysis = analyze_document(make_pdf("pay_stub"), "application/pdf", "bank_statement")
    assert analysis.readability == NEEDS_REVIEW
    assert "uploaded as bank_statement" in analysis.review_reasons[0]


def test_a_scan_with_a_split_amount_needs_review():
    split = OcrResult(BANK.replace("$8,400.00", "$8.40 0.00"), 95.0)
    analysis = analyze_document(make_scanned_pdf("bank_statement"), "application/pdf", "bank_statement", ocr=scripted(split))
    assert analysis.readability == NEEDS_REVIEW
    assert any("split or misread" in reason for reason in analysis.review_reasons)


def test_a_scan_missing_a_key_line_needs_review():
    cut = OcrResult("\n".join(line for line in CONTENT["bank_statement"] if "Beginning" not in line), 95.0)
    analysis = analyze_document(make_scanned_pdf("bank_statement"), "application/pdf", "bank_statement", ocr=scripted(cut))
    assert analysis.readability == NEEDS_REVIEW
    assert any("beginning balance" in reason for reason in analysis.review_reasons)


def test_the_completeness_check_accepts_common_alternative_wording():
    text = "Total Earnings   $4,000.00\nTake Home   $3,000.00"
    assert missing_required_lines("pay_stub", text) == []
    assert missing_required_lines("pay_stub", "Net pay: $3,000.00") == ["gross pay"]
    assert missing_required_lines("photo_id", "anything") == []  # no rule for ID cards


def test_the_completeness_check_is_not_applied_to_exact_text_layer_pdfs():
    # A text-layer PDF that lacks a line is simply a different document; only scans can have lines dropped.
    import pymupdf

    document = pymupdf.open()
    document.new_page().insert_text((50, 80), "Gross pay: $4,000.00 " + "Employee Employer pay period earnings statement " * 3)
    content = document.tobytes()
    document.close()
    analysis = analyze_document(content, "application/pdf", "pay_stub")
    assert not any("incomplete" in reason for reason in analysis.review_reasons)
