"""The ONLY file that talks to an AI service: Claude (Anthropic) or Groq.

Everything else in the app asks an "LLM client" for one thing: `complete_json(system, user, schema)`
-> a JSON string. Keeping the real API behind that one method means:
  * tests use a tiny fake that returns pre-written answers (free, instant, repeatable),
  * the rest of the app never sees API details, so changing model or provider touches one file,
  * every possible failure (no internet, rate limit, refusal, cut-off answer) becomes ONE error type,
    `LlmError`, that the caller turns into "a human should look" instead of a crash.

Which service: MORTGAGEMATE_PROVIDER=anthropic (the default) or groq. Groq runs open models such as
OpenAI's gpt-oss and has a free plan. (Groq is not Grok: Groq keys start with "gsk_".)

Credentials: for Claude the SDK finds them itself (the ANTHROPIC_API_KEY environment variable, or a
browser sign-in made with `ant auth login`); for Groq it is GROQ_API_KEY. Never put a key in code or in Git.
"""

import os
import threading
import time
from pathlib import Path

import anthropic
import httpx

from app.redaction import count_sensitive

# The model is a setting, not a constant buried in code: change it without editing Python.
DEFAULT_MODEL = "claude-opus-5-5"
# "low" effort = think briefly. Reading fields out of a short document is not a hard problem,
# so we do not pay for deep thinking. (Measure with app/eval_extraction.py before raising it.)
EFFORT = "low"
MAX_OUTPUT_TOKENS = 4000

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"  # one of the Groq models that can be FORCED to follow our JSON schema
GROQ_RETRIES = 3        # the free plan allows few requests per minute, so "slow down" answers are normal
GROQ_MAX_WAIT = 30.0    # seconds; if told to wait longer (a daily limit), give up instead of hanging

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
# The only settings read from .env. DATABASE_URL is left out on purpose: the value copied from
# .env.example is a placeholder and would point the app at a database that does not exist.
LLM_SETTINGS = (
    "MORTGAGEMATE_LLM", "MORTGAGEMATE_PROVIDER", "MORTGAGEMATE_MODEL", "ANTHROPIC_API_KEY", "GROQ_API_KEY",
    # Sprint 9b: e-mail settings live in the same git-ignored .env file
    "MORTGAGEMATE_MAIL", "MORTGAGEMATE_SMTP_HOST", "MORTGAGEMATE_SMTP_PORT", "MORTGAGEMATE_SMTP_USER",
    "MORTGAGEMATE_SMTP_PASSWORD", "MORTGAGEMATE_SMTP_FROM", "MORTGAGEMATE_SMTP_SECURITY",
    "MORTGAGEMATE_ALLOWED_DOMAINS", "MORTGAGEMATE_WORKER", "MORTGAGEMATE_WEBHOOK_SECRET",
    "MORTGAGEMATE_LLM_PER_HOUR", "MORTGAGEMATE_AUTH", "MORTGAGEMATE_SIGNUP", "MORTGAGEMATE_CORS_ORIGINS", "MORTGAGEMATE_COOKIE_SECURE",
)  # fmt: skip


class LlmError(RuntimeError):
    """The model could not give us a usable answer. The message says why, in plain words."""


def _refuse_if_sensitive(system: str, user: str) -> None:
    """Last line of defence, whichever service is used. Callers are supposed to redact first, but if a
    secret-looking value is STILL in the text, refuse to send rather than trust every caller was careful."""
    if count_sensitive(system) or count_sensitive(user):
        raise LlmError("refusing to send: the text still contains a sensitive number")


