"""Tests for the Borrower class and the JSON loader.

`tmp_path` is a built-in Pytest fixture: a fresh empty temporary folder per test,
so tests can write files without touching the real data.
"""

import json

import pytest

from app.loader import BorrowerDataError, load_borrowers
from app.models import Borrower, InvalidBorrowerError

GOOD = {
    "borrower_id": "B-900",
    "name": "Test Person",
    "stated_monthly_income": 5000,
    "documented_monthly_income": 5000,
    "monthly_debt_payments": 1000,
    "uploaded_documents": ["w2"],
}


def write_json(tmp_path, data):
    path = tmp_path / "borrowers.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


# ---- Borrower ------------------------------------------------------------
def test_borrower_valid():
    assert Borrower(**GOOD).name == "Test Person"


def test_borrower_documents_default_to_empty_list():
    data = {k: v for k, v in GOOD.items() if k != "uploaded_documents"}
    assert Borrower(**data).uploaded_documents == []


@pytest.mark.parametrize("bad_id", ["", " ", "   "])
def test_borrower_blank_id_rejected(bad_id):
    with pytest.raises(InvalidBorrowerError):
        Borrower(**{**GOOD, "borrower_id": bad_id})


@pytest.mark.parametrize("bad_name", ["", " ", "\t"])
def test_borrower_blank_name_rejected(bad_name):
    with pytest.raises(InvalidBorrowerError):
        Borrower(**{**GOOD, "name": bad_name})


# These fail until you write the exercise in app/models.py.
@pytest.mark.parametrize("debt", [-0.01, -1, -2500])
def test_borrower_negative_debt_rejected(debt):
    with pytest.raises(InvalidBorrowerError):
        Borrower(**{**GOOD, "monthly_debt_payments": debt})


def test_borrower_zero_debt_is_fine():
    assert Borrower(**{**GOOD, "monthly_debt_payments": 0}).monthly_debt_payments == 0


# ---- load_borrowers ------------------------------------------------------
def test_loads_the_real_data_file():
    borrowers = load_borrowers()
    assert len(borrowers) == 120
    assert borrowers[0].name == "Asha Verma"
    assert len({b.borrower_id for b in borrowers}) == 120  # every id is unique


def test_loads_good_file(tmp_path):
    assert len(load_borrowers(write_json(tmp_path, [GOOD, {**GOOD, "borrower_id": "B-901"}]))) == 2


def test_empty_list_is_fine(tmp_path):
    assert load_borrowers(write_json(tmp_path, [])) == []


def test_missing_file(tmp_path):
    with pytest.raises(BorrowerDataError, match="not found"):
        load_borrowers(tmp_path / "nope.json")


def test_invalid_json(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{ this is not json", encoding="utf-8")
    with pytest.raises(BorrowerDataError, match="not valid JSON"):
        load_borrowers(path)


@pytest.mark.parametrize("not_a_list", [{}, "text", 42, None])
def test_top_level_must_be_a_list(tmp_path, not_a_list):
    with pytest.raises(BorrowerDataError, match="list"):
        load_borrowers(write_json(tmp_path, not_a_list))


@pytest.mark.parametrize(
    "missing_field",
    ["borrower_id", "name", "stated_monthly_income", "documented_monthly_income", "monthly_debt_payments"],
)
def test_missing_required_field(tmp_path, missing_field):
    entry = {k: v for k, v in GOOD.items() if k != missing_field}
    with pytest.raises(BorrowerDataError, match="entry 1"):
        load_borrowers(write_json(tmp_path, [entry]))


def test_unexpected_extra_field(tmp_path):
    with pytest.raises(BorrowerDataError):
        load_borrowers(write_json(tmp_path, [{**GOOD, "ssn": "000-00-0000"}]))


def test_error_names_the_bad_entry(tmp_path):
    bad = {**GOOD, "name": ""}
    with pytest.raises(BorrowerDataError, match="entry 2"):
        load_borrowers(write_json(tmp_path, [GOOD, bad]))


# ---- found in code review: bad types and duplicates ----------------------
@pytest.mark.parametrize(
    "field_name, bad_value",
    [
        ("monthly_debt_payments", "abc"),
        ("monthly_debt_payments", float("nan")),
        ("monthly_debt_payments", float("inf")),
        ("stated_monthly_income", float("-inf")),
        ("stated_monthly_income", None),
        ("documented_monthly_income", True),
        ("documented_monthly_income", "5000"),
        ("borrower_id", 5),
        ("borrower_id", None),
        ("name", 123),
        ("uploaded_documents", "w2"),
        ("uploaded_documents", [1, 2]),
        ("uploaded_documents", None),
    ],
)
def test_borrower_rejects_wrong_types_and_non_finite_numbers(field_name, bad_value):
    with pytest.raises(InvalidBorrowerError):
        Borrower(**{**GOOD, field_name: bad_value})


def test_stated_income_zero_is_still_allowed():
    # Zero is a real data-entry case that rules.py must flag, not a crash.
    assert Borrower(**{**GOOD, "stated_monthly_income": 0}).stated_monthly_income == 0


def test_duplicate_borrower_ids_rejected(tmp_path):
    with pytest.raises(BorrowerDataError, match="duplicate"):
        load_borrowers(write_json(tmp_path, [GOOD, GOOD]))
