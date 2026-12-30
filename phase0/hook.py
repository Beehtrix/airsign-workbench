"""Fixture-only Claude Code hook. Test channel assumes a cooperative local client."""

import json
import socket
import sys
from pathlib import Path

from fixture import NEW, OLD, SOURCE, decide

root = Path.cwd()
channel = root.parent / "control"
request = json.load(sys.stdin)
tool = request["tool_name"]
args = request["tool_input"]
if args.get("replace_all") is False:
    args.pop("replace_all")
op = {"Read": "read", "Edit": "edit"}.get(tool, "process")
path = args.get("file_path", "")
name = str(Path(path).relative_to(root)) if path.startswith(str(root) + "/") else ""
decision = decide(op, name)
if decision == "review":
    decision = "deny"
    if (
        name == SOURCE
        and args
        == {"file_path": str(root / SOURCE), "old_string": OLD, "new_string": NEW}
        and (root / SOURCE).read_text() == OLD
    ):
        with socket.socket() as client:
            client.settimeout(3)
            try:
                client.connect(("127.0.0.1", int((channel / "port").read_text())))
                client.sendall(b"reference-patch-v1")
                answer = client.recv(32)
                if not answer:
                    (channel / "disconnected").touch()
                if answer == b"approve" and (root / SOURCE).read_text() == OLD:
                    decision = "allow"
            except TimeoutError:
                (channel / "timeout").touch()
                decision = "deny"
            except OSError:
                (channel / "offline").touch()
                decision = "deny"
with (channel / "events").open("a") as log:
    print(tool, decision, file=log)
print(
    json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision,
                "permissionDecisionReason": "Fixture mandate",
            }
        }
    )
)
