"""Admin commands. Run inside the API container, for example:

    docker compose exec -it marches-api python -m app.cli create-admin admin
    docker compose exec -it marches-api python -m app.cli set-password admin
    printf '%s\n' "$PW" | python -m app.cli create-admin admin --password-stdin --if-missing   # idempotent
"""

import argparse
import getpass
import sys

from sqlalchemy import select

import app.models  # noqa: F401  (registers every table)
from app.core.audit import audit
from app.core.db import get_db
from app.core.passwords import check_strength, hash_password
from app.modules.users.models import User


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        pw = sys.stdin.readline().rstrip("\n")
    else:
        pw = getpass.getpass("Password: ")
        if getpass.getpass("Repeat password: ") != pw:
            sys.exit("Passwords don't match.")
    if problem := check_strength(pw):
        sys.exit(problem + ".")
    return pw


def _local_user(db, username: str) -> User | None:
    return db.scalar(select(User).where(User.username == username, User.password_hash.is_not(None)))


def create_admin(username: str, from_stdin: bool, if_missing: bool = False) -> None:
    db = next(get_db())
    if _local_user(db, username):
        if if_missing:
            print(f"Local account '{username}' already exists; left unchanged.")
            return
        sys.exit(f"A local account named '{username}' already exists. Use set-password to change it.")
    user = User(username=username, display_name=username, is_superuser=True,
                password_hash=hash_password(_read_password(from_stdin)))
    db.add(user)
    db.flush()
    audit(db, "user.create", actor_id=None, target_type="user", target_id=user.id, via="cli", superuser=True)
    db.commit()
    print(f"Created site admin '{username}'. Sign in with 'Administrator sign-in' on the login page.")


def set_password(username: str, from_stdin: bool) -> None:
    db = next(get_db())
    user = _local_user(db, username)
    if user is None:
        sys.exit(f"No local account named '{username}'.")
    user.password_hash = hash_password(_read_password(from_stdin))
    user.failed_logins, user.locked_until = 0, None
    user.session_version += 1  # signs out existing sessions
    audit(db, "user.password.reset", actor_id=None, target_type="user", target_id=user.id, via="cli")
    db.commit()
    print(f"Password changed for '{username}'. Existing sessions were signed out.")


def check_heartbeat(name: str) -> None:
    """Exit 0 if the background job `name` ran recently (used by Docker healthchecks)."""
    from app.core import heartbeat

    age = heartbeat.ages().get(name)
    if age is None or age > heartbeat.LIMITS[name]:
        sys.exit(f"{name}: last ran {'never' if age is None else f'{age:.0f}s ago'}")
    print(f"{name}: ran {age:.0f}s ago")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, help_ in (("create-admin", "create a local site-admin account (no Discord)"),
                        ("set-password", "reset a local account's password and unlock it")):
        sp = sub.add_parser(name, help=help_)
        sp.add_argument("username")
        sp.add_argument("--password-stdin", action="store_true", help="read the password from stdin")
        if name == "create-admin":
            sp.add_argument("--if-missing", action="store_true",
                            help="do nothing (exit 0) if the account exists, e.g. in a one-shot compose service")
    hb = sub.add_parser("check-heartbeat", help="exit non-zero if a background job hasn't run recently")
    hb.add_argument("name", choices=["publish_due", "reminders", "currency_resets", "discord_bot"])
    args = ap.parse_args(argv)
    if args.cmd == "check-heartbeat":
        check_heartbeat(args.name)
        return
    if args.cmd == "create-admin":
        create_admin(args.username, args.password_stdin, args.if_missing)
    else:
        set_password(args.username, args.password_stdin)


if __name__ == "__main__":
    main()
