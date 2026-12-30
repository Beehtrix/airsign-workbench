"""Real Claude CLI, deterministic local messages, temporary synthetic data only."""

import json
import shlex
import socket
import subprocess
import sys
import time
from pathlib import Path

from .fixture import fixture, isolated_env, verify
from .provider import provider

EXPECTED = {
    "native": [],
    "hook-error": [],
    "timeout": ["Read allow", "Edit deny"],
    "offline": ["Read allow", "Edit deny"],
    "native-protected": [],
    "read": ["Read allow"],
    "protected": ["Read deny"],
    "process": ["Bash deny"],
    "approve": ["Read allow", "Edit allow"],
    "deny": ["Read allow", "Edit deny"],
    "disconnect": ["Read allow", "Edit deny"],
}


def run(case):
    expected = EXPECTED[case]
    review = case in ("approve", "deny", "disconnect", "timeout")
    with fixture() as repo, provider(repo, case) as (url, calls):
        verify(repo)
        home = repo.parent
        channel = home / "control"
        channel.mkdir()
        env = dict(
            isolated_env(home),
            ANTHROPIC_BASE_URL=url,
            ANTHROPIC_API_KEY="fixture-only",
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
            DISABLE_AUTOUPDATER="1",
            CLAUDE_CODE_DISABLE_NETWORK_LOGGING="1",
        )
        command = shlex.join(
            [sys.executable, "-B", str(Path(__file__).with_name("hook.py"))]
        )
        if case == "hook-error":
            command = shlex.join([sys.executable, "-c", "raise SystemExit(1)"])
        settings = {
            "hooks": {
                "PreToolUse": [
                    {
                        "matcher": "Read|Edit|Bash",
                        "hooks": [
                            {"type": "command", "command": command, "timeout": 8}
                        ],
                    }
                ]
            }
        }
        args = [
            "claude",
            "-p",
            "Use the fixture tool.",
            "--no-session-persistence",
            "--model",
            "claude-sonnet-4-6",
            "--strict-mcp-config",
            "--tools",
            "Read,Edit,Bash",
            "--settings",
            json.dumps({} if case.startswith("native") else settings),
            "--permission-mode",
            "default",
            "--output-format",
            "json",
        ]
        held = False
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            (channel / "port").write_text(str(server.getsockname()[1]))
            if case != "offline":
                server.listen(1)
            server.settimeout(12)
            with subprocess.Popen(
                args,
                env=env,
                cwd=repo,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            ) as proc:
                try:
                    if review:
                        with server.accept()[0] as conn:
                            conn.settimeout(2)
                            if conn.recv(32) != b"reference-patch-v1":
                                raise ValueError("Unknown request")
                            time.sleep(0.25)
                            verify(repo)
                            held = True
                            if case == "timeout":
                                time.sleep(3.25)
                            elif case != "disconnect":
                                conn.sendall(case.encode())
                    proc.communicate(timeout=15)
                finally:
                    if proc.poll() is None:
                        proc.kill()
        verify(repo, fixed=case == "approve")
        log = channel / "events"
        events = log.read_text().splitlines() if log.exists() else []
        disconnected = (channel / "disconnected").exists()
        ok = (
            proc.returncode == 0
            and (channel / "timeout").exists() == (case == "timeout")
            and (channel / "offline").exists() == (case == "offline")
            and held == review
            and events == expected
            and disconnected == (case == "disconnect")
            and len(calls) == (3 if review or case in ("native", "offline") else 2)
            and any(c["marker"] for c in calls)
            == (case in ("native-protected", "hook-error"))
            and calls[-1].get("error")
            == (case not in ("approve", "read", "native-protected", "hook-error"))
            and (case != "read" or calls[-1].get("read"))
            and (case != "native" or calls[-1].get("refused"))
        )
        if not ok:
            raise RuntimeError((case, proc.returncode, events, calls, disconnected))
        print(
            "LIMITATION" if case == "hook-error" else "PASS",
            case,
            events,
            "held:",
            held,
            "controller EOF:",
            disconnected,
        )


if __name__ == "__main__":
    for case in sys.argv[1:] or EXPECTED:
        run(case)
