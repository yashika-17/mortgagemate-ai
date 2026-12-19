"""Remove sensitive numbers from text BEFORE it can be sent to an outside service (the Claude API).

Real loan documents contain things nobody outside the lender should receive: Social Security
numbers, bank account and routing numbers, card numbers, ID numbers, phone numbers, email addresses.
The extraction step does not need any of them, so we cut them out first and put a short label in
their place, e.g.  "Account number: [REDACTED:ACCOUNT]".

How it works, in simple words: a list of "patterns" (regular expressions) describes what each kind of
secret looks like. We look for every pattern and swap the match for a label. The label is chosen so
that it can never look like a secret itself, which means running the redaction twice changes nothing.

What this does NOT remove, on purpose, because the extraction needs them: people's names, employer
names, dates (including date of birth), and money amounts. See docs/LLM_DATA_HANDLING.md for the
full list of what is and is not sent.

This is a safety net made of patterns, not a guarantee. A secret written in an unusual way (spelled
out in words, split across lines, hidden in an image the OCR misread) can slip through. That is why
the LLM step is off by default and why the safe default for real documents is "do not send".
"""

import re
from collections import Counter
from dataclasses import dataclass, field

# Labels are written "[REDACTED:KIND]" so that no pattern below can ever match a label.
LABELS = {
    "ssn": "[REDACTED:SSN]",
    "card": "[REDACTED:CARD]",
    "account": "[REDACTED:ACCOUNT]",
    "ein": "[REDACTED:EIN]",
    "id_number": "[REDACTED:ID]",
    "phone": "[REDACTED:PHONE]",
    "email": "[REDACTED:EMAIL]",
    "long_number": "[REDACTED:NUMBER]",
}


def _luhn_ok(digits: str) -> bool:
    """The check that real card numbers pass (it catches random long numbers)."""
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


# Each rule: (kind, compiled pattern, which group holds the secret; 0 = the whole match).
# Order matters: the most specific rules run first so a general rule cannot hide a specific one.
RULES = [
    # 123-45-6789, 123 45 6789, and masked forms like XXX-XX-6789.
    ("ssn", re.compile(r"(?<![\w-])[\dXx*]{3}[- ][\dXx*]{2}[- ][\dXx*]{4}(?![\w-])"), 0),
    # "SSN: 123456789" / "Social security number 123456789": nine digits right after the words.
    ("ssn", re.compile(r"(?i)\b(?:ssn|social security(?: number| no\.?)?)\b[^\n\d]{0,30}(\d{9})(?!\d)"), 1),
    # Employer identification number 12-3456789.
    ("ein", re.compile(r"(?<![\w-])\d{2}-\d{7}(?![\w-])"), 0),
    # Labelled account / routing / IBAN / card numbers: the value after the label, whatever its length.
    (
        "account",
        re.compile(
            r"(?i)\b(?:account|acct|routing|aba|iban|card)\b(?: (?:number|no\.?|num))?[ \t]*[:#]?[ \t]*"
            r"([\dXx*][\dXx*\- ]{3,}[\dXx*])"
        ),
        1,
    ),
    # Labelled driver-licence / ID numbers: "DL No: S1234567", "ID number A123-456".
    (
        "id_number",
        re.compile(
            r"(?i)\b(?:dl|d\.l\.|licen[sc]e|id|identification)[ \t]*(?:no\.?|number|num|#)[ \t]*[:#]?[ \t]*"
            r"([A-Z0-9][A-Z0-9\- ]{3,}[A-Z0-9])"
        ),
        1,
    ),
    # (?<![\w.+-]) = only start at the beginning of a name; without it a long run of letters is rescanned from every letter.
    ("email", re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), 0),
    ("phone", re.compile(r"(?<![\d.])(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?![\d])"), 0),
]

# Unlabelled long digit runs (13-19 digits that pass the card check = a card; any other run of 9+
# digits = some account-like number). Handled in code because it needs the Luhn check.
# Found in two steps so the work stays LINEAR on hostile text: first take each whole run of digits
# (single spaces or dashes allowed between them), then decide in code whether it is long enough and
# is not the front of an amount like "123456789.50".
LONG_RUN = re.compile(r"(?<![\d.,$])\d(?:[ -]?\d)*")


@dataclass
class RedactionReport:
    counts: Counter = field(default_factory=Counter)

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    def as_dict(self) -> dict:
        return dict(self.counts)


def redact(text: str) -> tuple[str, RedactionReport]:
    """Return (text with secrets replaced by labels, a count of what was replaced)."""
    report = RedactionReport()

    for kind, pattern, group in RULES:
        label = LABELS[kind]

        def replace(match, kind=kind, group=group, label=label):
            report.counts[kind] += 1
            if group == 0:
                return label
            # Keep the words before the secret ("Account number:"), swap only the secret itself.
            start, end = match.span(group)
            offset = match.start()
            whole = match.group(0)
            return whole[: start - offset] + label + whole[end - offset :]

        text = pattern.sub(replace, text)

    def replace_run(match):
        digits = re.sub(r"\D", "", match.group(0))
        followed_by_decimals = re.match(r"[.,]\d", text_before_run[match.end() : match.end() + 2])
        if len(digits) < 9 or followed_by_decimals:
            return match.group(0)  # too short to be an account-like number, or part of an amount
        kind = "card" if 13 <= len(digits) <= 19 and _luhn_ok(digits) else "long_number"
        report.counts[kind] += 1
        return LABELS[kind]

    text_before_run = text
    text = LONG_RUN.sub(replace_run, text)
    return text, report


def count_sensitive(text: str) -> int:
    """How many secrets are STILL in this text? Used as a last-line guard just before sending."""
    return redact(text)[1].total