class AnthropicLlm:
    def __init__(self, model: str | None = None, client: anthropic.Anthropic | None = None) -> None:
        self.model = model or os.environ.get("MORTGAGEMATE_MODEL") or DEFAULT_MODEL
        # timeout in seconds; the SDK already retries temporary failures twice by itself.
        self._client = client or anthropic.Anthropic(timeout=60.0)

    def complete_json(self, system: str, user: str, schema: dict) -> str:
        """Ask the model for JSON that matches `schema`; return the JSON text."""
        _refuse_if_sensitive(system, user)
        try:
            response = self._client.beta.messages.create(
                model=self.model,
                max_tokens=MAX_OUTPUT_TOKENS,
                system=system,
                messages=[{"role": "user", "content": user}],
                # Structured outputs: the API itself forces the answer to match this schema.
                output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": schema}},
                # If a safety classifier declines, the API retries on a fallback model by itself.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.RateLimitError:
            raise LlmError("the model service is rate limiting us; try again later") from None
        except anthropic.APIConnectionError:
            raise LlmError("could not reach the model service") from None
        except anthropic.AuthenticationError:
            raise LlmError("the model service rejected our credentials") from None
        except anthropic.APIStatusError as error:
            raise LlmError(f"the model service returned an error (HTTP {error.status_code})") from None

        # Always check WHY the model stopped before trusting the text.
        if response.stop_reason == "refusal":
            raise LlmError("the model declined to read this document")
        if response.stop_reason == "max_tokens":
            raise LlmError("the model's answer was cut off")
        for block in response.content:
            if block.type == "text":
                return block.text
        raise LlmError("the model returned no text")


class GroqLlm:
    """The same one method, answered by a model running at Groq. Plain HTTP, so no extra library is needed."""

    def __init__(self, api_key: str, model: str | None = None, client: httpx.Client | None = None, sleep=time.sleep) -> None:
        self.model = model or os.environ.get("MORTGAGEMATE_MODEL") or DEFAULT_GROQ_MODEL
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._client = client or httpx.Client(timeout=60.0)
        self._sleep = sleep  # tests pass a fake, so they do not really wait

    def complete_json(self, system: str, user: str, schema: dict) -> str:
        _refuse_if_sensitive(system, user)
        response = self._post(
            {
                "model": self.model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "max_completion_tokens": MAX_OUTPUT_TOKENS,
                "reasoning_effort": EFFORT,
                # "strict" = the service itself forces the answer to match the schema.
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "answer", "strict": True, "schema": schema},
                },
            }
        )
        try:
            choice = response.json()["choices"][0]
            finish_reason, text = choice["finish_reason"], choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise LlmError("the model service sent an answer we could not read") from None
        if finish_reason == "length":
            raise LlmError("the model's answer was cut off")
        if finish_reason != "stop" or not text:
            raise LlmError("the model returned no usable text")
        return text

    def _post(self, body: dict) -> httpx.Response:
        for attempt in range(GROQ_RETRIES + 1):
            try:
                response = self._client.post(GROQ_URL, headers=self._headers, json=body)
            except httpx.HTTPError:
                raise LlmError("could not reach the model service") from None
            status = response.status_code
            if status == 200:
                return response
            if status in (401, 403):
                raise LlmError("the model service rejected our credentials")
            if status != 429 and status < 500:
                # Only the number: the service's own message could repeat document text.
                raise LlmError(f"the model service returned an error (HTTP {status})")
            wait = self._seconds_to_wait(response, attempt)
            if attempt == GROQ_RETRIES or wait > GROQ_MAX_WAIT:
                break
            self._sleep(wait)
        if status == 429:
            raise LlmError("the model service is rate limiting us; try again later")
        raise LlmError(f"the model service returned an error (HTTP {status})")

    @staticmethod
    def _seconds_to_wait(response: httpx.Response, attempt: int) -> float:
        """Wait as long as the service asks; if it does not say, wait 2, 4, 8 ... seconds."""
        try:
            return max(0.0, float(response.headers["retry-after"]))
        except (KeyError, ValueError):
            return 2.0 ** (attempt + 1)


def load_llm_settings(path: Path = ENV_FILE) -> None:
    """Copy the AI settings from the .env file into the environment. A value that is already set wins.

    Called only when the server or an evaluation command really starts, never by the tests.
    """
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, equals, value = line.partition("=")
        name, value = name.strip(), value.strip().strip("'\"")
        if equals and value and name in LLM_SETTINGS:
            os.environ.setdefault(name, value)


class BudgetedLlm:
    """Wraps a real model and allows only `per_hour` calls in any rolling hour, shared by everybody.

    A public site lets strangers trigger model calls; without a cap one curious visitor could use up the
    free daily quota (or the owner's money). When the budget is used up the call fails with a plain
    LlmError, which the rest of the app already handles ("the AI is unavailable, here are the policy
    sections / a person checks this file"). Nothing is ever guessed in its place."""

    def __init__(self, inner, per_hour: int, clock=time.monotonic) -> None:
        self._inner, self._per_hour, self._clock = inner, per_hour, clock
        self._calls: list[float] = []
        self._lock = threading.Lock()

    @property
    def model(self) -> str:
        return self._inner.model

    def complete_json(self, system: str, user: str, schema: dict) -> str:
        now = self._clock()
        with self._lock:
            self._calls = [t for t in self._calls if now - t < 3600]
            if len(self._calls) >= self._per_hour:
                raise LlmError("the AI has reached its hourly limit for this site; please try again later")
            self._calls.append(now)
        return self._inner.complete_json(system, user, schema)


def with_budget(llm):
    """MORTGAGEMATE_LLM_PER_HOUR=N caps model calls per hour (default 60). 0 = no cap (only for private use)."""
    if llm is None:
        return None
    try:
        per_hour = int(os.environ.get("MORTGAGEMATE_LLM_PER_HOUR", "60"))
    except ValueError:
        per_hour = 60
    return llm if per_hour <= 0 else BudgetedLlm(llm, per_hour)


def llm_from_environment() -> AnthropicLlm | GroqLlm | None:
    """A real client ONLY if the owner switched the LLM on; otherwise None (nothing leaves this computer).

    Two things must both be true:
      1. MORTGAGEMATE_LLM=on     an explicit choice. Having a key lying around is not consent.
      2. credentials for the service named in MORTGAGEMATE_PROVIDER. We never fall back to the OTHER
         service: which company receives the text is the owner's choice, not ours.
    """
    if os.environ.get("MORTGAGEMATE_LLM", "off").strip().lower() != "on":
        return None
    provider = os.environ.get("MORTGAGEMATE_PROVIDER", "anthropic").strip().lower()
    if provider == "groq":
        key = os.environ.get("GROQ_API_KEY", "").strip()
        return GroqLlm(key) if key else None
    if provider != "anthropic":
        return None  # a typo must not send text to a service the owner did not choose
    try:
        return AnthropicLlm()
    except Exception:  # noqa: BLE001 - e.g. the SDK found no credentials; stay switched off
        return None
