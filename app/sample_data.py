"""Synthetic borrower data for Sprint 1.

Every name and number here is made up. In later sprints this data will come
from a JSON file (Sprint 2), then a database (Sprint 4), then from documents
read by an LLM (Sprint 6).
"""

# The document types a loan file needs before a human underwriter reviews it.
REQUIRED_DOCUMENTS = ["pay_stub", "bank_statement", "w2", "photo_id"]

# A list of dictionaries: one dictionary per borrower.
# Each key (left of the colon) names a field; each value is that field's data.
BORROWERS = [
    {
        "borrower_id": "B-001",
        "name": "Asha Verma",
        "stated_monthly_income": 8500.00,     # what the borrower wrote on the application
        "documented_monthly_income": 8400.00,  # what the pay stub shows
        "monthly_debt_payments": 2100.00,      # car loan + cards + proposed mortgage
        "uploaded_documents": ["pay_stub", "bank_statement", "w2", "photo_id"],
    },
    {
        "borrower_id": "B-002",
        "name": "Daniel Ortiz",
        "stated_monthly_income": 6000.00,
        "documented_monthly_income": 4900.00,
        "monthly_debt_payments": 2950.00,
        "uploaded_documents": ["pay_stub", "photo_id"],
    },
    {
        "borrower_id": "B-003",
        "name": "Mei Chen",
        "stated_monthly_income": 0.00,  # a data-entry mistake we must not crash on
        "documented_monthly_income": 7200.00,
        "monthly_debt_payments": 1800.00,
        "uploaded_documents": ["pay_stub", "bank_statement", "w2"],
    },
]
