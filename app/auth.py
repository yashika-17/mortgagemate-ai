"""Staff login (Sprint 10): who is using the system, and may they do this?

THE IDEAS, simply:
  * We NEVER store a password. We store a "hash": a one-way scramble (scrypt) that cannot be turned back
    into the password. At login we scramble what was typed, with the same random "salt", and compare.
    A stolen copy of the database therefore does not reveal anybody's password.
  * After a correct login we give the browser a long random SESSION TOKEN in a cookie. We store only a hash of
    the token, so a stolen database cannot be used to log in either. Logging out deletes it on the server.
  * 5 wrong passwords lock the account for 15 minutes, which makes guessing pointless. The error message
    never says whether the e-mail or the password was wrong.
  * Roles: "member" (signed up by themselves: sees ONLY their own files; messages are previews, never e-mailed),
    "reviewer" (checks all files, approves messages) and "admin" (also adds and removes people).
"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.models import is_valid_email
from app.store import DuplicateUserError, StaffSession, StaffUser

ROLES = ("member", "reviewer", "admin")
STAFF_ROLES = ("reviewer", "admin")  # "member" = someone who signed up by themselves: sees only their own files
MIN_PASSWORD_LENGTH = 10
SESSION_HOURS = 8
MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 15
COOKIE_NAME = "mortgagemate_session"

_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}


class AuthError(Exception):
    """Login failed. The message is safe to show to the person (it never reveals which part was wrong)."""


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), **_SCRYPT)
        return hmac.compare_digest(digest, bytes.fromhex(digest_hex))  # same time however many characters match
    except ValueError:
        return False


# A fixed fake hash: when the e-mail does not exist we still do the same slow work, so the answer takes the
# same time and nobody can find out which e-mails have accounts.
_DUMMY_HASH = hash_password("not-a-real-password")


def password_problem(password: str, email: str = "") -> str | None:
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"the password must have at least {MIN_PASSWORD_LENGTH} characters"
    if len(password) > 200:
        return "the password is too long"
    if email and password.lower() == email.lower():
        return "the password must not be the e-mail address"
    if len(set(password)) < 4:
        return "the password is too repetitive"
    return None


def bootstrap_admin(store, email: str | None, password: str | None, name: str | None = None) -> StaffUser | None:
    """Make the first administrator from settings, for a server where nobody can open a terminal (a web host).

    Does nothing when the settings are empty or that e-mail already has an account, so it is safe on every start.
    A bad e-mail or a weak password stops the server with a clear message, instead of starting with no way in.
    """
    if not email or not password:
        return None
    if store.get_user_by_email(clean_email(email)) is not None:
        return None
    return Auth(store).create_user(email, (name or "Administrator").strip() or "Administrator", "admin", password)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def clean_email(email: str) -> str:
    return email.strip().lower()


@dataclass
class Login:
    token: str
    user: StaffUser


class Auth:
    def __init__(self, store) -> None:
        self.store = store

    def create_user(self, email: str, name: str, role: str, password: str) -> StaffUser:
        email = clean_email(email)
        if not is_valid_email(email):
            raise ValueError("the e-mail address is not valid")
        if not name.strip() or len(name) > 100:
            raise ValueError("the name must be 1 to 100 characters")
        if role not in ROLES:
            raise ValueError(f"the role must be one of {ROLES}")
        problem = password_problem(password, email)
        if problem:
            raise ValueError(problem)
        return self.store.add_user(StaffUser(email=email, name=name.strip(), role=role, password_hash=hash_password(password)))

    def sign_up(self, email: str, name: str, password: str) -> StaffUser:
        """Self sign-up. Always a plain "member": nobody can make themselves staff."""
        return self.create_user(email, name, "member", password)

    def set_role(self, user_id: str, role: str) -> None:
        if role not in ROLES:
            raise ValueError(f"the role must be one of {ROLES}")
        self.store.update_user(user_id, role=role)

    def login(self, email: str, password: str, now: datetime | None = None) -> Login:
        now = now or datetime.now(timezone.utc)
        generic = AuthError("wrong e-mail or password")
        user = self.store.get_user_by_email(clean_email(email))
        if user is None:
            verify_password(password, _DUMMY_HASH)
            raise generic
        if user.locked_until and user.locked_until > iso(now):
            verify_password(password, _DUMMY_HASH)
            raise AuthError("too many wrong attempts: this account is locked for a few minutes")
        if not verify_password(password, user.password_hash) or not user.active:
            if user.active and self.store.count_failed_login(user.user_id) >= MAX_FAILED_LOGINS:
                self.store.update_user(user.user_id, locked_until=iso(now + timedelta(minutes=LOCK_MINUTES)), failed_logins=0)
            raise generic
        self.store.update_user(user.user_id, failed_logins=0, locked_until="")
        token = secrets.token_urlsafe(32)
        self.store.purge_sessions(iso(now))
        self.store.create_session(StaffSession(token_hash(token), user.user_id, iso(now + timedelta(hours=SESSION_HOURS))))
        return Login(token, user)

    def user_for_token(self, token: str | None, now: datetime | None = None) -> StaffUser | None:
        if not token:
            return None
        session = self.store.get_session(token_hash(token))
        if session is None or session.expires_at <= iso(now or datetime.now(timezone.utc)):
            return None
        user = self.store.get_user(session.user_id)
        return user if user and user.active else None

    def logout(self, token: str | None) -> None:
        if token:
            self.store.delete_session(token_hash(token))

    def change_password(self, user: StaffUser, old: str, new: str) -> None:
        if not verify_password(old, user.password_hash):
            raise AuthError("the current password is wrong")
        problem = password_problem(new, user.email)
        if problem:
            raise ValueError(problem)
        self.store.update_user(user.user_id, password_hash=hash_password(new))
        self.store.delete_user_sessions(user.user_id)  # every other browser must log in again

    def set_active(self, user_id: str, active: bool) -> None:
        self.store.update_user(user_id, active=active)
        if not active:
            self.store.delete_user_sessions(user_id)
