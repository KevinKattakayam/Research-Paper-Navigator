"""Copy a stopped corpus to a new database for backup or restoration."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from navigator.admin import _check_db, copy_corpus
from navigator.auth import AccountStore


def copy_authenticated(source_root, target_root):
    """Copy the stopped registry and all workspaces to fresh private storage."""
    if not target_root.parent.is_dir() or target_root.parent.is_symlink() or target_root.parent.stat().st_mode & 0o077:
        raise ValueError("Create a private destination parent first.")
    source = AccountStore(source_root)
    if target_root.resolve().is_relative_to(source.root.resolve()):
        raise ValueError("Keep the destination outside the source deployment root.")
    source.verify()
    workspace_ids = source.registered_workspaces()
    target_root.mkdir(mode=0o700, exist_ok=False)
    target = AccountStore(target_root)
    target.workspaces.mkdir(mode=0o700)
    try:
        for workspace in workspace_ids:
            copy_corpus(source.corpus_path(workspace), target.corpus_path(workspace, existing=False))
        target.path.touch(mode=0o600, exist_ok=False)
        with closing(sqlite3.connect(source.path.resolve().as_uri() + "?mode=ro", uri=True)) as primary:
            with target.connect() as copy:
                _check_db(primary)
                primary.backup(copy)
                copy.execute("DELETE FROM sessions")
                _check_db(copy)
        target.verify()
        if target.registered_workspaces() != workspace_ids:
            raise ValueError("Workspace membership changed during the offline copy.")
    except (Exception, KeyboardInterrupt):
        for workspace in workspace_ids:
            target.corpus_path(workspace, existing=False).unlink(missing_ok=True)
        target.path.unlink(missing_ok=True)
        target.workspaces.rmdir()
        target_root.rmdir()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--authenticated", action="store_true", help="Copy a stopped authenticated data root.")
    args = parser.parse_args()
    try:
        if args.authenticated:
            copy_authenticated(args.source, args.destination)
        else:
            copy_corpus(args.source, args.destination)
    except (OSError, ValueError, sqlite3.Error):
        parser.exit(1, "Corpus copy failed. Check that the source is stopped and the destination is new and private.\n")
    print("Corpus copy passed SQLite integrity and foreign-key checks.")


if __name__ == "__main__":
    main()
