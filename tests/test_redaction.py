"""Tests for Sprint 6.5 step 1: sensitive numbers must never reach the model.

All the "secrets" below are made up. Several are in the formats real ones come in, because the
point is to prove the PATTERNS work, not to hold anything real.
"""

import random

import pytest
from fastapi.testclient import TestClient

from app.field_extraction import SPECS, build_request_preview, extract_fields
from app.llm import AnthropicLlm, LlmError
from app.main import create_app
from app.redaction import LABELS, count_sensitive, redact
from app.sample_documents import CONTENT, make_pdf
from tests.llm_fakes import FakeLlm, perfect_answer
from tests.test_field_extraction import FakeResponse, FakeSdk, text_of

SECRETS = [
    ("SSN: 123-45-6789", "123-45-6789"),
    ("ssn 123 45 6789", "123 45 6789"),
    ("Social security number: 987654321", "987654321"),
    ("Employee's social security number: XXX-XX-6789", "6789"),
    ("Account number: 1234567890", "1234567890"),
    ("Acct # 000123456789", "000123456789"),
    ("Routing: 021000021", "021000021"),
    ("IBAN GB82 WEST 1234 5698 7654 32", "1234 5698"),
    ("card 4111 1111 1111 1111", "4111"),
    ("paid with 4111111111111111 today", "4111111111111111"),
    ("DL No: S0000000", "S0000000"),
    ("ID number A123-456-789", "A123-456-789"),
    ("Call 555-123-4567", "555-123-4567"),
    ("Call (555) 123 4567", "123 4567"),
    ("write to jane.doe+loan@example.com", "jane.doe+loan@example.com"),
    ("EIN 12-3456789", "12-3456789"),
    ("reference 1234567890123", "1234567890123"),
]

HARMLESS = [
    "Gross pay: $4,200.00",
    "YTD $100,800.00 and net 3310.00",
    "Ending balance: $6,570.45",
    "Pay period: 01/01/2026 - 01/15/2026",
    "Statement period: 12/01/2026 - 12/31/2026",
    "Date of birth: 01/01/1990",
    "Tax year 2025, wages 100800.00, tax 14200.00",
    "Total: 1234567.89",
    "ISO date 2026-01-15",
    "Name: Asha Verma",
    "Hours worked: 80",
    "Box 1 Wages, tips, other compensation: $100,800.00",
]


@pytest.mark.parametrize("line, secret", SECRETS)
def test_each_kind_of_secret_is_removed(line, secret):
    cleaned, report = redact(line)
    assert secret not in cleaned
    assert report.total >= 1
    assert "[REDACTED:" in cleaned


@pytest.mark.parametrize("line", HARMLESS)
def test_amounts_dates_and_names_are_left_alone(line):
    assert redact(line) == (line, redact(line)[1])
    assert redact(line)[1].total == 0


@pytest.mark.parametrize("line, _", SECRETS)
def test_redacting_twice_changes_nothing(line, _):
    once, _report = redact(line)
    twice, again = redact(once)
    assert twice == once
    assert again.total == 0


def test_the_words_around_a_secret_are_kept():
    assert redact("Account number: 1234567890 at Example Bank")[0] == "Account number: [REDACTED:ACCOUNT] at Example Bank"


def test_secrets_are_found_inside_a_long_noisy_document():
    rng = random.Random(7)
    words = ["pay", "balance", "employer", "statement", "Verma", "2026", "$4,200.00", "the", "of"]
    for secret_line, secret in SECRETS:
        filler = lambda: " ".join(rng.choice(words) for _ in range(rng.randint(5, 40)))  # noqa: E731
        text = f"{filler()}\n{secret_line}\n{filler()}\n"
        cleaned, report = redact(text)
        assert secret not in cleaned, secret_line
        assert count_sensitive(cleaned) == 0, secret_line


def test_a_secret_next_to_a_real_amount_does_not_harm_the_amount():
    cleaned, _ = redact("Account number: 1234567890   Gross pay: $4,200.00")
    assert "$4,200.00" in cleaned and "1234567890" not in cleaned


def test_every_label_is_safe_from_the_patterns():
    for label in LABELS.values():
        assert count_sensitive(label) == 0


def test_counts_say_what_was_removed():
    _, report = redact("SSN: 123-45-6789 and call 555-123-4567 and 555-123-4567")
    assert report.as_dict() == {"ssn": 1, "phone": 2}


# ---- the sample documents --------------------------------------------------------
def test_the_w2_and_id_samples_lose_their_numbers_but_keep_their_facts():
    w2, _ = redact(text_of("w2"))
    assert "XXX-XX-0000" not in w2 and "00-0000000" not in w2
    assert "$100,800.00" in w2 and "2025" in w2
    photo, _ = redact(text_of("photo_id"))
    assert "S0000000" not in photo and "Asha Verma" in photo and "01/01/1990" in photo


# ---- nothing sensitive reaches the model ----------------------------------------------
def dirty(doc_type: str) -> str:
    """The sample text plus one of every secret, spread through it."""
    lines = CONTENT[doc_type] + [line for line, _ in SECRETS]
    return "\n".join(lines)


@pytest.mark.parametrize("doc_type", list(SPECS))
def test_the_model_only_ever_sees_redacted_text(doc_type):
    llm = FakeLlm(perfect_answer(doc_type))
    result = extract_fields(dirty(doc_type), doc_type, llm)
    sent = llm.calls[0]["system"] + llm.calls[0]["user"]
    for _line, secret in SECRETS:
        assert secret not in sent, secret
    assert count_sensitive(sent) == 0
    assert sum(result.redactions.values()) >= len(SECRETS) - 3  # a few lines share one match


