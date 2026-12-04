"""Local account registry, password verification and opaque sessions."""

import hashlib
import re
import secrets
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from threading import BoundedSemaphore
from time import time
from uuid import uuid4

USER = re.compile(r"[a-z0-9][a-z0-9_.-]{2,63}")
ID = re.compile(r"[0-9a-f]{32}")
TOKEN = re.compile(r"[a-zA-Z0-9_-]{43}")
SESSION_SECONDS = 8 * 60 * 60
LOGIN_WINDOW = 5 * 60
MAX_WORKSPACES = 8
HASH_SLOT = BoundedSemaphore(1)
ACTOR = ContextVar("workspace_actor", default=None)
COOKIE = "__Host-rpn_session"
SCHEMA = (
    """CREATE TABLE accounts (
        id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, salt BLOB NOT NULL,
        verifier BLOB NOT NULL, enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1))
    )""",
    """CREATE TABLE workspaces (
        id TEXT PRIMARY KEY, title TEXT NOT NULL,
        enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
        adopted_from TEXT UNIQUE
    )""",
    """CREATE TABLE memberships (
        workspace_id TEXT NOT NULL REFERENCES workspaces(id),
        actor_id TEXT NOT NULL REFERENCES accounts(id),
        role TEXT NOT NULL CHECK(role IN ('owner','member')), PRIMARY KEY(workspace_id,actor_id)
    ) WITHOUT ROWID""",
    "CREATE INDEX memberships_by_actor ON memberships(actor_id,workspace_id)",
    """CREATE TABLE sessions (
        verifier BLOB PRIMARY KEY, actor_id TEXT NOT NULL REFERENCES accounts(id),
        csrf TEXT NOT NULL, expires_at INTEGER NOT NULL
    ) WITHOUT ROWID""",
    "CREATE INDEX sessions_expiry ON sessions(expires_at)",
    "CREATE TABLE login_attempts (key TEXT PRIMARY KEY, expires_at INTEGER NOT NULL, attempts INTEGER NOT NULL)",
    "CREATE INDEX login_attempts_expiry ON login_attempts(expires_at)",
)


class InvalidLogin(ValueError):
    pass


class LoginLimited(RuntimeError):
    pass


class WorkspacePermission(RuntimeError):
    pass


@dataclass(frozen=True)
class Session:
    actor_id: str
    username: str
    csrf: str
    expires_at: int


@dataclass(frozen=True)
class WorkspaceAccess:
    registry: "AccountStore"
    workspace_id: str

    def allows(self, actor, *, owner=False):
        role = self.registry.role(self.workspace_id, actor)
        return role == "owner" if owner else role is not None

    def require_owner(self):
        if not self.allows(ACTOR.get(), owner=True):
            raise WorkspacePermission("Only a workspace owner can authorize external processing.")


def _password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=160 * 1024 * 1024, dklen=32)


def _verifier(token):
    if isinstance(token, str) and TOKEN.fullmatch(token):
        return hashlib.sha256(token.encode("ascii")).digest()
    return None


def _private(path, *, directory=False):
    if path.is_symlink() or (not path.is_dir() if directory else not path.is_file()) or path.stat().st_mode & 0o077:
        raise RuntimeError("Authenticated workspace storage is missing or has unsafe permissions.")
    if not directory and path.stat().st_nlink != 1:
        raise RuntimeError("Authenticated workspace files must have a single filesystem link.")


