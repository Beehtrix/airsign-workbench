import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from airsign.contracts import Mandate, Session
from airsign.policy import Request
from airsign.receipts import Proposal, complete, propose, replay
from airsign.registry import registry

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/mandate.json"


def test_process_restart_and_redaction(tmp_path: Path) -> None:
    def cli(*args: str, ok: bool = True) -> str:
        proc = subprocess.run(
            [sys.executable, "-m", "airsign", *args, "--root", str(tmp_path)],
            env={**os.environ, "XDG_STATE_HOME": str(tmp_path / "state")},
            text=True,
            capture_output=True,
            timeout=12,
        )
        assert proc.returncode == (0 if ok else 2), proc.stderr
        return proc.stdout

    cli("init")
    session = Session.model_validate_json(
        cli("session", "start", str(EXAMPLE), "--provider", "local", "--agent", "demo")
    )
    sid = str(session.binding.session_id)
    cli(
        "session",
        "preview",
        sid,
        "edit",
        "src/normalize.py",
        "--actions-used",
        "0",
        "--elapsed-seconds",
        "1",
    )
    assert cli("session", "replay", sid) == ""

    def record(op: str, path: str) -> str:
        return cli("session", "propose", sid, op, path, "--expected-revision", "1")

    first = record("read", "src/normalize.py")
    second = record("edit", "src/normalize.py")
    third = record("secret-command-912", "secret-path-345")
    assert [json.loads(x)["outcome"] for x in (first, second, third)] == [
        "allow",
        "review",
        "deny",
    ]
    cli(
        "session", "finish", sid, json.loads(second)["action_id"], "succeeded", ok=False
    )
    done = cli("session", "finish", sid, json.loads(first)["action_id"], "succeeded")
    cli("session", "finish", sid, json.loads(first)["action_id"], "failed", ok=False)
    history = cli("session", "replay", sid)
    assert history == cli("session", "replay", sid)
    assert [json.loads(line) for line in history.splitlines()] == [
        json.loads(x) for x in (first, second, third, done)
    ]
    assert "normalize.py" not in history and "secret-" not in history
    assert b"secret-" not in (tmp_path / "state/airsign/registry.sqlite3").read_bytes()
    assert not (tmp_path / "src").exists()


def test_serialized_budget_and_revisions(tmp_path: Path) -> None:
    db = tmp_path / "db"
    mandate = Mandate.model_validate_json(EXAMPLE.read_bytes())
    with registry(db, tmp_path, "owner", register=True) as store:
        session = store.start("local", "agent", mandate)
        other = store.start("local", "other", mandate)
    sid = session.binding.session_id
    request = Request(
        binding=session.binding,
        agent_instance_id=session.agent.instance_id,
        operation="read",
        path="src/normalize.py",
    )

    def submit(_: int) -> Proposal:
        with registry(db, tmp_path, "owner") as store:
            return propose(store, request)

    with ThreadPoolExecutor(max_workers=4) as pool:
        events = sorted(pool.map(submit, range(13)), key=lambda e: e.sequence)
    assert [e.usage.actions_used for e in events] == list(range(13))
    assert [e.outcome for e in events] == ["allow"] * 12 + ["deny"]
    with registry(db, tmp_path, "owner") as store:
        assert replay(store, sid) == events
        assert not replay(store, other.binding.session_id)
        with pytest.raises(ValueError, match="pending"):
            complete(store, other.binding.session_id, events[0].action_id, "failed")
        with pytest.raises(ValueError, match="Agent"):
            propose(store, request.model_copy(update={"agent_instance_id": uuid4()}))
        with pytest.raises(ValueError, match="allowed"):
            complete(store, sid, events[-1].action_id, "failed")
        skipped = complete(store, sid, events[-1].action_id, "skipped")
        revised = store.revise(sid, session.binding, mandate)
        with pytest.raises(ValueError, match="Stale"):
            complete(store, sid, events[0].action_id, "failed")
        with pytest.raises(ValueError, match="revision"):
            propose(store, request)
        latest = propose(store, request.model_copy(update={"binding": revised.binding}))
        assert latest.usage.actions_used == 13 and latest.sequence == 15
        assert replay(store, sid) == [*events, skipped, latest]
    with registry(db, tmp_path, "owner") as store:
        store.db.execute("DELETE FROM receipts WHERE sequence=2")
        with pytest.raises(ValueError, match="timeline"):
            replay(store, sid)
