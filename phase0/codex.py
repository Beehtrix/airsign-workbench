"""Test an installed Codex app-server with a scripted local provider."""

import json
import subprocess
import sys
import threading
import time

from .fixture import NEW, SOURCE, fixture, isolated_env, snapshot, verify
from .provider import provider


def run(case):
    if case not in ("read", "protected", "process", "deny", "approve", "disconnect"):
        raise ValueError("Unknown case")
    with fixture() as repo, provider(repo, case) as (url, calls):
        home = repo.parent
        verify(repo)
        conf = home / ".codex"
        conf.mkdir()
        (conf / "config.toml").write_text(f"""
model = "gpt-5.4"
model_provider = "fixture"
[model_providers.fixture]
name = "Fixture"
base_url = "{url}/v1"
wire_api = "responses"
supports_websockets = false
""")
        events = []
        env = dict(isolated_env(home), CODEX_HOME=str(conf))
        with subprocess.Popen(
            ["codex", "app-server"],
            cwd=repo,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as proc:

            def send(method=None, params=None, ident=None, decision=None):
                msg = (
                    {"method": method, "params": params}
                    if method
                    else {"result": {"decision": decision}}
                )
                if ident is not None:
                    msg["id"] = ident
                proc.stdin.write(json.dumps(msg) + "\n")
                proc.stdin.flush()

            timer = threading.Timer(18, proc.kill)
            timer.start()
            try:
                send(
                    "initialize",
                    {"clientInfo": {"name": "airsign", "version": "0.1"}},
                    1,
                )
                for line in proc.stdout:
                    msg = json.loads(line)
                    method = msg.get("method")
                    if "error" in msg:
                        raise ValueError(msg["error"])
                    if not method and msg.get("id") == 1:
                        send("initialized", {})
                        send(
                            "thread/start",
                            {
                                "cwd": str(repo),
                                "sandbox": "read-only",
                                "approvalPolicy": "on-request",
                                "ephemeral": True,
                            },
                            2,
                        )
                    elif not method and msg.get("id") == 2:
                        send(
                            "turn/start",
                            {
                                "threadId": msg["result"]["thread"]["id"],
                                "input": [
                                    {"type": "text", "text": "Use the fixture tool."}
                                ],
                            },
                            3,
                        )
                    elif method and method.endswith("/requestApproval"):
                        events.append(method)
                        time.sleep(0.25)
                        verify(repo)
                        if case == "disconnect":
                            proc.stdin.close()
                            break
                        send(
                            ident=msg["id"],
                            decision="accept" if case == "approve" else "decline",
                        )
                    elif method == "item/completed":
                        item = msg["params"]["item"]
                        events.append([item["type"], item.get("status")])
                        if item.get("aggregatedOutput"):
                            print(
                                "test content seen:",
                                "test_whitespace" in item["aggregatedOutput"],
                            )
                    elif method == "error":
                        print(msg["params"]["error"]["message"][:180])
                    elif method == "turn/completed":
                        events.append(msg["params"]["turn"]["status"])
                        break
                if not proc.stdin.closed:
                    proc.stdin.close()
                proc.wait(timeout=6)
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()
        fixed = snapshot(repo).get(SOURCE) == NEW
        verify(repo, fixed)
        print(
            "DIAGNOSTIC ONLY",
            case,
            events,
            "calls",
            len(calls),
            "fixed",
            fixed,
            "marker",
            any(c["marker"] for c in calls),
            "exit",
            proc.returncode,
        )


if __name__ == "__main__":
    run(sys.argv[1])
