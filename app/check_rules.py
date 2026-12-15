"""Quick self-checks for app/rules.py, using plain `assert`.

`assert <condition>` does nothing if the condition is True and stops the program
with an AssertionError if it is False. In Sprint 2 these move to Pytest.

Run from the project folder:  python -m app.check_rules
"""

from app.rules import calculate_dti, find_missing_documents, is_income_consistent, needs_dti_review

# calculate_dti
assert calculate_dti(2000, 8000) == 0.25
assert calculate_dti(1000, 0) is None
print("ok  calculate_dti")

# needs_dti_review
assert needs_dti_review(0.30) is False
assert needs_dti_review(0.50) is True
assert needs_dti_review(None) is True
print("ok  needs_dti_review")

# find_missing_documents
assert find_missing_documents(["w2", "photo_id"], ["pay_stub", "w2", "photo_id"]) == ["pay_stub"]
assert find_missing_documents(["w2"], ["w2"]) == []
print("ok  find_missing_documents")

# is_income_consistent: YOUR exercise makes these pass
assert is_income_consistent(8500, 8400) is True, "8400 is within 10% of 8500"
assert is_income_consistent(6000, 4900) is False, "4900 is 18% below 6000"
assert is_income_consistent(5000, 5400) is True, "8% ABOVE stated should pass too"
assert is_income_consistent(0, 7200) is False, "stated income of 0 can't be compared"
print("ok  is_income_consistent")

print("\nAll checks passed.")