def test_nothing_from_the_borrower_record_is_in_the_prompt():
    llm = FakeLlm(perfect_answer("pay_stub"))
    extract_fields(text_of("pay_stub"), "pay_stub", llm)
    sent = llm.calls[0]["user"]
    for private in ("Test Person", "5000", "T-1", "doc.pdf"):
        assert private not in sent


def test_grounding_uses_the_text_the_model_actually_saw():
    # The ID number is redacted before sending, so a quote containing it can never be "found".
    answer = perfect_answer("photo_id", full_name=("Asha Verma", "Name: Asha Verma"))
    result = extract_fields(text_of("photo_id"), "photo_id", FakeLlm(answer))
    assert result.status == "ok"
    leaked = perfect_answer("photo_id", full_name=("Asha Verma", "DL No: S0000000"))
    result = extract_fields(text_of("photo_id"), "photo_id", FakeLlm(leaked))
    assert result.fields["full_name"].value is None  # a quote with the real number is not in what we sent


def test_the_sample_documents_still_extract_cleanly_after_redaction():
    for doc_type in SPECS:
        result = extract_fields(text_of(doc_type), doc_type, FakeLlm(perfect_answer(doc_type)))
        assert result.status == "ok", (doc_type, result.reasons)


def test_a_long_document_is_redacted_before_it_is_cut():
    # A secret just before the cut-off must not be half-sent.
    text = "x " * 14990 + "SSN: 123-45-6789 " + "y " * 5000
    preview = build_request_preview(text, "w2")
    assert "123-45-6789" not in preview["user"] and "6789" not in preview["user"]


# ---- the last-line guard in the API wrapper ---------------------------------------------
def test_the_wrapper_refuses_to_send_text_that_still_holds_a_secret():
    sdk = FakeSdk(FakeResponse("{}"))
    with pytest.raises(LlmError, match="refusing to send"):
        AnthropicLlm(client=sdk).complete_json("system", "my ssn is 123-45-6789", {})
    assert sdk.requests == []  # nothing was sent


def test_the_wrapper_sends_clean_text_normally():
    sdk = FakeSdk(FakeResponse("{}"))
    AnthropicLlm(client=sdk).complete_json("system", "Gross pay: $4,200.00", {})
    assert len(sdk.requests) == 1


# ---- the preview shows exactly what would be sent ---------------------------------------
GOOD = {
    "borrower_id": "T-1",
    "name": "Test Person",
    "stated_monthly_income": 5000,
    "documented_monthly_income": 5000,
    "monthly_debt_payments": 1000,
}


def no_ocr(png):
    return ""


def test_the_preview_equals_what_is_really_sent(new_store):
    llm = FakeLlm(perfect_answer("w2"))
    client = TestClient(create_app(store=new_store(), ocr=no_ocr, llm=llm))
    client.post("/borrowers", json=GOOD)
    document_id = client.post(
        "/borrowers/T-1/documents", data={"doc_type": "w2"}, files={"file": ("w.pdf", make_pdf("w2"), "application/pdf")}
    ).json()["document_id"]

    preview = client.get(f"/borrowers/T-1/documents/{document_id}/extract/preview").json()
    assert llm.calls == []  # looking sends nothing
    assert preview["llm_enabled"] is True
    assert preview["redactions"] == {"ssn": 1, "ein": 1}
    assert "XXX-XX-0000" not in preview["user"]

    client.post(f"/borrowers/T-1/documents/{document_id}/extract")
    assert llm.calls[0]["user"] == preview["user"]
    assert llm.calls[0]["system"] == preview["system"]
    assert llm.calls[0]["schema"] == preview["schema"]


def test_the_preview_says_when_the_model_is_off(new_store):
    client = TestClient(create_app(store=new_store(), ocr=no_ocr, llm=None))
    client.post("/borrowers", json=GOOD)
    document_id = client.post(
        "/borrowers/T-1/documents", data={"doc_type": "w2"}, files={"file": ("w.pdf", make_pdf("w2"), "application/pdf")}
    ).json()["document_id"]
    assert client.get(f"/borrowers/T-1/documents/{document_id}/extract/preview").json()["llm_enabled"] is False
    assert client.get("/borrowers/T-1/documents/nope/extract/preview").status_code == 404


# ---- hostile text must not stall the server ----------------------------------------
@pytest.mark.parametrize(
    "hostile",
    ["x" * 100_000, "a@" * 50_000, "1 " * 50_000 + ".5", "ssn " * 25_000, "account 1 " * 9_000, "account 1" + " -" * 50_000, "123 456 " * 12_000],
    ids=["letters", "at-signs", "digits-then-decimal", "ssn-words", "account-words", "dashes", "phone-like"],
)
def test_redaction_stays_fast_on_hostile_text(hostile):
    """Uploaded text is untrusted. A pattern that rescans the same text from every position (quadratic
    time) once took 20 seconds on 60,000 letters; every rule must now be linear."""
    import time

    started = time.perf_counter()
    redact(hostile)
    assert time.perf_counter() - started < 2.0


def test_amounts_with_many_digits_are_still_left_alone():
    assert redact("Balance: $1234567890.50 and 123456789.25")[0] == "Balance: $1234567890.50 and 123456789.25"
    assert "[REDACTED:NUMBER]" in redact("Reference 1234 5678 90")[0]
