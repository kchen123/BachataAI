"""Set a user's password securely (hash only), or create an admin user.

Usage (prompts for the password; nothing is echoed or printed):
    python -m scripts.set_password <username>
    python -m scripts.set_password <username> --create-admin

Connects with the same settings as the app: core/adapters/db.json locally, or the
CLOUD_SQL_CONNECTION_NAME / DB_* environment variables (e.g. in Cloud Shell via
the Cloud SQL Auth Proxy). Also clears any legacy plaintext copy for that user.
"""

import sys
import getpass
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.adapters.repository import Repository  # noqa: E402
from core.adapters.users import UsersAdapter  # noqa: E402

MIN_LENGTH = 14


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("username")
    ap.add_argument("--create-admin", action="store_true",
                    help="create the user with role=admin if it does not exist")
    args = ap.parse_args()

    pw = getpass.getpass(f"New password for '{args.username}' (min {MIN_LENGTH} chars): ")
    if len(pw) < MIN_LENGTH:
        print("Password too short; nothing changed.")
        return 1
    if getpass.getpass("Repeat password: ") != pw:
        print("Passwords do not match; nothing changed.")
        return 1

    with Repository() as repo:
        users = UsersAdapter(repo)
        user = users.get_by_username(args.username)
        if user is None:
            if not args.create_admin:
                print("User not found; nothing changed (use --create-admin to create).")
                return 1
            users.create(args.username, pw, role="admin")
            print(f"Created admin user '{args.username}'.")
            return 0
        users.set_password(user["id"], pw)
        print(f"Password updated for '{args.username}'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
