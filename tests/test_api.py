"""Tests for the web API (app/main.py).

TestClient pretends to be a web browser: it sends requests straight into the app,
no real server needed. `client` below is a fresh, EMPTY app for every test, so
tests cannot affect each other. `seeded` has the 120 fake borrowers loaded.

Every test here runs once per storage backend (memory, sqlite, and postgres when
available; see conftest.py), proving the API behaves identically on all of them.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.sample_documents import make_pdf
from app.sample_data import REQUIRED_DOCUMENTS
from app.schemas import DocType
from typing import get_args

# Tiny but real-looking file starts: enough to pass the "magic bytes" check.
PDF = b"%PDF-1.4 fake pdf body"
PNG = b"\x89PNG\r\n\x1a\n" + b"fake png body"
JPEG = b"\xff\xd8\xff\xe0" + b"fake jpeg body"

GOOD = {
    "borrower_id": "T-1",
    "name": "Test Person",
    "stated_monthly_income": 5000,
    "documented_monthly_income": 5000,
    "monthly_debt_payments": 1000,
}


@pytest.fixture
def client(new_store):
    return TestClient(create_app(store=new_store(), ocr=lambda png: ""))  # no real OCR in these tests


@pytest.fixture
def seeded(new_store):
    return TestClient(create_app(seed=True, store=new_store()))


def create(client, **changes):
    return client.post("/borrowers", json={**GOOD, **changes})


def upload(client, borrower_id="T-1", doc_type="w2", content=PDF, content_type="application/pdf", filename="a.pdf"):
    return client.post(
        f"/borrowers/{borrower_id}/documents",
        data={"doc_type": doc_type},
        files={"file": (filename, content, content_type)},
    )


def test_schema_doc_types_match_required_documents():
    # If someone adds a document type in one place and forgets the other, this fails.
    assert set(get_args(DocType)) == set(REQUIRED_DOCUMENTS)


# ---- health --------------------------------------------------------------
def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# ---- create / get borrowers ---------------------------------------------
def test_create_borrower(client):
    response = create(client)
    assert response.status_code == 201
    assert response.json()["borrower_id"] == "T-1"
    assert response.json()["uploaded_documents"] == []


def test_get_borrower_after_create(client):
    create(client)
    response = client.get("/borrowers/T-1")
    assert response.status_code == 200
    assert response.json()["name"] == "Test Person"


def test_get_unknown_borrower_is_404(client):
    response = client.get("/borrowers/NOPE")
    assert response.status_code == 404
    assert "NOPE" in response.json()["detail"]


def test_duplicate_borrower_is_409(client):
    create(client)
    assert create(client).status_code == 409


@pytest.mark.parametrize(
    "changes",
    [
        {"borrower_id": ""},
        {"borrower_id": "x" * 41},
        {"name": ""},
        {"name": "x" * 101},
        {"stated_monthly_income": -1},
        {"documented_monthly_income": -0.01},
        {"monthly_debt_payments": -5},
        {"monthly_debt_payments": "abc"},
        {"monthly_debt_payments": None},
        {"stated_monthly_income": "NaN"},
        {"uploaded_documents": ["tax_return"]},
        {"uploaded_documents": "w2"},
        {"ssn": "000-00-0000"},   # unknown field is refused
    ],
)
def test_create_borrower_rejects_bad_input(client, changes):
    assert create(client, **changes).status_code == 422


@pytest.mark.parametrize("missing", ["borrower_id", "name", "stated_monthly_income",
                                     "documented_monthly_income", "monthly_debt_payments"])
def test_create_borrower_requires_every_field(client, missing):
    body = {k: v for k, v in GOOD.items() if k != missing}
    assert client.post("/borrowers", json=body).status_code == 422


def test_whitespace_only_id_is_rejected_by_our_own_check(client):
    # Pydantic's min_length lets "   " through; Borrower() catches it.
    assert create(client, borrower_id="   ").status_code == 422


def test_zero_stated_income_is_accepted_and_flagged(client):
    create(client, stated_monthly_income=0)
    flags = client.get("/borrowers/T-1/review").json()["flags"]
    assert "income mismatch" in flags


def test_not_json_body_is_422(client):
    assert client.post("/borrowers", content="not json", headers={"content-type": "application/json"}).status_code == 422


# ---- listing, paging, filtering -----------------------------------------
def test_list_empty(client):
    assert client.get("/borrowers").json() == {"total": 0, "limit": 50, "offset": 0, "items": []}


def test_seeded_total(seeded):
    assert seeded.get("/borrowers").json()["total"] == 120


@pytest.mark.parametrize("limit, offset, expected_count", [
    (10, 0, 10), (50, 0, 50), (200, 0, 120), (10, 115, 5), (10, 120, 0), (10, 500, 0), (1, 0, 1),
])
def test_paging(seeded, limit, offset, expected_count):
    body = seeded.get("/borrowers", params={"limit": limit, "offset": offset}).json()
    assert len(body["items"]) == expected_count
    assert body["total"] == 120


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 201}, {"limit": -1}, {"offset": -1}, {"limit": "x"}])
def test_paging_rejects_bad_values(seeded, params):
    assert seeded.get("/borrowers", params=params).status_code == 422


def test_pages_do_not_overlap(seeded):
    first = seeded.get("/borrowers", params={"limit": 60, "offset": 0}).json()["items"]
    second = seeded.get("/borrowers", params={"limit": 60, "offset": 60}).json()["items"]
    ids = [b["borrower_id"] for b in first + second]
    assert len(ids) == len(set(ids)) == 120


def test_filter_needs_review_counts_match_summary(seeded):
    summary = seeded.get("/summary").json()
    review = seeded.get("/borrowers", params={"needs_review": "true", "limit": 200}).json()
    ready = seeded.get("/borrowers", params={"needs_review": "false", "limit": 200}).json()
    assert review["total"] == summary["needs_review"] == 60
    assert ready["total"] == summary["ready"] == 60


# ---- document upload -----------------------------------------------------
@pytest.mark.parametrize("content, content_type, filename", [
    (PDF, "application/pdf", "a.pdf"),
    (PNG, "image/png", "a.png"),
    (JPEG, "image/jpeg", "a.jpg"),
])
def test_upload_accepts_pdf_png_jpeg(client, content, content_type, filename):
    create(client)
    response = upload(client, content=content, content_type=content_type, filename=filename)
    assert response.status_code == 201
    body = response.json()
    assert body["size_bytes"] == len(content)
    assert body["doc_type"] == "w2"
    assert "content" not in body  # file bytes are never sent back


def test_upload_updates_the_borrower_document_list(client):
    create(client)
    upload(client, doc_type="w2")
    assert client.get("/borrowers/T-1").json()["uploaded_documents"] == ["w2"]


def test_upload_same_type_twice_keeps_one_entry_but_two_files(client):
    create(client)
    upload(client)
    upload(client)
    assert client.get("/borrowers/T-1").json()["uploaded_documents"] == ["w2"]
    assert len(client.get("/borrowers/T-1/documents").json()) == 2


def test_uploading_everything_clears_missing_documents(client):
    create(client)
    assert len(client.get("/borrowers/T-1/review").json()["missing_documents"]) == 4
    for doc_type in REQUIRED_DOCUMENTS:
        assert upload(client, doc_type=doc_type).status_code == 201
    assert client.get("/borrowers/T-1/review").json()["missing_documents"] == []


def test_upload_unknown_borrower_is_404(client):
    assert upload(client, borrower_id="NOPE").status_code == 404


@pytest.mark.parametrize("doc_type", ["tax_return", "", "W2", "pay stub"])
def test_upload_bad_doc_type_is_422(client, doc_type):
    create(client)
    assert upload(client, doc_type=doc_type).status_code == 422


@pytest.mark.parametrize("content_type", ["text/plain", "application/zip", "image/gif", "application/x-msdownload", ""])
def test_upload_wrong_content_type_is_415(client, content_type):
    create(client)
    assert upload(client, content_type=content_type).status_code == 415


def test_upload_lying_about_type_is_415(client):
    # Says PDF, but the bytes are a PNG.
    create(client)
    assert upload(client, content=PNG, content_type="application/pdf").status_code == 415


def test_upload_executable_disguised_as_pdf_is_415(client):
    create(client)
    assert upload(client, content=b"MZ\x90\x00 evil program", content_type="application/pdf").status_code == 415


def test_upload_empty_file_is_400(client):
    create(client)
    assert upload(client, content=b"").status_code == 400


def test_upload_exactly_5mb_ok_and_one_byte_more_rejected(client):
    create(client)
    limit = 5 * 1024 * 1024
    assert upload(client, content=PDF + b"0" * (limit - len(PDF))).status_code == 201
    assert upload(client, content=PDF + b"0" * (limit - len(PDF) + 1)).status_code == 413


@pytest.mark.parametrize("filename, expected", [
    ("../../etc/passwd.pdf", "passwd.pdf"),
    ("C:\\Users\\x\\evil.pdf", "evil.pdf"),
    ("normal.pdf", "normal.pdf"),
    ("a/b/c.pdf", "c.pdf"),
])
def test_upload_filename_is_cleaned(client, filename, expected):
    create(client)
    assert upload(client, filename=filename).json()["filename"] == expected


def test_upload_missing_file_is_422(client):
    create(client)
    assert client.post("/borrowers/T-1/documents", data={"doc_type": "w2"}).status_code == 422


def test_list_documents(client):
    create(client)
    upload(client, doc_type="w2")
    upload(client, doc_type="photo_id", content=PNG, content_type="image/png", filename="id.png")
    docs = client.get("/borrowers/T-1/documents").json()
    assert [d["doc_type"] for d in docs] == ["w2", "photo_id"]
    assert len({d["document_id"] for d in docs}) == 2  # unique ids


def test_list_documents_unknown_borrower_is_404(client):
    assert client.get("/borrowers/NOPE/documents").status_code == 404


# ---- review and summary --------------------------------------------------
def test_review_clean_borrower(client):
    create(client)
    for doc_type in REQUIRED_DOCUMENTS:
        upload(client, doc_type=doc_type, content=make_pdf(doc_type))  # real, readable documents
    body = client.get("/borrowers/T-1/review").json()
    assert body["flags"] == []
    assert body["needs_human_review"] is False
    assert body["dti"] == pytest.approx(0.2)
    assert "human" in body["note"]


def test_review_problem_borrower(client):
    create(client, monthly_debt_payments=4000, documented_monthly_income=3000)
    body = client.get("/borrowers/T-1/review").json()
    assert body["flags"] == ["DTI needs review", "missing documents", "income mismatch"]
    assert body["needs_human_review"] is True


def test_review_dti_is_null_when_documented_income_is_zero(client):
    create(client, documented_monthly_income=0)
    assert client.get("/borrowers/T-1/review").json()["dti"] is None


def test_review_unknown_borrower_is_404(client):
    assert client.get("/borrowers/NOPE/review").status_code == 404


def test_summary_empty(client):
    assert client.get("/summary").json()["total"] == 0


def test_summary_seeded_matches_known_numbers(seeded):
    assert seeded.get("/summary").json() == {
        "total": 120, "ready": 60, "needs_review": 60,
        "high_dti": 29, "missing_documents": 28, "income_mismatch": 24,
    }


def test_summary_changes_after_upload(seeded):
    before = seeded.get("/summary").json()["missing_documents"]
    # B-002 (Daniel Ortiz) is missing bank_statement and w2.
    seeded.post("/borrowers/B-002/documents", data={"doc_type": "w2"}, files={"file": ("w.pdf", PDF, "application/pdf")})
    seeded.post("/borrowers/B-002/documents", data={"doc_type": "bank_statement"}, files={"file": ("b.pdf", PDF, "application/pdf")})
    assert seeded.get("/summary").json()["missing_documents"] == before - 1


# ---- every one of the 120 real borrowers works through the API ------------
@pytest.mark.parametrize("number", range(1, 121))
def test_each_seeded_borrower_can_be_fetched_and_reviewed(seeded, number):
    borrower_id = f"B-{number:03d}"
    assert seeded.get(f"/borrowers/{borrower_id}").status_code == 200
    review = seeded.get(f"/borrowers/{borrower_id}/review").json()
    assert review["needs_human_review"] is bool(review["flags"])


# ---- separate apps do not share data -------------------------------------
def test_fresh_apps_are_independent():
    one, two = TestClient(create_app()), TestClient(create_app())
    create(one)
    assert two.get("/borrowers").json()["total"] == 0
