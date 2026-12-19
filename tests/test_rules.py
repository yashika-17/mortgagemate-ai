"""Pytest suite for app/rules.py: 100+ cases, edge cases included.

`@pytest.mark.parametrize` runs ONE test function once per row of a table.
Each row is a separate test result, so a failure tells you exactly which input broke.

Run from the project folder:  python -m pytest -v
"""

import pytest

from app.rules import (
    DTI_REVIEW_THRESHOLD,
    calculate_dti,
    find_missing_documents,
    is_income_consistent,
    needs_dti_review,
)

REQUIRED = ["pay_stub", "bank_statement", "w2", "photo_id"]


# --------------------------------------------------------------------------
# calculate_dti
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "debt, income, expected",
    [
        (2000, 8000, 0.25),
        (0, 5000, 0.0),            # no debt at all
        (5000, 5000, 1.0),         # debt equals income
        (10000, 5000, 2.0),        # debt bigger than income
        (1, 1, 1.0),
        (2150, 5000, 0.43),        # exactly the review threshold
        (0.01, 100, 0.0001),       # tiny amounts
        (1_000_000, 4_000_000, 0.25),  # huge amounts
        (1234.56, 7890.12, 1234.56 / 7890.12),
        (500, 0.01, 50000.0),      # income of one cent: still valid, ratio enormous
    ],
)
def test_calculate_dti_normal_cases(debt, income, expected):
    assert calculate_dti(debt, income) == pytest.approx(expected)


@pytest.mark.parametrize(
    "income",
    [0, 0.0, -1, -0.01, -5000, -1_000_000],
)
def test_calculate_dti_returns_none_when_income_is_zero_or_negative(income):
    assert calculate_dti(2000, income) is None


@pytest.mark.parametrize("debt", [0, 100, 99999])
def test_calculate_dti_zero_income_never_crashes(debt):
    # The whole point of the guard: no ZeroDivisionError, whatever the debt is.
    assert calculate_dti(debt, 0) is None


# Sweep: income 5000, debt 0..4900 in steps of 100 -> ratio must equal debt/5000.
@pytest.mark.parametrize("debt", range(0, 5000, 100))
def test_calculate_dti_sweep(debt):
    assert calculate_dti(debt, 5000) == pytest.approx(debt / 5000)


# --------------------------------------------------------------------------
# needs_dti_review
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "dti, expected",
    [
        (None, True),                          # missing -> a human looks
        (0.0, False),
        (0.10, False),
        (0.25, False),
        (0.42, False),
        (0.43, False),                         # exactly at threshold: NOT over it
        (DTI_REVIEW_THRESHOLD, False),
        (0.4300001, True),                     # just over
        (0.44, True),
        (0.50, True),
        (1.0, True),
        (2.5, True),
        (-0.1, False),                         # negative ratio is odd data; rule only checks "over"
    ],
)
def test_needs_dti_review(dti, expected):
    assert needs_dti_review(dti) is expected


# --------------------------------------------------------------------------
# find_missing_documents
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "uploaded, required, expected",
    [
        ([], [], []),                                              # nothing required
        (["w2"], [], []),                                          # nothing required, extras uploaded
        ([], ["w2"], ["w2"]),
        (["w2"], ["w2"], []),
        (["w2", "w2"], ["w2"], []),                                # duplicate upload
        ([], REQUIRED, REQUIRED),                                  # nothing uploaded
        (REQUIRED, REQUIRED, []),                                  # everything uploaded
        (list(reversed(REQUIRED)), REQUIRED, []),                  # order doesn't matter
        (["pay_stub"], REQUIRED, ["bank_statement", "w2", "photo_id"]),
        (["bank_statement"], REQUIRED, ["pay_stub", "w2", "photo_id"]),
        (["w2"], REQUIRED, ["pay_stub", "bank_statement", "photo_id"]),
        (["photo_id"], REQUIRED, ["pay_stub", "bank_statement", "w2"]),
        (["pay_stub", "w2"], REQUIRED, ["bank_statement", "photo_id"]),
        (["bank_statement", "photo_id"], REQUIRED, ["pay_stub", "w2"]),
        (["pay_stub", "bank_statement", "w2"], REQUIRED, ["photo_id"]),
        (["bank_statement", "w2", "photo_id"], REQUIRED, ["pay_stub"]),
        (["tax_return"], REQUIRED, REQUIRED),                      # irrelevant upload
        (["tax_return"] + REQUIRED, REQUIRED, []),                 # extras are fine
        (["W2"], ["w2"], ["w2"]),                                  # case-sensitive: "W2" != "w2"
        ([" w2"], ["w2"], ["w2"]),                                 # stray space is a different string
        (["w2"], ["w2", "w2"], []),                                # duplicate in required list
    ],
)
def test_find_missing_documents(uploaded, required, expected):
    assert find_missing_documents(uploaded, required) == expected


