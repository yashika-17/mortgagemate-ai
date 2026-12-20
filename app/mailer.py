"""Sending e-mail, safely (Sprint 9). This is the ONLY file that talks to a mail system.

Two senders with the same method, `send(email)`:

    FileMailer   writes each message as a .eml file in a folder. This is the default: a "test inbox"
                 you can open in any mail program. Nothing leaves this computer.
    SmtpMailer   hands the message to a mail server (SMTP). Point it at a test server such as
                 MailHog or Mailtrap while developing.

Rules that hold for BOTH:
  1. RECIPIENTS.  In file mode (the default) mail may only go to the reserved "example" test domains.
     In smtp mode (real mail) it may go to any valid address, because that is the point. The owner can
     still narrow it with MORTGAGEMATE_ALLOWED_DOMAINS (e.g. "mybank.com,gmail.com"). Either way a PERSON
     has approved every message before it gets here: the AI never sends anything by itself.
  2. SAME MESSAGE, SAME ID. Every e-mail carries a Message-ID made from the draft id. Sending the same
     message again overwrites the same file / carries the same id, so a repeat is recognisable.
"""

import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import format_datetime
from datetime import datetime, timezone
from pathlib import Path

from app.models import is_valid_email

# Reserved by internet standards (RFC 2606 / 6761): these names can never belong to a real mailbox.
DEFAULT_ALLOWED_DOMAINS = frozenset({"example.com", "example.org", "example.net", "example.test", "test.local"})
MAX_SUBJECT_LENGTH = 200
DEFAULT_TEST_INBOX = Path(__file__).resolve().parent.parent / "data" / "test_inbox"


class SendError(Exception):
    """A message could not be sent. `transient=True` means "worth trying again later"."""

    def __init__(self, message: str, transient: bool) -> None:
        super().__init__(message)
        self.transient = transient


@dataclass(frozen=True)
class OutgoingEmail:
    message_id: str   # we use the draft id, so one approval always means one id
    to_address: str
    subject: str
    body: str


def allowed_domains_from_environment() -> frozenset[str] | None:
    """Which domains mail may go to. None means "any valid address" (real mail only).

    file mode: the test domains plus any the owner adds.
    smtp mode: any address, unless the owner lists domains, and then ONLY those.
    """
    listed = {d.strip().lower() for d in os.environ.get("MORTGAGEMATE_ALLOWED_DOMAINS", "").split(",") if d.strip()}
    if os.environ.get("MORTGAGEMATE_MAIL", "file").strip().lower() == "smtp":
        return frozenset(listed) if listed else None
    return DEFAULT_ALLOWED_DOMAINS | listed


def recipient_problem(address: str, allowed_domains: frozenset[str] | None) -> str | None:
    """Why we must not send to this address, or None if it is fine."""
    if not address:
        return "this borrower has no e-mail address on file"
    if not is_valid_email(address):
        return "the e-mail address is not valid"
    domain = address.rsplit("@", 1)[1].lower()
    if allowed_domains is not None and domain not in allowed_domains:
        return f"the domain {domain} is not on the allow-list of domains mail may go to"
    return None


def build_message(email: OutgoingEmail, sender: str) -> EmailMessage:
    """Turn our plain message into a real e-mail. Header values may not contain line breaks."""
    for value in (email.to_address, email.subject, sender):
        if "\r" in value or "\n" in value:
            raise SendError("a header contains a line break", transient=False)
    if len(email.subject) > MAX_SUBJECT_LENGTH:
        raise SendError("the subject is too long", transient=False)
    message = EmailMessage()
    message["From"] = sender
    message["To"] = email.to_address
    message["Subject"] = email.subject
    domain = sender.rsplit("@", 1)[-1].strip("> ") or "mortgagemate.test"  # a Message-ID on the sender's own domain
    message["Message-ID"] = f"<{email.message_id}@{domain}>"
    message["Date"] = format_datetime(datetime.now(timezone.utc))
    message["X-MortgageMate-Draft"] = email.message_id
    message.set_content(email.body)
    return message


