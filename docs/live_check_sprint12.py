"""A live check of self sign-up and data separation against a REAL running server (not the test client):

    python docs/live_check_sprint12.py

Starts the server (logins ON, real mail OFF) on a throw-away database and proves, over real HTTP with real
cookies: two strangers can sign up; each sees only their own files (not the 120 sample files, not each other's);
guessing someone else's id gives 404; a member's approved message is a preview, never e-mailed; the account
still works after the server is restarted; the admin sees everything.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

PORT = 8767
BASE = f"http://127.0.0.1:{PORT}"
PASSWORD = "a long live-check password"
FILE = {"borrower_id": "x", "name": "Mia Applicant", "stated_monthly_income": 5000, "documented_monthly_income": 5000, "monthly_debt_payments": 1000, "email": "stranger@example.com"}


def make_client():
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    def call(method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(BASE + path, data=data, method=method, headers={"content-type": "application/json"})
        try:
            with opener.open(request, timeout=30) as response:
                raw = response.read()
                return response.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as error:
            raw = error.read()
            try:
                return error.code, json.loads(raw)
            except ValueError:
                return error.code, None

    return call


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)
    if not condition:
        raise SystemExit(1)


def start(env):
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    probe = make_client()
    for _ in range(60):
        try:
            if probe("GET", "/health")[0] == 200:
                return server
        except OSError:
            time.sleep(0.5)
    raise SystemExit("the server did not start")


def main():
    work = Path(tempfile.mkdtemp(prefix="mm12_"))
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{(work / 'live.db').as_posix()}", "MORTGAGEMATE_LLM": "off", "MORTGAGEMATE_MAIL": "file",
           "MORTGAGEMATE_TEST_INBOX": str(work / "inbox"), "MORTGAGEMATE_AUTH": "on"}  # fmt: skip
    env.pop("MORTGAGEMATE_WORKER", None)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True, capture_output=True)
    make_admin = ("from app.auth import Auth; from app.main import store_from_environment; "
                  f"Auth(store_from_environment()).create_user('admin@example.test', 'Live Admin', 'admin', {PASSWORD!r})")  # fmt: skip
    subprocess.run([sys.executable, "-c", make_admin], env=env, check=True)

    server = start(env)
    try:
        ann, bob, admin = make_client(), make_client(), make_client()
        check("a visitor with no account is refused", ann("GET", "/borrowers")[0] == 401)
        status, me = ann("POST", "/auth/signup", {"name": "Ann", "email": "ann@example.test", "password": PASSWORD})
        check("Ann signs up and is logged in as a member", status == 201 and me["role"] == "member" and ann("GET", "/auth/me")[0] == 200)
        check("Bob signs up", bob("POST", "/auth/signup", {"name": "Bob", "email": "bob@example.test", "password": PASSWORD})[0] == 201)
        check("signing up twice with one e-mail is refused", make_client()("POST", "/auth/signup", {"name": "X", "email": "ANN@example.test", "password": PASSWORD})[0] == 409)
        check("nobody can ask to be an admin", make_client()("POST", "/auth/signup", {"name": "E", "email": "e@example.test", "password": PASSWORD, "role": "admin"})[0] == 422)

        check("Ann sees none of the 120 sample files", ann("GET", "/borrowers")[1]["total"] == 0)
        status, anns = ann("POST", "/borrowers", FILE)
        check("Ann creates a file (the server picks its id)", status == 201 and anns["borrower_id"].startswith("D-"))
        status, bobs = bob("POST", "/borrowers", FILE)
        check("Bob creates one too", status == 201)
        check("Ann sees exactly her own file", [b["borrower_id"] for b in ann("GET", "/borrowers")[1]["items"]] == [anns["borrower_id"]])
        check("Ann cannot open Bob's file by guessing its id (404)", ann("GET", f"/borrowers/{bobs['borrower_id']}")[0] == 404)
        check("Ann cannot open a sample file either (404)", ann("GET", "/borrowers/B-001")[0] == 404)

        status, run = bob("POST", f"/borrowers/{bobs['borrower_id']}/agent/run")
        draft_id = run["draft"]["draft_id"]
        check("Ann cannot read Bob's draft (404)", ann("GET", f"/drafts/{draft_id}")[0] == 404)
        check("Ann cannot approve Bob's draft (404)", ann("POST", f"/drafts/{draft_id}/approve", {})[0] == 404)
        check("Bob approves his own draft", bob("POST", f"/drafts/{draft_id}/approve", {})[0] == 200)
        status, outbox = bob("GET", "/outbox")
        check("it is a PREVIEW and was not e-mailed (even to a stranger's address)", status == 200 and outbox[0]["status"] == "preview")
        check("members cannot start the sender", bob("POST", "/outbox/process")[0] == 403)
        check("Ann's outbox is empty", ann("GET", "/outbox")[1] == [])
        check("members cannot list people", ann("GET", "/users")[0] == 403)

        check("the admin logs in", admin("POST", "/auth/login", {"email": "admin@example.test", "password": PASSWORD})[0] == 200)
        check("the admin sees the 120 samples plus both members' files", admin("GET", "/borrowers")[1]["total"] == 122)
    finally:
        server.terminate()
        server.wait()

    # restart the server: accounts and files must survive, and logging in again must work
    server = start(env)
    try:
        ann2 = make_client()
        check("after a restart Ann logs in again with her e-mail and password", ann2("POST", "/auth/login", {"email": "ann@example.test", "password": PASSWORD})[0] == 200)
        check("her file is still there, and only hers", ann2("GET", "/borrowers")[1]["total"] == 1)
    finally:
        server.terminate()
        server.wait()
    print("\nAll live checks passed. Work folder (safe to delete):", work)


if __name__ == "__main__":
    main()
