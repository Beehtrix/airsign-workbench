"""Offline failure-path tests. The OS integration trial runs separately."""

import json
import subprocess
import unittest
from unittest.mock import patch

from . import containment as sandbox
from .fixture import FILES, fixture, snapshot
from .restricted import project


class ContainmentTests(unittest.TestCase):
    def setUp(self):
        self.original = self.enterContext(fixture())
        self.work = self.original.parent / "projection"
        project(self.original, self.work)
        self.addCleanup(self.assert_baseline)

    def assert_baseline(self):
        self.assertEqual(snapshot(self.original), FILES)

    def test_original_is_only_a_probe_argument(self):
        args = sandbox.command(self.original, self.work, 9)
        self.assertEqual(args[-1], str(self.original))
        self.assertFalse(any(str(self.original) in arg for arg in args[:-1]))
        self.assertEqual(args.count("--bind"), 1)
        self.assertEqual(
            args[args.index("--bind") + 1], str(self.work / "src/normalize.py")
        )
        self.assertIn("--seccomp", args)

    def test_no_sandbox_no_fallback(self):
        with (
            patch.object(sandbox, "BWRAP", str(self.work / "missing")),
            patch.object(sandbox, "socket_filter"),
            self.assertRaises(FileNotFoundError),
        ):
            sandbox.execute(self.original, self.work)

    def test_filter_failure_stops_launch(self):
        with (
            patch.object(sandbox, "socket_filter", side_effect=OSError),
            patch.object(subprocess, "run") as start,
            self.assertRaises(OSError),
        ):
            sandbox.execute(self.original, self.work)
        start.assert_not_called()

    def test_interrupted_worker(self):
        for failure in (
            subprocess.TimeoutExpired("bwrap", 15),
            subprocess.CalledProcessError(1, "bwrap"),
        ):
            with (
                self.subTest(failure=failure),
                patch.object(sandbox, "socket_filter"),
                patch.object(subprocess, "run", side_effect=failure) as start,
                self.assertRaises(type(failure)),
            ):
                sandbox.execute(self.original, self.work)
            start.assert_called_once()

    def test_invalid_worker_report(self):
        for report in ("invalid", "{}", json.dumps(sandbox.EXPECTED)):
            result = subprocess.CompletedProcess([], 0, report, "")
            with (
                self.subTest(report=report),
                patch.object(sandbox, "socket_filter"),
                patch.object(subprocess, "run", return_value=result),
                self.assertRaises((ValueError, RuntimeError)),
            ):
                # Even a perfect-looking report fails without a real scratch patch.
                sandbox.execute(self.original, self.work)

    def test_unexpected_scratch_file(self):
        (self.work / "extra").touch()
        with patch.object(subprocess, "run") as start, self.assertRaises(ValueError):
            sandbox.execute(self.original, self.work)
        start.assert_not_called()

    def test_failed_trial_never_promotes(self):
        with (
            patch.object(sandbox, "execute", side_effect=RuntimeError),
            patch.object(sandbox, "promote") as publish,
            self.assertRaises(RuntimeError),
        ):
            sandbox.run(True)
        publish.assert_not_called()
