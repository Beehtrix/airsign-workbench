"""One-use signed decisions for the fixed Linux fixture only."""

import base64
import hashlib
import json
import os
import secrets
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

NAMESPACE = "airsign-fixture-approval-v1"
LIMIT = 4096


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

    def __init__(self, original, work, public):
        self._original = original
        self._work = work
        self.reviewer, self._public = identity(public)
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
            if not valid_signature(self._public, self._message, signature):
                return False
            if self._snapshot() != self._message or time.monotonic() >= self._deadline:
                return False
        except (OSError, ValueError, subprocess.SubprocessError):
            return False
        return promote(self._original, self._work, approved=True)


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
        with combined.candidate(True, transport=https.transport) as (original, work):
            for name, signer, change in [
                ("wrong reviewer", other, False),
                ("changed target", key, True),
            ]:
                pending = Pending(original, work, public)
                message = pending.message
                if change:
                    message = message.replace(SOURCE.encode(), b"other.py")
                if pending.apply(sign(signer, message)):
                    raise RuntimeError("Unexpected approval")
                verify(original)
                print(f"PASS {name} | original unchanged")
            pending = Pending(original, work, public)
            proof = sign(key, pending.message)
            if Pending(original, work, public).apply(proof):
                raise RuntimeError("Cross-run approval")
            verify(original)
            print("PASS different run | original unchanged")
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


def manual(public):
    identity(public)
    with combined.candidate(True, transport=https.transport) as (original, work):
        pending = Pending(original, work, public)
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


if __name__ == "__main__":
    if len(sys.argv) == 1:
        trial()
    elif len(sys.argv) == 3 and sys.argv[1] == "review":
        sys.exit(manual(Path(sys.argv[2]).read_text()))
    else:
        raise SystemExit("Usage: python -m phase0.signed [review PUBLIC_KEY]")
