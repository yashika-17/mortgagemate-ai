"""Checking incoming webhooks (Sprint 9).

A WEBHOOK is another system calling OUR web address to say "something happened" (here: "documents
arrived for borrower B-001"). Anyone on the internet can call that address, so we must answer three
questions before believing a call:

  1. IS IT REALLY FROM THEM?   The sender signs the body with a secret we share (HMAC-SHA256). We
                               recompute the signature; a forger without the secret cannot.
  2. IS IT FRESH?              The signed text includes a timestamp. A recording of an old, genuine
                               call (a "replay") is refused when it is older than 5 minutes.
  3. HAVE WE SEEN IT BEFORE?   Senders retry, so the same event can arrive twice. Each event has an id and
                               the database remembers it (store.record_event); a repeat is acknowledged
                               but not handled again. That property is called IDEMPOTENCY.

The signed text is  "<timestamp>.<raw body>"  and the signature header is  "sha256=<hex digest>".
"""

import hashlib
import hmac
import time

MAX_AGE_SECONDS = 300
MAX_BODY_BYTES = 10_000


def sign(secret: str, timestamp: str, body: bytes) -> str:
    """What the sender computes (tests and the demo script use it too)."""
    digest = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def signature_problem(secret: str, timestamp: str | None, signature: str | None, body: bytes, now: float | None = None) -> str | None:
    """Why this call must be refused, or None if it is genuine and fresh."""
    if not timestamp or not signature:
        return "missing signature or timestamp"
    try:
        age = abs((now if now is not None else time.time()) - float(timestamp))
    except ValueError:
        return "the timestamp is not a number"
    if not age <= MAX_AGE_SECONDS:  # written this way so that NaN is refused too
        return "the timestamp is too old or too far in the future"
    # compare_digest takes the same time however many characters match, so an attacker cannot
    # learn the signature one character at a time by measuring how fast we refuse.
    if not hmac.compare_digest(sign(secret, timestamp, body), signature):
        return "the signature does not match"
    return None
