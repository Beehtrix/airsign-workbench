import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from airsign.cli import app
from airsign.contracts import Agent, Binding, Mandate, Session
from airsign.policy import VERSION, Request, Usage, evaluate
from typer.testing import CliRunner

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/mandate.json"
USAGE = Usage(actions_used=0, elapsed_seconds=0)


@pytest.fixture
def session() -> Session:
    return Session(
        binding=Binding(project_id=uuid4(), session_id=uuid4(), revision=1),
        agent=Agent(provider="local", name="reviewer", instance_id=uuid4()),
        mandate=Mandate.model_validate_json(EXAMPLE.read_bytes()),
        recorded_at=datetime.now(UTC),
    )


def proposal(
    session: Session, op: str = "read", path: str = "src/normalize.py"
) -> Request:
    return Request(
        binding=session.binding,
        agent_instance_id=session.agent.instance_id,
        operation=op,
        path=path,
    )


@pytest.mark.parametrize(
    ("op", "path", "outcome", "risk", "rule"),
    [
        ("read", "src/normalize.py", "allow", "low", "read.listed"),
        ("edit", "src/normalize.py", "review", "medium", "edit.listed"),
        ("edit", "tests/test_normalize.py", "deny", "high", "scope.unlisted"),
        ("read", "src/normalize.py/sub", "deny", "high", "scope.unlisted"),
        ("read", ".git/HEAD", "deny", "high", "path.excluded"),
        ("read", "app/.env.local", "deny", "high", "path.protected"),
        ("read", "../file", "deny", "high", "path.invalid"),
        ("read", " src/normalize.py", "deny", "high", "path.invalid"),
        ("delete", "src/normalize.py", "deny", "high", "operation.unsupported"),
    ],
)
def test_decision(
    session: Session, op: str, path: str, outcome: str, risk: str, rule: str
) -> None:
    request = proposal(session, op, path)
    result = evaluate(session, request, USAGE, policy_version=VERSION)
    assert (result.outcome, result.risk, result.rule_id) == (outcome, risk, rule)
    assert result == evaluate(session, request, USAGE, policy_version=VERSION)


@pytest.mark.parametrize(
    ("version", "usage", "rule"),
    [
        (None, USAGE, "policy.unavailable"),
        ("unsupported", USAGE, "policy.unavailable"),
        (VERSION, None, "limits.unknown"),
        (VERSION, Usage(actions_used=12, elapsed_seconds=0), "limits.actions"),
        (VERSION, Usage(actions_used=0, elapsed_seconds=300), "limits.time"),
    ],
)
def test_missing_or_exhausted(
    session: Session, version: str | None, usage: Usage | None, rule: str
) -> None:
    result = evaluate(session, proposal(session), usage, policy_version=version)
    assert result.rule_id == rule and result.outcome == "deny"


@pytest.mark.parametrize(
    "field", ["revision", "session_id", "project_id", "instance_id"]
)
def test_identity(session: Session, field: str) -> None:
    req = proposal(session)
    if field == "instance_id":
        req = req.model_copy(update={"agent_instance_id": uuid4()})
    else:
        binding = req.binding.model_copy(
            update={field: 2 if field == "revision" else uuid4()}
        )
        req = req.model_copy(update={"binding": binding})
    assert (
        evaluate(session, req, USAGE, policy_version=VERSION).rule_id
        == "identity.mismatch"
    )


def test_preview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, session: Session
) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    runner = CliRunner()
    root = ["--root", str(tmp_path)]
    assert runner.invoke(app, ["init", *root]).exit_code == 0
    start = runner.invoke(
        app,
        [
            "session",
            "start",
            str(EXAMPLE),
            "--provider",
            "local",
            "--agent",
            "reviewer",
            *root,
        ],
    )
    sid = json.loads(start.stdout)["binding"]["session_id"]
    result = runner.invoke(
        app,
        [
            "session",
            "preview",
            sid,
            "edit",
            "src/normalize.py",
            "--actions-used",
            "0",
            "--elapsed-seconds",
            "0",
            *root,
        ],
    )
    assert result.exit_code == 0
    assert json.loads(result.stdout)["outcome"] == "review"
    assert not (tmp_path / "src").exists()
