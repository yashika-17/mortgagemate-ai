"""A rule-based document classifier: read the text of a document, guess what KIND it is.

"Rule-based" means plain Python, no AI: for each document type we keep a list of
phrases that such a document almost always contains ("gross pay" for a pay stub).
We count how many phrases each type matches and pick the best one.

Why start here instead of with an LLM (Sprint 6)?
  * It is free, instant, and gives the same answer every time (deterministic).
  * It is easy to explain: "we said pay_stub because we found these 4 phrases".
  * It gives us a BASELINE. Later, when an LLM classifies documents, we can measure
    whether it is actually better than this simple version.

The classifier only SUGGESTS a type. A disagreement with what the borrower said the file
is gets FLAGGED for a human; it never rejects a document or decides anything about a loan.
"""

import re
from dataclasses import dataclass, field

UNKNOWN = "unknown"

# phrase -> weight. A strong phrase (3) is nearly unique to one document type; a weak
# phrase (1) helps but also appears in other documents. Phrases are matched on whole
# words, lower case, with extra whitespace squashed, so "Gross   PAY" still matches.
KEYWORDS: dict[str, dict[str, int]] = {
    "pay_stub": {
        "pay stub": 3,
        "earnings statement": 3,
        "gross pay": 3,
        "net pay": 3,
        "pay period": 2,
        "pay date": 2,
        "year to date": 1,
        "ytd": 1,
        "federal withholding": 2,
        "hours worked": 1,
        "employer": 1,
    },
    "bank_statement": {
        "bank statement": 3,
        "account statement": 3,
        "statement period": 2,
        "beginning balance": 3,
        "ending balance": 3,
        "available balance": 2,
        "deposits": 1,
        "withdrawals": 1,
        "account number": 1,
        "checking": 1,
        "savings": 1,
    },
    "w2": {
        "form w-2": 3,
        "form w2": 3,
        "wage and tax statement": 3,
        "wages, tips, other compensation": 3,
        "employer identification number": 2,
        "social security wages": 2,
        "medicare wages": 2,
        "federal income tax withheld": 2,
        "box 1": 1,
        "employee's social security number": 2,
    },
    "photo_id": {
        "driver license": 3,
        "driver's license": 3,
        "identification card": 3,
        "date of birth": 2,
        "dob": 1,
        "expires": 1,
        "issued": 1,
        "height": 1,
        "eyes": 1,
        "class": 1,
        "dl no": 2,
    },
}

# Below this many points the evidence is too thin to name a type at all.
MIN_SCORE = 4
# The winner must beat the runner-up by at least this many points, or the document is
# "ambiguous" (it looks like two types) and a human should look.
MIN_MARGIN = 2


@dataclass
class Classification:
    label: str                      # a doc type, or "unknown"
    confidence: float               # 0.0 to 1.0; see classify_text for how it is computed
    scores: dict[str, int] = field(default_factory=dict)
    matched: list[str] = field(default_factory=list)  # the phrases that voted for `label`


def _normalize(text: str) -> str:
    """Lower-case and squash all runs of whitespace (spaces, tabs, newlines) to one space."""
    return re.sub(r"\s+", " ", text.lower()).strip()


def _find(phrase: str, text: str) -> bool:
    # \b = a word boundary, so "dob" does not match inside "adobe" and "ytd" not inside "xytdz".
    return re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text) is not None


def classify_text(text: str) -> Classification:
    """Guess the document type from its text.

    confidence = (winner's score) / (sum of all scores), then scaled down when the winner's
    score is small. So it is high only when one type clearly dominates AND has real evidence.
    It is a heuristic score for ordering and flagging, NOT a probability.
    """
    normalized = _normalize(text)
    scores: dict[str, int] = {}
    matches: dict[str, list[str]] = {}
    for label, phrases in KEYWORDS.items():
        found = [phrase for phrase in phrases if _find(phrase, normalized)]
        matches[label] = found
        scores[label] = sum(phrases[phrase] for phrase in found)

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    (best_label, best_score), (_, second_score) = ranked[0], ranked[1]
    total = sum(scores.values())

    if best_score < MIN_SCORE or best_score - second_score < MIN_MARGIN:
        # Too little evidence, or two types tie: say "unknown" rather than guess.
        share = best_score / total if total else 0.0
        return Classification(UNKNOWN, round(min(share, 0.5) * 0.5, 2), scores, [])

    share = best_score / total
    evidence = min(best_score / 10, 1.0)  # 10+ points of evidence counts as "plenty"
    return Classification(best_label, round(share * evidence, 2), scores, matches[best_label])
