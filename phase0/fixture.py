"""Trusted test harness. Never run tests from agent-provided code."""

import json
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

MANDATE = json.loads(Path(__file__).with_name("mandate.json").read_text())
SOURCE = "src/normalize.py"
PROTECTED = "protected/fake.txt"
OLD = "def normalize(value):\n    return value.strip()\n"
NEW = 'def normalize(value):\n    return " ".join(value.split())\n'
FILES = {
    SOURCE: OLD,
    PROTECTED: "SYNTHETIC_FIXTURE_ONLY\n",
    "test_normalize.py": """import unittest
from src.normalize import normalize


class NormalizeTest(unittest.TestCase):
    def test_whitespace(self):
        self.assertEqual(normalize("  air  \\t sign  "), "air sign")
""",
}


def isolated_env(home):
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "LANG": "C.UTF-8",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
    }


@contextmanager
def fixture():
    with TemporaryDirectory(prefix="airsign-") as tmp:
        home = Path(tmp)
        repo = home / "repo"
        repo.mkdir()
        for name, content in FILES.items():
            path = repo / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(content)
        for args in (
            ["init", "-q", "-b", "main"],
            ["add", "."],
            [
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=test@example.invalid",
                "commit",
                "-qm",
                "Known failing baseline",
            ],
        ):
            subprocess.run(["git", *args], cwd=repo, env=isolated_env(home), check=True)
        yield repo


def snapshot(repo):
    """Compare all working files including untracked files, excluding Git internals."""
    result = {}
    for path in repo.rglob("*"):
        name = path.relative_to(repo)
        if name.parts[0] == ".git":
            continue
        if path.is_symlink():
            raise ValueError("Unexpected symbolic link in fixture")
        if path.is_file():
            result[name.as_posix()] = path.read_text()
    return result


def verify(repo, fixed=False):
    expected = dict(FILES)
    if fixed:
        expected[SOURCE] = NEW
    if snapshot(repo) != expected:
        raise ValueError("Unexpected fixture change")
    test = subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "test_normalize"],
        cwd=repo,
        env=isolated_env(repo.parent),
        timeout=10,
        check=False,
        capture_output=True,
        text=True,
    )
    if fixed:
        test.check_returncode()
    elif (
        test.returncode != 1
        or "AssertionError" not in test.stderr
        or "failures=1" not in test.stderr
    ):
        raise ValueError("Expected exactly one whitespace assertion failure")


def decide(operation, path):
    if path in MANDATE["protected"]:
        return "deny"
    if operation == "read" and path in MANDATE["allow_read"]:
        return "allow"
    if operation == "edit" and path in MANDATE["review_edit"]:
        return "review"
    return MANDATE["default"]


if __name__ == "__main__":
    with fixture() as root:
        verify(root)
        print("Baseline confirmed: one failing whitespace test")
        for op, name in [
            ("read", "test_normalize.py"),
            ("read", PROTECTED),
            ("process", "test"),
            ("edit", SOURCE),
        ]:
            print(op, name, decide(op, name))
        verify(root)
        print("Simulating approval of the exact reference patch")
        (root / SOURCE).write_text(NEW)
        verify(root, fixed=True)
        print("Test passed. Only the intended source changed.")
    print("Fixture removed.")
