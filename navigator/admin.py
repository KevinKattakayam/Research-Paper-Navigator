"""Operator-only provisioning for an authenticated workspace deployment."""

import argparse
import fcntl
import getpass
import json
import sqlite3
import sys
from contextlib import ExitStack, closing
from pathlib import Path
from uuid import uuid4

from navigator.auth import MAX_WORKSPACES, AccountStore
from navigator.store import Corpus


def _checked_backup(source, target, *, adoption=False):
    # The established lock files serialize against the running legacy application.
    with ExitStack() as stack:
        for suffix in (".ingestion.lock", ".workflows.lock"):
            lock_path = source.with_name(source.name + suffix)
            if lock_path.is_symlink():
                raise ValueError("A local database lock is a symbolic link.")
            lock_path.touch(mode=0o600, exist_ok=True)
            lock = stack.enter_context(lock_path.open("r+b"))
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError("Stop the local application before adopting its database.") from exc
        original = stack.enter_context(closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)))
        copy = stack.enter_context(closing(sqlite3.connect(target)))
        version = original.execute("PRAGMA user_version").fetchone()[0]
        if version not in (17, 18):
            raise ValueError("Only a supported schema 17 or 18 corpus can be copied.")
        if adoption and version == 18:
            has_actors = any(original.execute(f"SELECT 1 FROM {table} WHERE actor_id IS NOT NULL LIMIT 1").fetchone()
                             for table in ("ingestion_jobs", "research_workflows", "workflow_approvals"))
            if has_actors:
                raise ValueError("A database with authenticated job ownership cannot be adopted as local data.")
        _check_db(original)
        original.backup(copy)
        _check_db(copy)


def _check_db(db):
    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("A corpus integrity check failed. The database was not registered.")


def copy_corpus(source, target):
    """Create a checked backup or fresh restore file, preserving the original."""
    source = source.resolve(strict=True)
    if not source.is_file():
        raise ValueError("Select an existing corpus file.")
    if not target.parent.is_dir() or target.parent.is_symlink() or target.parent.stat().st_mode & 0o077:
        raise ValueError("Create a private destination directory before copying a corpus.")
    target.touch(mode=0o600, exist_ok=False)
    try:
        _checked_backup(source, target)
    except (Exception, KeyboardInterrupt):
        target.unlink(missing_ok=True)
        raise


def provision_workspace(registry, username, title, source: Path | None = None):
    title = title.strip()
    if not 1 <= len(title) <= 100:
        raise ValueError("Use a workspace title of 1 to 100 characters.")
    if source is not None:
        source = source.resolve(strict=True)
        if not source.is_file() or source.is_relative_to(registry.root.resolve()):
            raise ValueError("Select an existing local database file.")
    identity = uuid4().hex
    target = registry.corpus_path(identity, existing=False)
    with registry.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        account = registry._account(db, username)
        if db.execute("SELECT count(*) FROM workspaces").fetchone()[0] >= MAX_WORKSPACES:
            raise ValueError("This deployment reached its workspace limit.")
        if source and db.execute("SELECT 1 FROM workspaces WHERE adopted_from=?", (str(source),)).fetchone():
            raise ValueError("This source database was already adopted.")
        target.touch(mode=0o600, exist_ok=False)
        try:
            if source:
                _checked_backup(source, target, adoption=True)
            corpus = Corpus(target)
            corpus.initialize()
            with corpus.connect() as copy:
                _check_db(copy)
            db.execute("INSERT INTO workspaces(id,title,adopted_from) VALUES(?,?,?)",
                       (identity, title, str(source) if source else None))
            db.execute("INSERT INTO memberships VALUES(?,?,'owner')", (identity, account["id"]))
            db.commit()
        except Exception:
            # Only the newly created and unregistered copy may be removed.
            target.unlink(missing_ok=True)
            raise
    return identity


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="Private authenticated deployment data directory.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    for name in ("add-user", "disable-user"):
        sub.add_parser(name).add_argument("username")
    create = sub.add_parser("create-workspace")
    create.add_argument("owner")
    create.add_argument("title")
    create.add_argument("--adopt-local-db", type=Path)
    for name in ("grant-member", "revoke-member"):
        command = sub.add_parser(name)
        command.add_argument("workspace")
        command.add_argument("username")
    sub.add_parser("suspend-workspace").add_argument("workspace")
    args = parser.parse_args()
    registry = AccountStore(args.root)
    try:
        if args.command == "init":
            registry.initialize()
        elif args.command == "add-user":
            if not sys.stdin.isatty():
                raise ValueError("Provision passwords from an interactive terminal.")
            password = getpass.getpass("Password: ")
            if password != getpass.getpass("Repeat password: "):
                raise ValueError("The passwords did not match.")
            registry.create_account(args.username, password)
        elif args.command == "disable-user":
            registry.disable_account(args.username)
        elif args.command == "create-workspace":
            identity = provision_workspace(registry, args.owner, args.title, args.adopt_local_db)
            print(json.dumps({"workspace_id": identity}))
        elif args.command == "grant-member":
            registry.grant(args.workspace, args.username)
        elif args.command == "revoke-member":
            registry.revoke(args.workspace, args.username)
        elif args.command == "suspend-workspace":
            registry.suspend(args.workspace)
    except (ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
        parser.exit(1, f"Provisioning failed. {exc}\n")


if __name__ == "__main__":
    main()
