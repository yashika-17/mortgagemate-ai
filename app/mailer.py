"""Sending e-mail, safely (Sprint 9). This is the ONLY file that talks to a mail system.

Two senders with the same method, `send(email)`:

    FileMailer   writes each message as a .eml file in a folder. This is the default: a "test inbox"
                 you can open in any mail program. Nothing leaves this computer.
    SmtpMailer   hands the message to a mail server (SMTP). Point it at a test server such as
                 MailHog or Mailtrap while developing.

Two safety rules that hold for BOTH:
  1. SAFE RECIPIENTS ONLY. Mail goes only to addresses on an allow-list of domains. The default list is the
     reserved "example" test domains, which can never reach a real person. Adding a real domain is a
     deliberate act (MORTGAGEMATE_ALLOWED_DOMAINS), not an accident.
  2. SAME MESSAGE, SAME ID. Every e-mail carries a Message-ID made from the draft id. Sending the same
     message again overwrites the same file / carries the same id, so a repeat is recognisable.
"""

import os
import smtplib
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


def allowed_domains_from_environment() -> frozenset[str]:
    """The default test domains, plus any the operator adds on purpose (comma separated)."""
    extra = {d.strip().lower() for d in os.environ.get("MORTGAGEMATE_ALLOWED_DOMAINS", "").split(",") if d.strip()}
    return DEFAULT_ALLOWED_DOMAINS | extra


def recipient_problem(address: str, allowed_domains: frozenset[str]) -> str | None:
    """Why we must not send to this address, or None if it is fine."""
    if not address:
        return "this borrower has no e-mail address on file"
    if not is_valid_email(address):
        return "the e-mail address is not valid"
    domain = address.rsplit("@", 1)[1].lower()
    if domain not in allowed_domains:
        return f"the domain {domain} is not on the allow-list of safe test domains"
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
    message["Message-ID"] = f"<{email.message_id}@mortgagemate.test>"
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

    def __init__(self, host: str, port: int = 25, username: str = "", password: str = "",
                 use_starttls: bool = False, sender: str = "mortgagemate@example.test", timeout: float = 15.0) -> None:  # fmt: skip
        self.host, self.port, self.username, self.password = host, port, username, password
        self.use_starttls, self.sender, self.timeout = use_starttls, sender, timeout

    def send(self, email: OutgoingEmail) -> None:
        message = build_message(email, self.sender)
        try:
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as server:
                if self.use_starttls:
                    server.starttls()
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
        return SmtpMailer(
            host=host,
            port=int(os.environ.get("MORTGAGEMATE_SMTP_PORT", "25")),
            username=os.environ.get("MORTGAGEMATE_SMTP_USER", ""),
            password=os.environ.get("MORTGAGEMATE_SMTP_PASSWORD", ""),
            use_starttls=os.environ.get("MORTGAGEMATE_SMTP_STARTTLS", "").lower() == "on",
        )
    if kind != "file":
        raise ValueError("MORTGAGEMATE_MAIL must be 'file' or 'smtp'")
    return FileMailer(os.environ.get("MORTGAGEMATE_TEST_INBOX") or DEFAULT_TEST_INBOX)
