"""The Groq client. A fake transport answers instead of the internet: no key, no network, no waiting."""

import json

import httpx
import pytest

from app.llm import GroqLlm, LlmError, llm_from_environment, load_llm_settings

SCHEMA = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}


def ok(content='{"a": 1}', finish="stop"):
    return httpx.Response(200, json={"choices": [{"finish_reason": finish, "message": {"content": content}}]})


def make(*responses):
    """A GroqLlm that receives these responses in order; also returns the requests sent and the waits."""
    queue, requests, waits = list(responses), [], []

    def handler(request):
        requests.append(request)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GroqLlm("fake-key", model="m", client=client, sleep=waits.append), requests, waits


def test_sends_a_strict_schema_request_and_returns_the_text():
    llm, requests, _ = make(ok())
    assert llm.complete_json("sys", "usr", SCHEMA) == '{"a": 1}'
    body = json.loads(requests[0].content)
    assert body["response_format"]["json_schema"] == {"name": "answer", "strict": True, "schema": SCHEMA}
    assert [m["content"] for m in body["messages"]] == ["sys", "usr"]
    assert requests[0].headers["authorization"] == "Bearer fake-key"


def test_waits_as_long_as_the_service_asks_then_succeeds():
    llm, requests, waits = make(httpx.Response(429, headers={"retry-after": "7"}), httpx.Response(503), ok())
    assert llm.complete_json("s", "u", SCHEMA)
    assert waits == [7.0, 4.0] and len(requests) == 3


@pytest.mark.parametrize(
    "responses, message, calls",
    [
        ([httpx.Response(429, headers={"retry-after": "3600"})], "rate limiting", 1),  # a daily limit: do not hang
        ([httpx.Response(429)] * 4, "rate limiting", 4),
        ([httpx.Response(500)] * 4, "HTTP 500", 4),
        ([httpx.Response(401)], "credentials", 1),
        ([httpx.Response(400, json={"error": {"message": "private text"}})], "HTTP 400", 1),
        ([httpx.ConnectError("down")], "could not reach", 1),
        ([ok(finish="length")], "cut off", 1),
        ([ok(content="")], "no usable text", 1),
        ([ok(finish="content_filter")], "no usable text", 1),
        ([httpx.Response(200, text="<html>")], "could not read", 1),
        ([httpx.Response(200, json={"choices": []})], "could not read", 1),
    ],
)
def test_every_failure_becomes_one_plain_error(responses, message, calls):
    llm, requests, _ = make(*responses)
    with pytest.raises(LlmError, match=message) as error:
        llm.complete_json("s", "u", SCHEMA)
    assert len(requests) == calls
    assert "fake-key" not in str(error.value) and "private text" not in str(error.value)


def test_refuses_to_send_sensitive_text():
    llm, requests, _ = make(ok())
    with pytest.raises(LlmError, match="refusing to send"):
        llm.complete_json("s", "my ssn is 123-45-6789", SCHEMA)
    assert requests == []


# --------------------------------------------------------------------------- choosing the service
@pytest.fixture
def clean_env(monkeypatch):
    for name in ("MORTGAGEMATE_LLM", "MORTGAGEMATE_PROVIDER", "MORTGAGEMATE_MODEL", "ANTHROPIC_API_KEY", "GROQ_API_KEY"):
        monkeypatch.setenv(name, "x")   # so monkeypatch restores the original afterwards
        monkeypatch.delenv(name)
    return monkeypatch


@pytest.mark.parametrize(
    "settings, expected",
    [
        ({"MORTGAGEMATE_LLM": "on", "MORTGAGEMATE_PROVIDER": "groq", "GROQ_API_KEY": "k"}, GroqLlm),
        ({"MORTGAGEMATE_LLM": "off", "MORTGAGEMATE_PROVIDER": "groq", "GROQ_API_KEY": "k"}, type(None)),
        ({"MORTGAGEMATE_PROVIDER": "groq", "GROQ_API_KEY": "k"}, type(None)),
        # groq chosen without a groq key must NOT quietly go to Claude, and a typo must go nowhere
        ({"MORTGAGEMATE_LLM": "on", "MORTGAGEMATE_PROVIDER": "groq", "ANTHROPIC_API_KEY": "k"}, type(None)),
        ({"MORTGAGEMATE_LLM": "on", "MORTGAGEMATE_PROVIDER": "grok", "GROQ_API_KEY": "k", "ANTHROPIC_API_KEY": "k"}, type(None)),
    ],
)
def test_the_service_is_the_owners_choice(clean_env, settings, expected):
    for name, value in settings.items():
        clean_env.setenv(name, value)
    assert type(llm_from_environment()) is expected


def test_env_file_gives_only_ai_settings_and_never_overrides(clean_env, tmp_path):
    import os

    clean_env.delenv("DATABASE_URL", raising=False)
    clean_env.setenv("MORTGAGEMATE_LLM", "off")
    file = tmp_path / ".env"
    file.write_text("# note\nMORTGAGEMATE_LLM=on\nGROQ_API_KEY = 'abc'\nANTHROPIC_API_KEY=\nDATABASE_URL=placeholder\n", encoding="utf-8")
    load_llm_settings(file)
    assert os.environ["GROQ_API_KEY"] == "abc" and os.environ["MORTGAGEMATE_LLM"] == "off"
    assert "DATABASE_URL" not in os.environ and "ANTHROPIC_API_KEY" not in os.environ


def test_a_missing_env_file_is_fine(tmp_path):
    load_llm_settings(tmp_path / "nothing")
