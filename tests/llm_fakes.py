"""Test helpers for Sprint 6: a fake LLM that returns pre-written answers (no network, no cost)."""

import json

from app.sample_documents import EXPECTED_FIELDS


class FakeLlm:
    """Stands in for AnthropicLlm. `answer` is a dict (sent as JSON), a ready-made string, or an
    exception instance (raised, like a real API failure). It remembers every call it received."""

    model = "fake-model"

    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def complete_json(self, system, user, schema):
        self.calls.append({"system": system, "user": user, "schema": schema})
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer if isinstance(self.answer, str) else json.dumps(self.answer)


def perfect_answer(doc_type: str, confidence: float = 0.95, **changes) -> dict:
    """What a flawless model would answer for the sample document of `doc_type`.

    `changes` replaces whole fields: perfect_answer("pay_stub", gross_pay=(9999.0, "Gross pay: $9,999.00"))
    """
    fields = {}
    for name, (value, quote) in EXPECTED_FIELDS[doc_type].items():
        value, quote = changes.get(name, (value, quote))
        fields[name] = {"value": value, "confidence": confidence if value is not None else 0.0, "evidence": quote}
    return {"fields": fields}


def answer_with(doc_type: str, **overrides) -> dict:
    """Like perfect_answer, but each override is a dict merged into that field's answer."""
    answer = perfect_answer(doc_type)
    for name, patch in overrides.items():
        answer["fields"][name] = {**answer["fields"][name], **patch}
    return answer