class AccountStore:
    def __init__(self, root):
        self.root = Path(root)
        self.path = self.root / "accounts.sqlite3"
        self.workspaces = self.root / "workspaces"

    def initialize(self):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        _private(self.root, directory=True)
        self.workspaces.mkdir(mode=0o700, exist_ok=True)
        _private(self.workspaces, directory=True)
        self.path.touch(mode=0o600, exist_ok=True)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for statement in SCHEMA:
                    db.execute(statement)
                db.execute("PRAGMA user_version=1")
            elif version != 1:
                raise RuntimeError("Unsupported account database version.")

    @contextmanager
    def connect(self):
        _private(self.path)
        # Use read-write mode so a damaged or missing store never becomes a new account registry implicitly.
        with closing(sqlite3.connect(self.path.absolute().as_uri() + "?mode=rw", uri=True, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            with db:
                yield db

    def verify(self):
        _private(self.root, directory=True)
        _private(self.workspaces, directory=True)
        with self.connect() as db:
            if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                raise RuntimeError("Initialize the authenticated account registry before startup.")
            if not db.execute("SELECT 1 FROM accounts WHERE enabled=1 LIMIT 1").fetchone():
                raise RuntimeError("Provision an enabled account before starting authenticated mode.")
        for workspace in self.registered_workspaces():
            self.corpus_path(workspace)

    def registered_workspaces(self):
        with self.connect() as db:
            rows = db.execute("SELECT id FROM workspaces ORDER BY id LIMIT ?", (MAX_WORKSPACES + 1,)).fetchall()
        if len(rows) > MAX_WORKSPACES:
            raise RuntimeError("The authenticated deployment exceeds the workspace limit.")
        return [row[0] for row in rows]

    def corpus_path(self, workspace, *, existing=True):
        if not ID.fullmatch(workspace):
            raise ValueError("Invalid workspace identifier.")
        _private(self.workspaces, directory=True)
        path = self.workspaces / (workspace + ".sqlite3")
        if existing:
            _private(path)
        return path

    def create_account(self, username, password):
        username = username.strip().lower()
        if not USER.fullmatch(username):
            raise ValueError("Use a username of 3 to 64 lowercase ASCII letters, digits, periods, underscores or hyphens.")
        if len(password) < 12 or len(password.encode()) > 1024:
            raise ValueError("Use a password of at least 12 characters and at most 1024 UTF-8 bytes.")
        identity, salt = uuid4().hex, secrets.token_bytes(16)
        with HASH_SLOT:
            verifier = _password_hash(password, salt)
        with self.connect() as db:
            db.execute("INSERT INTO accounts(id,username,salt,verifier) VALUES(?,?,?,?)", (identity, username, salt, verifier))
        return identity

    def disable_account(self, username):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            account = self._account(db, username)
            db.execute("UPDATE accounts SET enabled=0 WHERE id=?", (account["id"],))
            db.execute("DELETE FROM sessions WHERE actor_id=?", (account["id"],))

    @staticmethod
    def _account(db, username):
        row = db.execute("SELECT * FROM accounts WHERE username=? AND enabled=1", (username.strip().lower(),)).fetchone()
        if not row:
            raise ValueError("No enabled account matches that username.")
        return row

    def grant(self, workspace, username):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            account = self._account(db, username)
            db.execute("INSERT OR IGNORE INTO memberships VALUES(?,?,'member')", (workspace, account["id"]))

    def revoke(self, workspace, username):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            account = self._account(db, username)
            db.execute("DELETE FROM memberships WHERE workspace_id=? AND actor_id=? AND role='member'",
                       (workspace, account["id"]))

    def suspend(self, workspace):
        with self.connect() as db:
            db.execute("UPDATE workspaces SET enabled=0 WHERE id=?", (workspace,))

    def role(self, workspace, actor):
        if not actor:
            return None
        with self.connect() as db:
            row = db.execute(
                """SELECT m.role FROM memberships m JOIN accounts a ON a.id=m.actor_id
                   JOIN workspaces w ON w.id=m.workspace_id WHERE m.workspace_id=? AND m.actor_id=?
                   AND a.enabled AND w.enabled""", (workspace, actor),
            ).fetchone()
        return row[0] if row else None

    def available(self, actor):
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                """SELECT w.id,w.title,m.role FROM memberships m JOIN workspaces w ON w.id=m.workspace_id
                   JOIN accounts a ON a.id=m.actor_id WHERE m.actor_id=? AND w.enabled AND a.enabled
                   ORDER BY w.title,w.id""", (actor,),
            )]

    def _reserve_login(self, username, client, now):
        keys = (("account:" + username, 6), ("client:" + client[:96], 24), ("service", 80))
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM login_attempts WHERE expires_at<=?", (now,))
            for key, maximum in keys:
                row = db.execute("SELECT attempts FROM login_attempts WHERE key=?", (key,)).fetchone()
                if row and row[0] >= maximum:
                    raise LoginLimited
            db.executemany(
                """INSERT INTO login_attempts VALUES(?,?,1) ON CONFLICT(key)
                   DO UPDATE SET attempts=attempts+1""", [(key, now + LOGIN_WINDOW) for key, _ in keys],
            )

    def login(self, username, password, client, previous=None):
        username = username.strip().lower()
        if not USER.fullmatch(username) or len(password.encode()) > 1024:
            raise InvalidLogin
        if not HASH_SLOT.acquire(blocking=False):
            raise LoginLimited
        try:
            now = int(time())
            self._reserve_login(username, client, now)
            with self.connect() as db:
                account = db.execute("SELECT * FROM accounts WHERE username=? AND enabled=1", (username,)).fetchone()
            # Give unknown accounts the same KDF path as existing accounts.
            calculated = _password_hash(password, account["salt"] if account else bytes(16))
            target = account["verifier"] if account else bytes(32)
            if not secrets.compare_digest(calculated, target) or not account:
                raise InvalidLogin
            return self._new_session(account["id"], username, previous, now)
        finally:
            HASH_SLOT.release()

    def _new_session(self, identity, username, previous, now):
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        expires = now + SESSION_SECONDS
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM accounts WHERE id=? AND enabled=1", (identity,)).fetchone():
                raise InvalidLogin
            db.execute("DELETE FROM sessions WHERE expires_at<=? OR verifier=?", (now, _verifier(previous)))
            db.execute("INSERT INTO sessions VALUES(?,?,?,?)", (_verifier(token), identity, csrf, expires))
            db.execute("DELETE FROM login_attempts WHERE key=?", ("account:" + username,))
        return token

    def session(self, token):
        if not (verifier := _verifier(token)):
            return None
        with self.connect() as db:
            row = db.execute(
                """SELECT s.actor_id,a.username,s.csrf,s.expires_at FROM sessions s
                   JOIN accounts a ON a.id=s.actor_id WHERE s.verifier=? AND s.expires_at>? AND a.enabled""",
                (verifier, int(time())),
            ).fetchone()
        return Session(**dict(row)) if row else None

    def logout(self, token):
        with self.connect() as db:
            db.execute("DELETE FROM sessions WHERE verifier=?", (_verifier(token),))
