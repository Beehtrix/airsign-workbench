import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from airsign.contracts import Mandate, Session, Workspace
from pydantic import ValidationError

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/mandate.json"


def test_concurrent_sessions(tmp_path: Path) -> None:
    def cli(root: Path, *args: str, ok: bool = True) -> str:
        proc = subprocess.run(
            [sys.executable, "-m", "airsign", *args, "--root", str(root)],
            env={**os.environ, "XDG_STATE_HOME": str(tmp_path / "state")},
            text=True,
            capture_output=True,
            check=False,
            timeout=12,
        )
        assert proc.returncode == (0 if ok else 2), proc.stderr
        return proc.stdout

    def start(root: Path) -> Session:
        return Session.model_validate_json(
            cli(
                root,
                "session",
                "start",
                str(EXAMPLE),
                "--provider",
                "local",
                "--agent",
                "reviewer",
            )
        )

    a, b = tmp_path / "a", tmp_path / "b"
    for directory in (a, b):
        directory.mkdir()
        cli(directory, "init")
    with ThreadPoolExecutor(max_workers=3) as pool:
        first, second, other = pool.map(start, (a, a, b))
    assert first.binding.session_id != second.binding.session_id
    assert first.agent.instance_id != second.agent.instance_id
    assert (
        first.binding.project_id
        == second.binding.project_id
        != other.binding.project_id
    )
    alias = tmp_path / "alias"
    alias.symlink_to(a, target_is_directory=True)
    assert (
        Workspace.model_validate_json(cli(alias, "init")).project_id
        == first.binding.project_id
    )
    sid = str(first.binding.session_id)
    cli(b, "session", "show", sid, ok=False)
    revised = tmp_path / "revision.json"
    revised.write_text(
        first.mandate.model_copy(update={"objective": "Review only"}).model_dump_json()
    )
    args = (
        "session",
        "revise",
        sid,
        str(revised),
        "--expected-revision",
        "1",
        "--project-id",
    )
    cli(a, *args, str(other.binding.project_id), ok=False)
    project = str(first.binding.project_id)
    new = Session.model_validate_json(cli(a, *args, project))
    assert new.binding.revision == 2 and new.agent == first.agent
    cli(a, *args, project, ok=False)
    assert (
        Session.model_validate_json(cli(a, "session", "show", sid, "--revision", "1"))
        == first
    )
    assert Session.model_validate_json(cli(a, "session", "show", sid)) == new
    assert (
        Session.model_validate_json(
            cli(a, "session", "show", str(second.binding.session_id))
        )
        == second
    )


@pytest.mark.parametrize(
    "change",
    [
        {"objective": " "},
        {"success_criteria": []},
        {"unknown": True},
        {"scope": {"read": ["../secret"]}},
        {"scope": {"read": ["/outside"]}},
        {"scope": {"exclude": ["private"], "read": ["private/a"]}},
        {"limits": {"max_actions": True, "max_seconds": 1}},
        {"limits": {"max_actions": 1, "max_seconds": 0}},
    ],
)
def test_invalid_mandate(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Mandate.model_validate(json.loads(EXAMPLE.read_text()) | change)
