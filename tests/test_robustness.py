"""Does the pipeline cope with damaged documents? (Sprint 6.5)

Every case is a SYNTHETIC document (fake person, fake numbers) damaged by app/degrade.py with a fixed
seed. The real Tesseract OCR reads them, so these tests are skipped, with a clear reason, on a machine
where Tesseract is not installed.

What is promised, and tested here:
  * MILD damage still gives the right answer (verdict OK and every key amount intact).
  * MODERATE damage is read right OR flagged OR declared unreadable; never confidently wrong.
  * SEVERE damage is flagged or UNREADABLE.
  * Turned pages (90/180/270 degrees, and the phone's hidden EXIF rotation note) are read upright.
  * Broken files (empty, truncated, locked, blank, garbage) are flagged or unreadable, with a plain reason.
  * A good document uploaded under the wrong type is flagged.
  * The number of "confident but wrong" results is EXACTLY ZERO. That is the one that matters.
"""

import pytest

from app import degrade
from app import eval_pipeline as ev


@pytest.fixture(scope="session")
def results():
    """Run every case ONCE (in parallel; Tesseract is the slow part) and share the results."""
    if not ev.tesseract_available():
        pytest.skip("Tesseract OCR is not installed, so the damaged-scan evaluation cannot run (see README: OCR)")
    cases = ev.build_cases()
    assert len({case.name for case in cases}) == len(cases), "case names must be unique"
    return {result.name: result for result in ev.run_cases(cases)}


DOC_TYPES = ev.DOC_TYPES
KINDS = degrade.DAMAGE_KINDS


def explain(result) -> str:
    return f"{result.name}: {result.outcome} ({result.readability}) reasons={result.reasons} problems={result.problems}"


# ---- the three severity levels -------------------------------------------------
@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("doc_type", DOC_TYPES)
def test_mild_damage_still_gives_the_right_answer(results, doc_type, kind):
    result = results[f"{doc_type}/{kind}/mild"]
    assert result.outcome == "correct", explain(result)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("doc_type", DOC_TYPES)
def test_moderate_damage_is_never_confidently_wrong(results, doc_type, kind):
    result = results[f"{doc_type}/{kind}/moderate"]
    assert result.outcome in ("correct", "flagged", "unreadable"), explain(result)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("doc_type", DOC_TYPES)
def test_severe_damage_is_flagged_or_unreadable(results, doc_type, kind):
    result = results[f"{doc_type}/{kind}/severe"]
    assert result.outcome in ("flagged", "unreadable"), explain(result)


@pytest.mark.parametrize("doc_type", DOC_TYPES)
def test_an_undamaged_document_is_read_correctly(results, doc_type):
    assert results[f"{doc_type}/clean"].outcome == "correct"


# ---- turned pages ---------------------------------------------------------------
@pytest.mark.parametrize("name", ["turned-90", "turned-180", "turned-270", "exif-90", "exif-180", "exif-270"])
@pytest.mark.parametrize("doc_type", DOC_TYPES)
def test_turned_pages_are_read_upright(results, doc_type, name):
    result = results[f"{doc_type}/{name}"]
    assert result.outcome == "correct", explain(result)


# ---- broken files ----------------------------------------------------------------
BROKEN = degrade.broken_files("pay_stub")


@pytest.mark.parametrize("name", sorted(BROKEN))
@pytest.mark.parametrize("doc_type", DOC_TYPES)
def test_broken_files_are_never_accepted_as_ok(results, doc_type, name):
    result = results[f"{doc_type}/broken/{name}"]
    expect = BROKEN[name][2]
    if expect == "readable":  # mislabelled but intact: still read correctly
        assert result.outcome == "correct", explain(result)
    else:
        assert result.outcome in ("flagged", "unreadable"), explain(result)
        assert result.reasons, "a broken file must come with a reason a person can act on"


@pytest.mark.parametrize("real,claimed", [("pay_stub", "bank_statement"), ("bank_statement", "pay_stub"), ("w2", "pay_stub")])
def test_a_good_document_uploaded_as_the_wrong_type_is_flagged(results, real, claimed):
    result = results[f"{real}/uploaded-as-{claimed}"]
    assert result.outcome == "flagged", explain(result)
    assert any(f"uploaded as {claimed}" in reason for reason in result.reasons)


# ---- the promises that hold across everything ---------------------------------------
def test_no_result_is_confident_but_wrong(results):
    wrong = [explain(r) for r in results.values() if r.outcome == "confident_wrong"]
    assert wrong == [], "confident-but-wrong results must be exactly zero:\n" + "\n".join(wrong)


def test_every_unreadable_document_keeps_no_text(results):
    """Never hand garbage downstream: an UNREADABLE document has no text for anything to act on."""
    kept = [r.name for r in results.values() if r.outcome == "unreadable" and r.text_kept]
    assert kept == []


def test_every_document_that_is_not_ok_says_why_in_plain_words(results):
    silent = [r.name for r in results.values() if r.readability != "OK" and not r.reasons]
    assert silent == []
    for r in results.values():
        for reason in r.reasons:
            assert len(reason) > 15 and reason[0].islower() or reason[0].isupper(), reason


def test_the_summary_counts_add_up(results):
    summary = ev.summarise(list(results.values()))
    assert sum(summary["totals"].values()) == summary["total"] == len(results)
    assert summary["totals"]["confident_wrong"] == 0
    assert set(summary["by_group"]) == {"clean", "mild", "moderate", "severe", "turned", "broken", "wrong_type"}


# ---- the damage generator itself (no Tesseract needed) -------------------------------
@pytest.mark.parametrize("kind", KINDS)
def test_damage_is_repeatable(kind):
    assert degrade.damaged_document("pay_stub", kind, 2) == degrade.damaged_document("pay_stub", kind, 2)


@pytest.mark.parametrize("kind", KINDS)
def test_each_level_makes_a_different_picture(kind):
    pictures = {degrade.damaged_document("pay_stub", kind, level)[0] for level in (1, 2, 3)}
    assert len(pictures) == 3


def test_the_seed_changes_the_damage(monkeypatch):
    before = degrade.damaged_document("pay_stub", "noise", 2)
    monkeypatch.setattr(degrade, "SEED", degrade.SEED + 1)
    assert degrade.damaged_document("pay_stub", "noise", 2) != before
