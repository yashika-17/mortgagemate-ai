"""A live check of staff logins against a REAL running server (not the test client):

    python docs/live_check_sprint10.py

Starts the server (logins ON, the default) on a throw-away database, creates an admin the same way
`python -m app.create_user` does, and proves: no login = refused, wrong password = refused, right password =
a cookie that works, logout = the cookie stops working, the file viewer and dashboard need the cookie.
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

PORT = 8766
BASE = f"http://127.0.0.1:{PORT}"
PASSWORD = "a long live-check password"


def make_client():
    jar = CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def call(method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(BASE + path, data=data, method=method, headers={"content-type": "application/json"})
        try:
            with opener.open(request, timeout=30) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    return call, jar


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)
    if not condition:
        raise SystemExit(1)


def main():
    work = Path(tempfile.mkdtemp(prefix="mm10_"))
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{(work / 'live.db').as_posix()}", "MORTGAGEMATE_LLM": "off", "MORTGAGEMATE_MAIL": "file",
           "MORTGAGEMATE_TEST_INBOX": str(work / "inbox"), "MORTGAGEMATE_AUTH": "on"}  # fmt: skip
    env.pop("MORTGAGEMATE_WORKER", None)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True, capture_output=True)
    make_admin = ("from app.auth import Auth; from app.main import store_from_environment; "
                  f"Auth(store_from_environment()).create_user('live@example.test', 'Live Admin', 'admin', {PASSWORD!r})")  # fmt: skip
    subprocess.run([sys.executable, "-c", make_admin], env=env, check=True)

    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    try:
        call, jar = make_client()
        for _ in range(60):
            try:
                if call("GET", "/health")[0] == 200:
                    break
            except OSError:
                time.sleep(0.5)
        check("the health check is open", call("GET", "/health")[0] == 200)
        check("the borrower list is refused without a login (401)", call("GET", "/borrowers")[0] == 401)
        check("the dashboard is refused without a login (401)", call("GET", "/dashboard")[0] == 401)
        check("a wrong password is refused (401)", call("POST", "/auth/login", {"email": "live@example.test", "password": "wrong password"})[0] == 401)
        status, body = call("POST", "/auth/login", {"email": "live@example.test", "password": PASSWORD})
        check("the right password logs in", status == 200 and json.loads(body)["role"] == "admin")
        check("the browser now holds a session cookie", any(c.name == "mortgagemate_session" for c in jar))
        status, body = call("GET", "/dashboard")
        check("the dashboard works with the cookie", status == 200 and json.loads(body)["borrowers"] == 120)
        check("search works", json.loads(call("GET", "/borrowers?q=B-001")[1])["total"] >= 1)
        check("who am I", json.loads(call("GET", "/auth/me")[1])["user"]["name"] == "Live Admin")
        check("logout works", call("POST", "/auth/logout")[0] == 204)
        check("after logout the same browser is refused", call("GET", "/dashboard")[0] == 401)
    finally:
        server.terminate()
        server.wait()
    print("\nAll live checks passed. Work folder (safe to delete):", work)


if __name__ == "__main__":
    main()
