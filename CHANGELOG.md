# Changelog

Format: newest first. One entry per meaningful change.

## Sprint 3
### Added
- FastAPI app (`app/main.py`), Pydantic schemas, in-memory store, document upload with type/size/signature checks.
- `tests/test_api.py`: 198 tests.
### Fixed (Sprint 2 review)
- `Borrower` now rejects wrong types, NaN/infinity, bool-as-number; loader rejects duplicate ids.

## Sprint 2
### Added
- `app/models.py` (Borrower), `app/loader.py`, `app/generate_data.py` (120 fake borrowers), `CODE_WALKTHROUGH.md`.
- `tests/test_rules.py`: 462 parametrized Pytest cases; `pytest.ini`; pytest 9.2.0.

## Sprint 1
### Added
- Business rules (DTI, missing documents, income consistency), synthetic data, report, assert checks.

## Sprint 0
### Added
- Python 3.12 virtual environment (`.venv`, not committed).
- Repository, `.gitignore`, `.env.example`, `requirements.txt`.
- Documentation: README, PROJECT_PLAN, ARCHITECTURE, SPRINT_STATUS,
  LEARNING_NOTES, INTERVIEW_PREPARATION, CHANGELOG.
