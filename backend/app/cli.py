"""Operator commands. Run inside the backend container:

    python -m app.cli create-user NAME
    python -m app.cli reset-password NAME
    python -m app.cli delete-user NAME

Passwords are asked for on the terminal, never taken from arguments, so they do
not end up in the shell history or the process list.
"""

import argparse
import getpass
import sys
from collections.abc import Callable, Sequence

from sqlalchemy.orm import Session

from app import accounts


def _ask_new_password(prompt: Callable[[str], str]) -> str:
    first = prompt("New password: ")
    if prompt("Repeat password: ") != first:
        raise accounts.AccountError("The two passwords differ.")
    return first


def run(
    argv: Sequence[str],
    db: Session,
    *,
    prompt: Callable[[str], str] = getpass.getpass,
    ask: Callable[[str], str] = input,
    out: Callable[[str], None] = print,
) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("create-user", "reset-password", "delete-user"):
        sub.add_parser(command).add_argument("login_name")
    args = parser.parse_args(argv)

    try:
        if args.command == "create-user":
            created = accounts.create_user(
                db, args.login_name, _ask_new_password(prompt)
            )
            out(f"Created user {created.login_name}.")
        elif args.command == "reset-password":
            if accounts.get_user_by_name(db, args.login_name) is None:
                raise accounts.AccountError("No user with this login name.")
            accounts.reset_password(db, args.login_name, _ask_new_password(prompt))
            out("Password changed. The user is signed out on all devices.")
        else:
            user = accounts.get_user_by_name(db, args.login_name)
            if user is None:
                raise accounts.AccountError("No user with this login name.")
            answer = ask(
                f"This deletes {user.login_name} and all of their data. "
                "Type the login name to confirm: "
            )
            if answer.strip() != user.login_name:
                raise accounts.AccountError("Not confirmed, nothing was deleted.")
            accounts.delete_user(db, user)
            out(
                "Deleted. The account stays in existing backups until they "
                "expire (about 5 weeks)."
            )
    except accounts.AccountError as error:
        out(f"Error: {error}")
        return 1
    return 0


def main() -> None:
    from app.database import get_engine

    with Session(get_engine()) as db:
        sys.exit(run(sys.argv[1:], db))


if __name__ == "__main__":
    main()
