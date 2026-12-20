"""Create a staff login (the first administrator must be created here, from the command line):

    python -m app.create_user you@example.com "Your Name" admin

The password is typed at a hidden prompt (it never appears on screen or in a file). Uses DATABASE_URL.
"""

import getpass
import sys

from app.auth import Auth
from app.main import store_from_environment
from app.store import DuplicateUserError


def main(argv: list[str]) -> int:
    if len(argv) != 4 or argv[3] not in ("reviewer", "admin"):
        print('usage: python -m app.create_user EMAIL "NAME" reviewer|admin')
        return 2
    password = getpass.getpass("Password (at least 10 characters): ")
    if password != getpass.getpass("Type it again: "):
        print("The two passwords are different.")
        return 1
    try:
        user = Auth(store_from_environment()).create_user(argv[1], argv[2], argv[3], password)
    except DuplicateUserError:
        print("Not created: a user with this e-mail already exists.")
        return 1
    except ValueError as error:
        print(f"Not created: {error}")
        return 1
    print(f"Created {user.role} {user.email}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
