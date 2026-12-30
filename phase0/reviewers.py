"""Owner-managed, workspace-scoped public keys for the Linux fixture."""

import base64
import hashlib
import os
import re
import secrets
import sqlite3
import stat
from contextlib import contextmanager
from dataclasses import dataclass


def identity(public):
    fields = public.split()
    if len(fields) < 2 or fields[0] != "ssh-ed25519" or len(public.splitlines()) != 1:
        raise ValueError("Expected one Ed25519 public key")
    blob = base64.b64decode(fields[1], validate=True)
    if len(blob) != 51 or not blob.startswith(
        b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"
    ):
        raise ValueError("Invalid Ed25519 public key")
    fingerprint = base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
    return "SHA256:" + fingerprint, " ".join(fields[:2])


@dataclass(frozen=True)
class Grant:
    workspace: str
    name: str
    fingerprint: str
    public: str
    enrollment: str


class Roster:
    def __init__(self, root, directory):
        self.root = root.resolve(strict=True)
        if not self.root.is_dir() or not directory.is_absolute():
            raise ValueError("Expected a workspace and absolute state directory")
        if directory.resolve().is_relative_to(self.root):
            raise ValueError("Keep reviewer state outside the workspace")
        self.directory = directory
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = directory / "reviewers.sqlite3"

    @contextmanager
    def _transaction(self):
        info = self.directory.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
        ):
            raise ValueError("Reviewer directory must be private and owner-controlled")
        try:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        info = self.path.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
        ):
            raise ValueError("Unsafe reviewer database")
        db = sqlite3.connect(self.path, timeout=3)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("""CREATE TABLE IF NOT EXISTS reviewers(
                    workspace TEXT NOT NULL, name TEXT NOT NULL, fingerprint TEXT NOT NULL,
                    public TEXT NOT NULL, enrollment TEXT NOT NULL,
                    PRIMARY KEY(workspace,name), UNIQUE(workspace,fingerprint))""")
                yield db
        finally:
            db.close()

    def enroll(self, name, public):
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", name):
            raise ValueError("Expected a lowercase reviewer name")
        fingerprint, canonical = identity(public)
        with self._transaction() as db:
            try:
                db.execute(
                    "INSERT INTO reviewers VALUES(?,?,?,?,?)",
                    (
                        str(self.root),
                        name,
                        fingerprint,
                        canonical,
                        secrets.token_hex(24),
                    ),
                )
            except sqlite3.IntegrityError:
                raise ValueError("Reviewer name or key already enrolled") from None

    def revoke(self, name):
        with self._transaction() as db:
            if (
                db.execute(
                    "DELETE FROM reviewers WHERE workspace=? AND name=?",
                    (str(self.root), name),
                ).rowcount
                != 1
            ):
                raise ValueError("Reviewer not enrolled in this workspace")

    def active(self):
        with self._transaction() as db:
            rows = db.execute(
                "SELECT * FROM reviewers WHERE workspace=? ORDER BY name",
                (str(self.root),),
            ).fetchall()
        grants = [Grant(*row) for row in rows]
        for grant in grants:
            if identity(grant.public) != (grant.fingerprint, grant.public):
                raise ValueError("Inconsistent reviewer identity")
        return grants

    def lookup(self, name):
        for grant in self.active():
            if grant.name == name:
                return grant
        raise ValueError("Reviewer not enrolled in this workspace")

    @contextmanager
    def authorize(self, grant):
        # Serialize the final check and fixture write with revocation across processes.
        with self._transaction() as db:
            row = db.execute(
                "SELECT * FROM reviewers WHERE workspace=? AND name=?",
                (str(self.root), grant.name),
            ).fetchone()
            if row is None or Grant(*row) != grant:
                raise ValueError("Reviewer enrollment changed")
            yield
