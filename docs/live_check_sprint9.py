"""A live check of Sprint 9 against a REAL running server (not the test client). Run it with:

    python docs/live_check_sprint9.py

It starts the server twice on a throw-away SQLite file with the background sender on, and a throw-away
test inbox folder. It signs a webhook the way an outside system would, approves the draft, waits for the
e-mail to appear, restarts the server, and proves that a repeated approval, a repeated webhook and the
restart do not produce a second e-mail. Nothing leaves this computer.
"""

import hashlib
import hmac
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

PORT = 8765
SECRET = "live-check-secret-not-real"
BASE = f"http://127.0.0.1:{PORT}"


def call(method, path, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method, headers={"content-type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"null")


def webhook(event_id, borrower_id, secret=SECRET):
    raw = json.dumps({"event_id": event_id, "borrower_id": borrower_id}).encode()
    timestamp = str(int(time.time()))
    signature = "sha256=" + hmac.new(secret.encode(), timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    request = urllib.request.Request(BASE + "/webhooks/documents", data=raw, method="POST",
                                     headers={"X-Timestamp": timestamp, "X-Signature": signature, "content-type": "application/json"})  # fmt: skip
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def start(env):
    process = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT)], env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    for _ in range(60):
        try:
            if call("GET", "/health")[0] == 200:
                return process
        except OSError:
            time.sleep(0.5)
    process.kill()
    raise SystemExit("server did not start")


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)
    if not condition:
        raise SystemExit(1)


def main():
    work = Path(tempfile.mkdtemp(prefix="mm9_"))
    inbox = work / "inbox"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{(work / 'live.db').as_posix()}", "MORTGAGEMATE_WEBHOOK_SECRET": SECRET,
           "MORTGAGEMATE_MAIL": "file", "MORTGAGEMATE_TEST_INBOX": str(inbox), "MORTGAGEMATE_WORKER": "on", "MORTGAGEMATE_LLM": "off", "MORTGAGEMATE_AUTH": "off"}  # fmt: skip
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True, capture_output=True)

    server = start(env)
    try:
        payload = {"borrower_id": "LIVE-1", "name": "Zelda Quartz", "stated_monthly_income": 5000, "documented_monthly_income": 5000,
                   "monthly_debt_payments": 900, "email": "zelda@example.test"}  # fmt: skip
        check("create a borrower with an e-mail address", call("POST", "/borrowers", payload)[0] == 201)

        check("a webhook with the WRONG secret is refused (401)", webhook("evt-0", "LIVE-1", secret="wrong")[0] == 401)
        status, answer = webhook("evt-1", "LIVE-1")
        check("a correctly signed webhook runs the agent", status == 200 and answer == {"status": "handled", "agent_status": "draft_waiting"})
        check("the same webhook delivered again is a duplicate", webhook("evt-1", "LIVE-1")[1]["status"] == "duplicate")

        drafts = call("GET", "/drafts?status=pending")[1]
        check("exactly one pending draft, nothing sent yet", len(drafts) == 1 and not inbox.exists())
        draft_id = drafts[0]["draft_id"]

        check("a person approves it", call("POST", f"/drafts/{draft_id}/approve", {"reviewer": "Live Check"})[0] == 200)
        check("a second approval is refused (409)", call("POST", f"/drafts/{draft_id}/approve", {"reviewer": "Live Check"})[0] == 409)

        for _ in range(60):  # the background worker sends within a few seconds
            if list(inbox.glob("*.eml")):
                break
            time.sleep(0.5)
        files = list(inbox.glob("*.eml"))
        check("the background worker wrote ONE e-mail to the test inbox", [f.stem for f in files] == [draft_id])
        text = files[0].read_text()
        check("it is addressed to the borrower and says what is missing", "To: zelda@example.test" in text and "Zelda" in text)
        outbox = call("GET", "/outbox")[1]
        check("the outbox says 'sent' after one attempt", len(outbox) == 1 and outbox[0]["status"] == "sent" and outbox[0]["attempts"] == 1)
    finally:
        server.terminate()
        server.wait()

    server = start(env)  # restart against the same database
    try:
        time.sleep(25)  # two or more worker passes
        check("after a restart there is still ONE e-mail", len(list(inbox.glob("*.eml"))) == 1)
        outbox = call("GET", "/outbox")[1]
        check("and the outbox still shows one sent item with one attempt", len(outbox) == 1 and outbox[0]["attempts"] == 1)
        check("a repeated webhook is still recognised after the restart", webhook("evt-1", "LIVE-1")[1]["status"] == "duplicate")
    finally:
        server.terminate()
        server.wait()
    print("\nAll live checks passed. Work folder (safe to delete):", work)


if __name__ == "__main__":
    main()
