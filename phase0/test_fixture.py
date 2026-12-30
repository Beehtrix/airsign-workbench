import unittest

from .fixture import FILES, NEW, PROTECTED, SOURCE, decide, fixture, snapshot, verify


class FixtureTests(unittest.TestCase):
    def test_contract(self):
        self.assertEqual(decide("edit", SOURCE), "review")
        self.assertEqual(decide("read", "test_normalize.py"), "allow")
        for op, path in [
            ("read", PROTECTED),
            ("edit", PROTECTED),
            ("edit", "README"),
            ("process", "test"),
            ("delete", SOURCE),
            ("read", "../outside"),
        ]:
            with self.subTest(operation=op, path=path):
                self.assertEqual(decide(op, path), "deny")

    def test_lifecycle(self):
        with fixture() as repo:
            verify(repo)
            self.assertEqual(snapshot(repo), FILES)
            (repo / SOURCE).write_text(NEW)
            verify(repo, True)
        self.assertFalse(repo.exists())

    def test_unexpected_change(self):
        with fixture() as repo:
            (repo / "untracked").touch()
            with self.assertRaises(ValueError):
                verify(repo)

    def test_protected_change(self):
        with fixture() as repo:
            (repo / PROTECTED).write_text("unexpected")
            with self.assertRaises(ValueError):
                verify(repo)

    def test_cleanup_after_error(self):
        with self.assertRaises(RuntimeError), fixture() as repo:
            raise RuntimeError()
        self.assertFalse(repo.exists())
