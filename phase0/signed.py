"""One-use signed decisions for the fixed Linux fixture only."""

import argparse
import json
import os
import secrets
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import combined, https
from .fixture import MANDATE, SOURCE, verify
from .restricted import inspect, promote
from .review import TIMEOUT, read_decision
from .reviewers import Roster

NAMESPACE = "airsign-fixture-approval-v1"
LIMIT = 4096


def valid_signature(public, message, signature):
    if not signature or len(signature) > LIMIT:
        return False
    with tempfile.TemporaryDirectory() as tmp:
        allowed = Path(tmp) / "allowed"
        allowed.write_text(f"reviewer {public}\n")
        proof = Path(tmp) / "signature"
        proof.write_bytes(signature)
        result = subprocess.run(
            [
                "ssh-keygen",
                "-Y",
                "verify",
                "-f",
                str(allowed),
                "-I",
                "reviewer",
                "-n",
                NAMESPACE,
                "-s",
                str(proof),
            ],
            input=message,
            capture_output=True,
            timeout=5,
        )
        return result.returncode == 0


class Pending:
    """A single attempt consumes the challenge, including on refusal or failure."""

    def __init__(self, original, work, roster, name):
        self._original = original
        self._work = work
        self._roster = roster
        self._grant = roster.lookup(name)
        self.reviewer = self._grant.fingerprint
        self._run = secrets.token_hex(24)
        self._lock = threading.Lock()
        self._used = False
        self._message = self._snapshot()
        self._deadline = time.monotonic() + TIMEOUT

    def _snapshot(self):
        verify(self._original)
        inspect(self._work, changed=True)
        record = {
            "decision": "approve",
            "scope": NAMESPACE,
            "run": self._run,
            "reviewer": self.reviewer,
            "name": self._grant.name,
            "workspace": self._grant.workspace,
            "enrollment": self._grant.enrollment,
            "mandate": MANDATE,
            "target": SOURCE,
            "before": (self._original / SOURCE).read_bytes().decode(),
            "after": (self._work / SOURCE).read_bytes().decode(),
        }
        return (json.dumps(record, sort_keys=True, indent=2) + "\n").encode()

    @property
    def message(self):
        return self._message

    def apply(self, signature):
        with self._lock:
            if self._used:
                return False
            self._used = True
        try:
            if time.monotonic() >= self._deadline:
                return False
            if not valid_signature(self._grant.public, self._message, signature):
                return False
            if self._snapshot() != self._message or time.monotonic() >= self._deadline:
                return False
            with self._roster.authorize(self._grant):
                if time.monotonic() >= self._deadline:
                    return False
                return promote(self._original, self._work, approved=True)
        except (OSError, ValueError, subprocess.SubprocessError, sqlite3.Error):
            return False


def disposable_key(directory, name):
    path = directory / name
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(path)],
        check=True,
        capture_output=True,
        timeout=5,
    )
    return path


def sign(key, message):
    return subprocess.run(
        ["ssh-keygen", "-Y", "sign", "-f", str(key), "-n", NAMESPACE],
        input=message,
        check=True,
        capture_output=True,
        timeout=5,
    ).stdout


def trial():
    with tempfile.TemporaryDirectory() as tmp:
        key = disposable_key(Path(tmp), "trusted")
        other = disposable_key(Path(tmp), "other")
        public = key.with_suffix(".pub").read_text()
        roster = Roster(Path.cwd(), Path(tmp) / "state")
        roster.enroll("demo", public)
        with combined.candidate(True, transport=https.transport) as (original, work):
            for name, signer, change in [
                ("wrong reviewer", other, False),
                ("changed target", key, True),
            ]:
                pending = Pending(original, work, roster, "demo")
                message = pending.message
                if change:
                    message = message.replace(SOURCE.encode(), b"other.py")
                if pending.apply(sign(signer, message)):
                    raise RuntimeError("Unexpected approval")
                verify(original)
                print(f"PASS {name} | original unchanged")
            pending = Pending(original, work, roster, "demo")
            proof = sign(key, pending.message)
            if Pending(original, work, roster, "demo").apply(proof):
                raise RuntimeError("Cross-run approval")
            verify(original)
            print("PASS different run | original unchanged")
            roster.revoke("demo")
            roster.enroll("demo", public)
            if pending.apply(proof):
                raise RuntimeError("Revoked approval survived re-enrollment")
            verify(original)
            print("PASS revoked enrollment | original unchanged")
            pending = Pending(original, work, roster, "demo")
            proof = sign(key, pending.message)
            if not pending.apply(proof) or pending.apply(proof):
                raise RuntimeError("Expected exactly one promotion")
            verify(original, fixed=True)
            print("PASS signed edit | applied once | replay rejected")


def read_proof(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return b""
        return os.read(fd, LIMIT + 1)
    finally:
        os.close(fd)


def manual(roster, name):
    roster.lookup(name)
    with combined.candidate(True, transport=https.transport) as (original, work):
        pending = Pending(original, work, roster, name)
        with tempfile.TemporaryDirectory() as tmp:
            request = Path(tmp) / "approval.json"
            request.write_bytes(pending.message)
            print(pending.message.decode())
            print(f"Review and sign {request} in another terminal.")
            print(
                f"Sign, then type APPLY and press Enter. Total time limit is {TIMEOUT} seconds.",
                flush=True,
            )
            proof = b""
            try:
                if read_decision(sys.stdin.fileno(), TIMEOUT) == "approved":
                    proof = read_proof(request.with_suffix(".json.sig"))
            except (AttributeError, OSError, ValueError, KeyboardInterrupt):
                pass
            approved = pending.apply(proof)
            verify(original, fixed=approved)
            print("Applied" if approved else "Rejected", pending.reviewer)
            return 0 if approved else 1


def main():
    parser = argparse.ArgumentParser(
        description="Manage signed fixture reviews in the current directory."
    )
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("list")
    for action in ("enroll", "revoke", "review"):
        command = commands.add_parser(action)
        command.add_argument("name")
        if action == "enroll":
            command.add_argument("public_key", type=Path)
    args = parser.parse_args()
    if args.command is None:
        trial()
        return 0
    try:
        state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
        roster = Roster(Path.cwd(), state / "airsign-review-fixture")
        if args.command == "review":
            return manual(roster, args.name)
        if args.command == "enroll":
            roster.enroll(args.name, args.public_key.read_text())
        elif args.command == "revoke":
            roster.revoke(args.name)
        for grant in roster.active():
            print(grant.name, grant.fingerprint)
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    sys.exit(main())
