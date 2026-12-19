"""Tests for app/portfolio.py (your exercise).

`make()` builds a Borrower with sensible defaults, so each test only states
what is different. The default borrower has NO problems.
"""

import pytest

from app.loader import load_borrowers
from app.models import Borrower
from app.portfolio import review_flags, summarize
from app.sample_data import REQUIRED_DOCUMENTS


def make(**changes) -> Borrower:
    data = {
        "borrower_id": "T-1",
        "name": "Test Person",
        "stated_monthly_income": 5000,
        "documented_monthly_income": 5000,
        "monthly_debt_payments": 1000,          # DTI 20%
        "uploaded_documents": list(REQUIRED_DOCUMENTS),
    }
    data.update(changes)
    return Borrower(**data)


# ---- review_flags: one borrower -----------------------------------------
def test_clean_file_has_no_flags():
    assert review_flags(make()) == []


def test_high_dti_flag():
    assert review_flags(make(monthly_debt_payments=3000)) == ["DTI needs review"]  # 60%


def test_dti_exactly_at_threshold_is_not_flagged():
    assert review_flags(make(monthly_debt_payments=2150)) == []  # exactly 43%


def test_missing_documents_flag():
    assert review_flags(make(uploaded_documents=["w2"])) == ["missing documents"]


def test_nothing_uploaded_flag():
    assert review_flags(make(uploaded_documents=[])) == ["missing documents"]


def test_income_mismatch_flag():
    assert review_flags(make(documented_monthly_income=4000)) == ["income mismatch"]  # 20% off


def test_small_income_difference_is_fine():
    assert review_flags(make(documented_monthly_income=4600)) == []  # 8% off


def test_zero_stated_income_is_a_mismatch():
    assert review_flags(make(stated_monthly_income=0)) == ["income mismatch"]


def test_zero_documented_income_flags_dti_and_mismatch():
    # DTI can't be calculated (-> needs review) and 0 is far from 5000 (-> mismatch)
    assert review_flags(make(documented_monthly_income=0)) == ["DTI needs review", "income mismatch"]


def test_all_three_flags_in_this_order():
    borrower = make(monthly_debt_payments=4000, uploaded_documents=[], documented_monthly_income=3000)
    assert review_flags(borrower) == ["DTI needs review", "missing documents", "income mismatch"]


# ---- summarize: many borrowers ------------------------------------------
def test_summarize_empty_list():
    assert summarize([]) == {
        "total": 0, "ready": 0, "needs_review": 0,
        "high_dti": 0, "missing_documents": 0, "income_mismatch": 0,
    }


def test_summarize_small_group():
    group = [
        make(),                                                    # ready
        make(),                                                    # ready
        make(monthly_debt_payments=3000),                          # high dti
        make(uploaded_documents=[], documented_monthly_income=3000,  # missing docs + mismatch + dti
             monthly_debt_payments=4000),
        make(uploaded_documents=["w2"]),                           # missing docs
    ]
    assert summarize(group) == {
        "total": 5, "ready": 2, "needs_review": 3,
        "high_dti": 2, "missing_documents": 2, "income_mismatch": 1,
    }


def test_summarize_does_not_change_the_borrowers():
    group = [make(uploaded_documents=["w2"])]
    summarize(group)
    assert group[0].uploaded_documents == ["w2"]


# ---- the real 120 borrowers ---------------------------------------------
def test_ready_plus_needs_review_equals_total():
    result = summarize(load_borrowers())
    assert result["total"] == 120
    assert result["ready"] + result["needs_review"] == result["total"]


def test_real_data_counts_match_flag_by_flag():
    borrowers = load_borrowers()
    result = summarize(borrowers)
    # Count the same things a different way (no dictionary, one flag at a time).
    assert result["high_dti"] == sum("DTI needs review" in review_flags(b) for b in borrowers)
    assert result["missing_documents"] == sum("missing documents" in review_flags(b) for b in borrowers)
    assert result["income_mismatch"] == sum("income mismatch" in review_flags(b) for b in borrowers)
    assert result["ready"] == sum(review_flags(b) == [] for b in borrowers)


@pytest.mark.parametrize("index", range(120))
def test_every_real_borrower_gets_a_list_of_known_flags(index):
    flags = review_flags(load_borrowers()[index])
    assert isinstance(flags, list)
    assert set(flags) <= {"DTI needs review", "missing documents", "income mismatch"}
