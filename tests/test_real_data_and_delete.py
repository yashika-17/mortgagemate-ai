"""Real documents stay private, and a document can be deleted completely (Sprint 6.5)."""

import shutil
import subprocess
from pathlib import Path

import pytest

from app import eval_pipeline as ev
from app.page_reader import OcrResult
from app.sample_documents import CONTENT, make_pdf, make_png
from tests.test_documents import GOOD, client, upload  # noqa: F401  (client is a fixture)

ROOT = Path(__file__).resolve().parent.parent
needs_git = pytest.mark.skipif(shutil.which("git") is None or not (ROOT / ".git").exists(), reason="git or the repository folder is not available")


# ---- data/real is never committed -------------------------------------------------
@needs_git
@pytest.mark.parametrize("path", ["data/real/passport.pdf", "data/real/pay_stub/jan.png", "data/real/reports/report.md", "data/real/notes.txt"])
def test_anything_put_in_data_real_is_ignored_by_git(path):
    result = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
    assert result.returncode == 0, f"{path} would be committed!"


@needs_git
def test_only_the_readme_of_data_real_is_tracked():
    tracked = subprocess.run(["git", "ls-files", "data/real"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    assert set(tracked) <= {"data/real/README.md"}


@needs_git
def test_the_readme_itself_is_not_ignored():
    assert subprocess.run(["git", "check-ignore", "-q", "data/real/README.md"], cwd=ROOT).returncode == 1


def test_the_folder_explains_itself():
    text = (ROOT / "data" / "real" / "README.md").read_text(encoding="utf-8")
    assert "ignored by Git" in text and "DELETE /borrowers" in text


# ---- the report over a local folder ---------------------------------------------------
def test_folder_report_uses_hashed_ids_not_file_names(tmp_path):
    (tmp_path / "pay_stub").mkdir()
    (tmp_path / "pay_stub" / "my_secret_payslip.pdf").write_bytes(make_pdf("pay_stub"))
    (tmp_path / "bank.png").write_bytes(make_png("bank_statement"))
    (tmp_path / "notes.txt").write_text("not a document")
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "old.pdf").write_bytes(make_pdf("w2"))  # earlier reports are never re-read

    ocr = lambda png: OcrResult("\n".join(CONTENT["bank_statement"]), 96.0)  # noqa: E731
    rows = ev.run_folder(tmp_path, ocr=ocr)
    markdown = ev.render_folder_markdown(rows)

    assert len(rows) == 2
    assert all(row["id"].startswith("doc-") for row in rows)
    assert "my_secret_payslip" not in markdown and "bank.png" not in markdown
    assert {row["readability"] for row in rows} <= {"OK", "NEEDS_REVIEW", "UNREADABLE"}
    assert "cannot be counted here" in markdown  # honest: no answer key for real documents


def test_the_same_file_always_gets_the_same_id(tmp_path):
    path = tmp_path / "a.pdf"
    path.write_bytes(b"x")
    assert ev.anonymous_id(path) == ev.anonymous_id(path)


# ---- deleting a document -----------------------------------------------------------------
def test_delete_removes_the_document_its_text_and_its_fields(client):
    client.post("/borrowers", json=GOOD)
    document = upload(client, "pay_stub", make_pdf("pay_stub")).json()
    doc_id = document["document_id"]
    assert client.get(f"/borrowers/T-1/documents/{doc_id}/text").json()["text"]

    assert client.delete(f"/borrowers/T-1/documents/{doc_id}").status_code == 204

    assert client.get("/borrowers/T-1/documents").json() == []
    assert client.get(f"/borrowers/T-1/documents/{doc_id}/text").status_code == 404
    assert client.get(f"/borrowers/T-1/documents/{doc_id}/fields").status_code == 404
    assert "pay_stub" not in client.get("/borrowers/T-1").json()["uploaded_documents"]


def test_deleting_one_of_two_documents_of_a_type_keeps_the_type_on_file(client):
    client.post("/borrowers", json=GOOD)
    first = upload(client, "pay_stub", make_pdf("pay_stub")).json()["document_id"]
    second = upload(client, "pay_stub", make_pdf("pay_stub")).json()["document_id"]
    client.delete(f"/borrowers/T-1/documents/{first}")
    assert [d["document_id"] for d in client.get("/borrowers/T-1/documents").json()] == [second]
    assert "pay_stub" in client.get("/borrowers/T-1").json()["uploaded_documents"]


def test_deleting_an_unknown_document_or_borrower_is_a_404(client):
    client.post("/borrowers", json=GOOD)
    assert client.delete("/borrowers/T-1/documents/not-a-real-id").status_code == 404
    assert client.delete("/borrowers/NOPE/documents/whatever").status_code == 404


def test_deleting_twice_is_a_404_the_second_time(client):
    client.post("/borrowers", json=GOOD)
    doc_id = upload(client, "w2", make_pdf("w2")).json()["document_id"]
    assert client.delete(f"/borrowers/T-1/documents/{doc_id}").status_code == 204
    assert client.delete(f"/borrowers/T-1/documents/{doc_id}").status_code == 404


def test_delete_leaves_other_documents_alone(client):
    client.post("/borrowers", json=GOOD)
    keep = upload(client, "w2", make_pdf("w2")).json()["document_id"]
    drop = upload(client, "pay_stub", make_pdf("pay_stub")).json()["document_id"]
    client.delete(f"/borrowers/T-1/documents/{drop}")
    assert client.get(f"/borrowers/T-1/documents/{keep}/text").status_code == 200
    assert client.get("/borrowers/T-1").json()["uploaded_documents"].count("w2") == 1


def test_readability_is_returned_by_the_api(client):
    client.post("/borrowers", json=GOOD)
    body = upload(client, "pay_stub", make_pdf("pay_stub")).json()
    assert body["readability"] == "OK" and isinstance(body["quality"], dict)
    broken = upload(client, "w2", b"%PDF-1.4 this is not really a pdf").json()
    assert broken["readability"] == "UNREADABLE" and broken["review_reasons"]
