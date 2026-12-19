"""The "contract" every store must keep, tested on every backend (see conftest.py).

If the in-memory store and the database store ever behave differently, a test here fails.
"""

import os
import threading

import pytest

from app.loader import load_borrowers
from app.models import Borrower
from app.store import BorrowerNotFoundError, DuplicateBorrowerError


def person(borrower_id="B-1", **changes) -> Borrower:
    data = {
        "borrower_id": borrower_id,
        "name": "Test Person",
        "stated_monthly_income": 5000.0,
        "documented_monthly_income": 4900.5,
        "monthly_debt_payments": 1000.25,
        "uploaded_documents": [],
    }
    data.update(changes)
    return Borrower(**data)


# ---- add / get -----------------------------------------------------------
def test_add_then_get_returns_equal_borrower(new_store):
    store = new_store()
    store.add(person())
    assert store.get("B-1") == person()


def test_get_unknown_raises(new_store):
    with pytest.raises(BorrowerNotFoundError):
        new_store().get("NOPE")


def test_duplicate_id_raises_and_keeps_the_original(new_store):
    store = new_store()
    store.add(person(name="First"))
    with pytest.raises(DuplicateBorrowerError):
        store.add(person(name="Second"))
    assert store.get("B-1").name == "First"
    assert len(store.all()) == 1


def test_all_keeps_insertion_order(new_store):
    store = new_store()
    ids = ["Z-9", "A-1", "M-5", "B-2"]  # deliberately not alphabetical
    for borrower_id in ids:
        store.add(person(borrower_id))
    assert [b.borrower_id for b in store.all()] == ids


def test_empty_store(new_store):
    assert new_store().all() == []


# ---- add_many: all or nothing ---------------------------------------------
def test_add_many_adds_everyone(new_store):
    store = new_store()
    store.add_many([person("A"), person("B"), person("C")])
    assert [b.borrower_id for b in store.all()] == ["A", "B", "C"]


def test_add_many_with_one_duplicate_adds_nobody(new_store):
    store = new_store()
    store.add(person("B"))
    with pytest.raises(DuplicateBorrowerError):
        store.add_many([person("A"), person("B"), person("C")])
    assert [b.borrower_id for b in store.all()] == ["B"]  # A and C were NOT kept


def test_add_many_with_duplicate_inside_the_batch_adds_nobody(new_store):
    store = new_store()
    with pytest.raises(DuplicateBorrowerError):
        store.add_many([person("A"), person("A")])
    assert store.all() == []


def test_add_many_empty_list_is_fine(new_store):
    store = new_store()
    store.add_many([])
    assert store.all() == []


def test_all_120_real_borrowers_round_trip_exactly(new_store):
    store = new_store()
    original = load_borrowers()
    store.add_many(original)
    assert store.all() == original  # every field of every borrower identical


# ---- data is copied, not shared ---------------------------------------------
def test_changing_the_object_you_passed_in_does_not_change_the_store(new_store):
    store = new_store()
    borrower = person(uploaded_documents=["w2"])
    store.add(borrower)
    borrower.uploaded_documents.append("pay_stub")
    borrower.name = "Changed"
    assert store.get("B-1").uploaded_documents == ["w2"]
    assert store.get("B-1").name == "Test Person"


def test_changing_a_returned_object_does_not_change_the_store(new_store):
    store = new_store()
    store.add(person(uploaded_documents=["w2"]))
    fetched = store.get("B-1")
    fetched.uploaded_documents.append("photo_id")
    assert store.get("B-1").uploaded_documents == ["w2"]


# ---- awkward values survive the round trip ------------------------------------
@pytest.mark.parametrize("name", [
    "José Núñez", "李小龍", "Zoë O'Brien-Smith", 'Quote "Marks"', "Semi;colon -- dash", "Robert'); DROP TABLE borrowers;--",
    "a" * 500, "emoji 🏠", " leading and trailing ",
])
def test_unusual_names_round_trip(new_store, name):
    store = new_store()
    store.add(person(name=name))
    assert store.get("B-1").name == name
    assert len(store.all()) == 1  # the SQL-injection-looking name did not break anything


@pytest.mark.parametrize("value", [0.0, 0.01, 0.1 + 0.2, 1234.56, 99999999.99, 1e-9, 1e12, 7.0 / 3.0])
def test_money_round_trips_exactly(new_store, value):
    store = new_store()
    store.add(person(stated_monthly_income=value, documented_monthly_income=value, monthly_debt_payments=value))
    fetched = store.get("B-1")
    assert fetched.stated_monthly_income == value
    assert fetched.monthly_debt_payments == value