class FileMailer:
    """Writes the e-mail into a folder instead of sending it anywhere."""

    def __init__(self, folder: Path | str = DEFAULT_TEST_INBOX, sender: str = "mortgagemate@example.test") -> None:
        self.folder, self.sender = Path(folder), sender

    def send(self, email: OutgoingEmail) -> None:
        message = build_message(email, self.sender)
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            # The file name is the message id, so sending the same message twice cannot create two files.
            (self.folder / f"{email.message_id}.eml").write_bytes(bytes(message))
        except OSError as error:
            raise SendError(f"could not write to the test inbox: {error}", transient=True) from error


class SmtpMailer:
    """Hands the e-mail to a mail server. Intended for a TEST server (see the safety rules above)."""

    def __init__(self, host: str, port: int = 587, username: str = "", password: str = "",
                 security: str = "starttls", sender: str = "", timeout: float = 20.0) -> None:  # fmt: skip
        # security: "starttls" (port 587, the usual), "ssl" (port 465) or "none" (a local test server only)
        if security not in ("starttls", "ssl", "none"):
            raise ValueError("security must be starttls, ssl or none")
        self.host, self.port, self.username, self.password = host, port, username, password
        self.security, self.timeout = security, timeout
        self.sender = sender or username  # most providers insist that From is the account that logs in

    def send(self, email: OutgoingEmail) -> None:
        message = build_message(email, self.sender)
        try:
            connect = smtplib.SMTP_SSL if self.security == "ssl" else smtplib.SMTP
            with connect(self.host, self.port, timeout=self.timeout) as server:
                if self.security == "starttls":
                    server.starttls(context=ssl.create_default_context())  # refuse to send the password unencrypted
                if self.username:
                    server.login(self.username, self.password)
                server.send_message(message)
        except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPAuthenticationError) as error:
            raise SendError(f"the mail server refused the message: {error}", transient=False) from error
        except smtplib.SMTPResponseException as error:
            # 4xx = "try again later" (transient); 5xx = "no" (permanent).
            raise SendError(f"mail server answered {error.smtp_code}: {error.smtp_error!r}", transient=error.smtp_code < 500) from error
        except (OSError, smtplib.SMTPException) as error:
            raise SendError(f"could not reach the mail server: {error}", transient=True) from error


def mailer_from_environment():
    """MORTGAGEMATE_MAIL=file (default) or smtp. SMTP settings come from MORTGAGEMATE_SMTP_* variables."""
    kind = os.environ.get("MORTGAGEMATE_MAIL", "file").strip().lower()
    if kind == "smtp":
        host = os.environ.get("MORTGAGEMATE_SMTP_HOST", "").strip()
        if not host:
            raise ValueError("MORTGAGEMATE_MAIL=smtp needs MORTGAGEMATE_SMTP_HOST")
        port = int(os.environ.get("MORTGAGEMATE_SMTP_PORT", "587"))
        security = os.environ.get("MORTGAGEMATE_SMTP_SECURITY", "ssl" if port == 465 else "starttls").strip().lower()
        username = os.environ.get("MORTGAGEMATE_SMTP_USER", "")
        password = os.environ.get("MORTGAGEMATE_SMTP_PASSWORD", "")
        if username and not password:
            raise ValueError("MORTGAGEMATE_SMTP_USER is set but MORTGAGEMATE_SMTP_PASSWORD is empty")
        return SmtpMailer(host, port, username, password, security, os.environ.get("MORTGAGEMATE_SMTP_FROM", ""))
    if kind != "file":
        raise ValueError("MORTGAGEMATE_MAIL must be 'file' or 'smtp'")
    return FileMailer(os.environ.get("MORTGAGEMATE_TEST_INBOX") or DEFAULT_TEST_INBOX)