def test_find_missing_documents_keeps_required_order():
    assert find_missing_documents([], ["c", "a", "b"]) == ["c", "a", "b"]


def test_find_missing_documents_does_not_modify_its_inputs():
    uploaded, required = ["w2"], list(REQUIRED)
    find_missing_documents(uploaded, required)
    assert uploaded == ["w2"]
    assert required == REQUIRED


# Every possible subset of the 4 required documents (2**4 = 16 combinations):
# the missing list must be exactly the documents NOT in the subset.
@pytest.mark.parametrize("mask", range(16))
def test_find_missing_documents_every_subset(mask):
    uploaded = [doc for i, doc in enumerate(REQUIRED) if mask & (1 << i)]
    expected = [doc for doc in REQUIRED if doc not in uploaded]
    assert find_missing_documents(uploaded, REQUIRED) == expected


# --------------------------------------------------------------------------
# is_income_consistent
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "stated, documented, expected",
    [
        (8500, 8400, True),        # from the docstring
        (6000, 4900, False),       # from the docstring
        (5000, 5400, True),        # 8% ABOVE stated passes too
        (0, 7200, False),          # from the docstring
        (5000, 5000, True),        # identical
        (1000, 900, True),         # exactly 10% below: boundary is inclusive
        (1000, 1100, True),        # exactly 10% above
        (1000, 899, False),        # just past 10% below
        (1000, 1101, False),       # just past 10% above
        (1000, 0, False),          # documented 0: 100% off
        (1000, 2000, False),       # double
        (1000, 500, False),        # half
        (-1000, 1000, False),      # negative stated income is invalid
        (-1, -1, False),           # negative both: still invalid
        (0, 0, False),             # both zero: nothing to compare
        (0.01, 0.01, True),        # one cent, identical
        (1, 1, True),
        (1, 2, False),
        (1_000_000, 1_050_000, True),
        (1_000_000, 1_200_000, False),
        (8500.50, 8400.25, True),  # decimals
        (3333.33, 3000.00, True),  # 10.0% off, rounding-safe
        (3333.33, 2900.00, False),
    ],
)
def test_is_income_consistent_examples(stated, documented, expected):
    assert is_income_consistent(stated, documented) is expected


@pytest.mark.parametrize(
    "stated, documented, tolerance, expected",
    [
        (1000, 1000, 0.0, True),     # zero tolerance: only exact match
        (1000, 1001, 0.0, False),
        (1000, 1050, 0.05, True),    # tight tolerance, on the edge
        (1000, 1051, 0.05, False),
        (1000, 1200, 0.20, True),    # loose tolerance, on the edge
        (1000, 1201, 0.20, False),
        (1000, 100, 1.0, True),      # 100% tolerance: anything up to 90% off passes
        (1000, 2000, 1.0, True),     # +100% is exactly the limit
        (0, 1000, 1.0, False),       # stated 0 is still invalid, whatever the tolerance
    ],
)
def test_is_income_consistent_custom_tolerance(stated, documented, tolerance, expected):
    assert is_income_consistent(stated, documented, tolerance) is expected


# Sweep: for several stated incomes, move documented income from -30% to +30% in 1% steps.
# The expected answer is computed WITHOUT using the function: a deviation of
# 10 percent or less must pass, anything more must fail.
@pytest.mark.parametrize("stated", [1000, 2500, 5000, 7300, 12000])
@pytest.mark.parametrize("pct", range(-30, 31))
def test_is_income_consistent_sweep(stated, pct):
    documented = stated * (100 + pct) // 100  # whole numbers only, so no float noise
    assert is_income_consistent(stated, documented) is (abs(pct) <= 10)


# --------------------------------------------------------------------------
# Rules working together on one loan file (what report.py does)
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "debt, income, expect_review",
    [
        (2100, 8400, False),   # 25.0%
        (2950, 4900, True),    # 60.2%
        (1800, 7200, False),   # 25.0%
        (0, 0, True),          # no income at all -> dti None -> human review
    ],
)
def test_dti_then_review_pipeline(debt, income, expect_review):
    assert needs_dti_review(calculate_dti(debt, income)) is expect_review