def test_documents_list_with_all_types_round_trips(new_store):
    store = new_store()
    docs = ["pay_stub", "bank_statement", "w2", "photo_id"]
    store.add(person(uploaded_documents=docs))
    assert store.get("B-1").uploaded_documents == docs


# ---- documents -------------------------------------------------------------
def test_add_document_returns_details(new_store):
    store = new_store()
    store.add(person())
    doc = store.add_document("B-1", "w2", "w2.pdf", "application/pdf", b"%PDF-1.4 hello")
    assert (doc.borrower_id, doc.doc_type, doc.filename, doc.content_type) == ("B-1", "w2", "w2.pdf", "application/pdf")
    assert doc.size_bytes == len(b"%PDF-1.4 hello")
    assert doc.content == b"%PDF-1.4 hello"
    assert len(doc.document_id) == 36  # a uuid like "3f2b8c1e-..."


def test_add_document_updates_the_borrower_list_once(new_store):
    store = new_store()
    store.add(person(uploaded_documents=["pay_stub"]))
    store.add_document("B-1", "w2", "a.pdf", "application/pdf", b"%PDF-a")
    store.add_document("B-1", "w2", "b.pdf", "application/pdf", b"%PDF-b")  # same type again
    assert store.get("B-1").uploaded_documents == ["pay_stub", "w2"]
    assert len(store.documents_for("B-1")) == 2


def test_documents_come_back_in_upload_order_with_unique_ids(new_store):
    store = new_store()
    store.add(person())
    for name in ["first", "second", "third"]:
        store.add_document("B-1", "w2", name, "application/pdf", b"%PDF-" + name.encode())
    docs = store.documents_for("B-1")
    assert [d.filename for d in docs] == ["first", "second", "third"]
    assert len({d.document_id for d in docs}) == 3


def test_documents_belong_to_their_own_borrower(new_store):
    store = new_store()
    store.add_many([person("A"), person("B")])
    store.add_document("A", "w2", "a.pdf", "application/pdf", b"%PDF-a")
    assert len(store.documents_for("A")) == 1
    assert store.documents_for("B") == []


def test_file_bytes_survive_exactly(new_store):
    store = new_store()
    store.add(person())
    blob = bytes(range(256)) * 4096  # 1 MB containing every possible byte value, including zeros
    store.add_document("B-1", "w2", "big.pdf", "application/pdf", b"%PDF-" + blob)
    assert store.documents_for("B-1")[0].content == b"%PDF-" + blob


def test_add_document_unknown_borrower_raises(new_store):
    with pytest.raises(BorrowerNotFoundError):
        new_store().add_document("NOPE", "w2", "a.pdf", "application/pdf", b"%PDF-a")


def test_documents_for_unknown_borrower_raises(new_store):
    with pytest.raises(BorrowerNotFoundError):
        new_store().documents_for("NOPE")


# ---- two requests at the same instant ----------------------------------------
def test_ten_simultaneous_creates_of_the_same_id_let_exactly_one_win(new_store):
    store = new_store()
    results = []
    barrier = threading.Barrier(10)  # makes all 10 threads start at the very same moment

    def worker(n):
        barrier.wait()
        try:
            store.add(person("RACE", name=f"thread {n}"))
            results.append("ok")
        except DuplicateBorrowerError:
            results.append("duplicate")

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert results.count("ok") == 1
    assert results.count("duplicate") == 9
    assert len(store.all()) == 1


def test_simultaneous_uploads_of_different_types_are_all_kept(new_store):
    # Ten threads each add a different document type at once; none may be lost.
    store = new_store()
    store.add(person())
    types = ["pay_stub", "bank_statement", "w2", "photo_id"]
    barrier = threading.Barrier(len(types))

    def worker(doc_type):
        barrier.wait()
        store.add_document("B-1", doc_type, f"{doc_type}.pdf", "application/pdf", b"%PDF-x")

    threads = [threading.Thread(target=worker, args=(t,)) for t in types]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(store.get("B-1").uploaded_documents) == sorted(types)
    assert len(store.documents_for("B-1")) == 4


def test_github_actions_really_runs_the_postgres_tests():
    # On GitHub Actions the PostgreSQL tests MUST run. If someone breaks the workflow so
    # TEST_DATABASE_URL disappears, the postgres backend would silently vanish from
    # conftest.py and everything would still look green. This test fails instead.
    if not os.environ.get("GITHUB_ACTIONS"):
        pytest.skip("only checked on GitHub Actions")
    assert os.environ.get("TEST_DATABASE_URL", "").startswith("postgresql")
    from tests.conftest import BACKENDS  # noqa: PLC0415

    assert "postgres" in BACKENDS
