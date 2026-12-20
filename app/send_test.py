"""Send ONE real test e-mail to check your mail settings:

    python -m app.send_test you@your-address.com

Reads the same settings as the server (the git-ignored .env file). Nothing else is touched: no database,
no borrowers. If it prints "sent", real e-mail works; if not, it says why in plain words.
"""

import sys

from app.llm import load_llm_settings
from app.mailer import OutgoingEmail, SendError, SmtpMailer, mailer_from_environment


def main(argv: list[str]) -> int:
    if len(argv) != 2 or "@" not in argv[1]:
        print("usage: python -m app.send_test you@your-address.com")
        return 2
    load_llm_settings()
    try:
        mailer = mailer_from_environment()
    except ValueError as error:
        print(f"settings problem: {error}")
        return 1
    if not isinstance(mailer, SmtpMailer):
        print("MORTGAGEMATE_MAIL is not 'smtp', so this would only write a file. Set MORTGAGEMATE_MAIL=smtp in .env (see .env.example).")
        return 1
    message = OutgoingEmail("test-" + argv[1], argv[1], "MortgageMate test message",
                            "This is a test from MortgageMate AI.\nIf you can read it, real e-mail sending works.")  # fmt: skip
    try:
        mailer.send(message)
    except SendError as error:
        print(f"NOT sent ({'temporary' if error.transient else 'permanent'} problem): {error}")
        return 1
    print(f"sent from {mailer.sender} to {argv[1]} through {mailer.host}:{mailer.port}. Check the inbox (and the spam folder).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
