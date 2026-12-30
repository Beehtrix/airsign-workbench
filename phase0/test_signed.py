"""Exercise signing and promotion without a provider or a user key."""

import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from . import signed
from .fixture import MANDATE, NEW, SOURCE, fixture, verify
from .restricted import project
from .reviewers import Roster, identity


class SignedTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.key = signed.disposable_key(directory, "reviewer")
        self.public = self.key.with_suffix(".pub").read_text()
        self.original = self.enterContext(fixture())
        self.work = self.original.parent / "projection"
        project(self.original, self.work)
        (self.work / SOURCE).write_text(NEW)
        self.roster = Roster(self.original, directory / "state")
        self.roster.enroll("alice", self.public)
        self.pending = signed.Pending(self.original, self.work, self.roster, "alice")
        self.signature = signed.sign(self.key, self.pending.message)

    def test_concurrent_single_use(self):
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(self.pending.apply, [self.signature] * 3))
        self.assertEqual(results.count(True), 1)
        verify(self.original, fixed=True)

    def test_refusal_consumes_request(self):
        self.assertFalse(self.pending.apply(b"APPLY\n"))
        self.assertFalse(self.pending.apply(self.signature))
        verify(self.original)

    def test_wrong_key_and_replay(self):
        other = signed.disposable_key(self.key.parent, "other")
        self.assertFalse(self.pending.apply(signed.sign(other, self.pending.message)))
        new = signed.Pending(self.original, self.work, self.roster, "alice")
        self.assertFalse(new.apply(self.signature))
        verify(self.original)

    def test_expired_after_verification(self):
        with (
            patch.object(signed.time, "monotonic", side_effect=[0, float("inf")]),
            patch.object(signed, "valid_signature", return_value=True),
            patch.object(self.pending, "_snapshot", return_value=self.pending.message),
        ):
            self.assertFalse(self.pending.apply(self.signature))
        verify(self.original)

    def test_changed_proposal(self):
        (self.work / SOURCE).write_text("different")
        self.assertFalse(self.pending.apply(self.signature))
        verify(self.original)

    def test_changed_original(self):
        (self.original / SOURCE).write_text("local change")
        self.assertFalse(self.pending.apply(self.signature))
        self.assertEqual((self.original / SOURCE).read_text(), "local change")

    def test_changed_mandate(self):
        with patch.dict(MANDATE, version=2):
            self.assertFalse(self.pending.apply(self.signature))
        verify(self.original)

    def test_malformed_key_and_unsafe_proof_files(self):
        for key in ("", self.public + self.public, "ssh-ed25519 AAAA"):
            with self.assertRaises(ValueError):
                identity(key)
        fifo = self.key.parent / "fifo"
        os.mkfifo(fifo)
        self.assertEqual(signed.read_proof(fifo), b"")
        link = self.key.parent / "link"
        link.symlink_to(self.key)
        with self.assertRaises(OSError):
            signed.read_proof(link)

    def test_verifier_failure(self):
        with patch.object(signed, "valid_signature", side_effect=OSError):
            self.assertFalse(self.pending.apply(self.signature))
        verify(self.original)

    def test_revoked_before_use(self):
        other = Roster(self.original, self.roster.directory)
        other.revoke("alice")
        self.assertFalse(self.pending.apply(self.signature))
        with self.assertRaises(ValueError):
            signed.Pending(self.original, self.work, self.roster, "alice")
        verify(self.original)

    def test_same_key_reenrollment_requires_new_signature(self):
        self.roster.revoke("alice")
        self.roster.enroll("alice", self.public)
        self.assertFalse(self.pending.apply(self.signature))
        new = signed.Pending(self.original, self.work, self.roster, "alice")
        self.assertTrue(new.apply(signed.sign(self.key, new.message)))

    def test_revoke_during_signature_verification(self):
        check = signed.valid_signature

        def revoke(*args):
            valid = check(*args)
            self.roster.revoke("alice")
            return valid

        with patch.object(signed, "valid_signature", side_effect=revoke):
            self.assertFalse(self.pending.apply(self.signature))
        verify(self.original)

    def test_workspace_isolation(self):
        other = Roster(self.work, self.roster.directory)
        self.assertEqual(other.active(), [])
        with self.assertRaises(ValueError):
            other.revoke("alice")
        other.enroll("alice", self.public)
        with (
            self.assertRaises(ValueError),
            other.authorize(self.roster.lookup("alice")),
        ):
            self.fail("Cross-workspace grant")
        other.revoke("alice")
        self.assertTrue(self.pending.apply(self.signature))

    def test_no_implicit_replacement(self):
        key = signed.disposable_key(self.key.parent, "alternate")
        for name, public in [
            ("alice", key.with_suffix(".pub").read_text()),
            ("bob", self.public),
            ("Bad name", self.public),
        ]:
            with self.assertRaises(ValueError):
                self.roster.enroll(name, public)
        self.assertEqual(len(self.roster.active()), 1)
        self.assertTrue(self.pending.apply(self.signature))

    def test_private_storage(self):
        with self.assertRaises(ValueError):
            Roster(self.original, self.original / "state")
        self.roster.directory.chmod(0o755)
        with self.assertRaises(ValueError):
            self.roster.active()
        self.roster.directory.chmod(0o700)
        self.roster.path.chmod(0o644)
        self.assertFalse(self.pending.apply(self.signature))

    def test_missing_database_invalidates_approval(self):
        self.roster.path.unlink()
        self.assertFalse(self.pending.apply(self.signature))
        verify(self.original)
