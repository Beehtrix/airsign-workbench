import unittest
from unittest.mock import patch

from .fixture import FILES, MANDATE, NEW, PROTECTED, SOURCE, fixture, snapshot, verify
from .restricted import project, promote


class RestrictedTests(unittest.TestCase):
    def setUp(self):
        context = fixture()
        self.original = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        self.work = self.original.parent / "copy"

    def candidate(self):
        project(self.original, self.work)
        (self.work / SOURCE).write_text(NEW)

    def test_only_independent_files(self):
        project(self.original, self.work)
        self.assertEqual(
            snapshot(self.work), {k: v for k, v in FILES.items() if k != PROTECTED}
        )
        self.assertFalse((self.work / ".git").exists())
        self.assertFalse((self.original / SOURCE).samefile(self.work / SOURCE))

    def test_conflicting_mandate(self):
        with (
            patch.dict(MANDATE, protected=[PROTECTED, SOURCE]),
            self.assertRaises(ValueError),
        ):
            project(self.original, self.work)
        self.assertFalse(self.work.exists())

    def test_link_in_source(self):
        target = self.original / SOURCE
        target.unlink()
        target.symlink_to(self.original / PROTECTED)
        with self.assertRaises(ValueError):
            project(self.original, self.work)

    def test_no_implicit_consent(self):
        self.candidate()
        self.assertFalse(promote(self.original, self.work))
        self.assertFalse(promote(self.original, self.work, approved="yes"))
        self.assertEqual(snapshot(self.original), FILES)

    def test_approved_once(self):
        self.candidate()
        self.assertTrue(promote(self.original, self.work, approved=True))
        verify(self.original, fixed=True)
        with self.assertRaises(ValueError):
            promote(self.original, self.work, approved=True)

    def test_stale_base(self):
        self.candidate()
        target = self.original / SOURCE
        target.write_text("local work")
        with self.assertRaises(ValueError):
            promote(self.original, self.work, approved=True)
        self.assertEqual(target.read_text(), "local work")

    def test_changed_patch(self):
        self.candidate()
        (self.work / SOURCE).write_text("different patch")
        with self.assertRaises(ValueError):
            promote(self.original, self.work, approved=True)
        self.assertEqual(snapshot(self.original), FILES)

    def test_extra_file(self):
        self.candidate()
        (self.work / "extra").touch()
        with self.assertRaises(ValueError):
            promote(self.original, self.work, approved=True)
        self.assertEqual(snapshot(self.original), FILES)

    def test_link_in_output(self):
        self.candidate()
        target = self.work / "test_normalize.py"
        target.unlink()
        target.hardlink_to(self.original / "test_normalize.py")
        with self.assertRaises(ValueError):
            promote(self.original, self.work, approved=True)
        self.assertEqual(snapshot(self.original), FILES)
