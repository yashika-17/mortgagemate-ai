"""The ONLY file that talks to the Claude API.

Everything else in the app asks an "LLM client" for one thing: `complete_json(system, user, schema)`
-> a JSON string. Keeping the real API behind that one method means:
  * tests use a tiny fake that returns pre-written answers (free, instant, repeatable),
  * the rest of the app never sees API details, so changing model or provider touches one file,
  * every possible failure (no internet, rate limit, refusal, cut-off answer) becomes ONE error type,
    `LlmError`, that the caller turns into "a human should look" instead of a crash.

Credentials: the SDK finds them itself (the ANTHROPIC_API_KEY environment variable, or a browser
sign-in made with `ant auth login`). Never put a key in code or in Git.
"""

import os

import anthropic

# The model is a setting, not a constant buried in code: change it without editing Python.
DEFAULT_MODEL = "claude-opus-5-5"
# "low" effort = think briefly. Reading fields out of a short document is not a hard problem,
# so we do not pay for deep thinking. (Measure with app/eval_extraction.py before raising it.)
EFFORT = "low"
MAX_OUTPUT_TOKENS = 4000


class LlmError(RuntimeError):
    """The model could not give us a usable answer. The message says why, in plain words."""


class AnthropicLlm:
    def __init__(self, model: str | None = None, client: anthropic.Anthropic | None = None) -> None:
        self.model = model or os.environ.get("MORTGAGEMATE_MODEL") or DEFAULT_MODEL
        # timeout in seconds; the SDK already retries temporary failures twice by itself.
        self._client = client or anthropic.Anthropic(timeout=60.0)

    def complete_json(self, system: str, user: str, schema: dict) -> str:
        """Ask the model for JSON that matches `schema`; return the JSON text."""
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


def llm_from_environment() -> AnthropicLlm | None:
    """A real client if credentials are configured, otherwise None (extraction is then switched off).

    We only look for the API key variable here. Someone signed in with `ant auth login` can
    set MORTGAGEMATE_USE_LLM=1 to switch it on without a key.
    """
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("MORTGAGEMATE_USE_LLM") == "1":
        return AnthropicLlm()
    return None
