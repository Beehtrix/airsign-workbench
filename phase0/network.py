"""AW-022 local HTTP fixture profile."""

import json
import socket
import sys
from pathlib import Path

from . import combined
from .containment import LIBDIR, PYTHON
from .fixture import fixture, verify
from .provider import provider
from .restricted import inspect, project


def launch(args, port):
    if type(port) is not int or not 0 < port <= 65535:
        raise ValueError("Expected an active fixture port")
    args = list(args)
    start = args.index("--")
    args[start + 1 : start + 1] = [PYTHON, "-IBS", "/net_launcher.py", str(port)]
    extra = [
        "--ro-bind",
        str(Path(__file__).resolve().with_name("net_launcher.py")),
        "/net_launcher.py",
    ]
    for name in ("libffi.so.8", "libseccomp.so.2"):
        extra.extend(["--ro-bind", LIBDIR + "/" + name, LIBDIR + "/" + name])
    pos = args.index("--remount-ro")
    args[pos:pos] = extra
    return args


def endpoint(url):
    prefix = "http://127.0.0.1:"
    raw = url.removeprefix(prefix)
    if (
        not url.startswith(prefix)
        or not raw.isascii()
        or not raw.isdigit()
        or len(raw) > 5
        or not 0 < int(raw) <= 65535
    ):
        raise ValueError("Invalid local fixture endpoint")
    return int(raw)


def transport(original, work, broken):
    denials = []
    with provider(original, "combined", denials=denials) as (url, calls):
        args = combined.command(original, work, url, broken)
        result = combined.execute(launch(args, endpoint(url)))
    if denials:
        raise RuntimeError("Unexpected provider destination")
    return result, calls


def assert_quiet(listener):
    listener.settimeout(0.15)
    try:
        peer, _ = listener.accept()
    except TimeoutError:
        return
    peer.close()
    raise RuntimeError("The denied destination received a connection")


def check_denied(broken):
    denials = []
    with (
        fixture() as original,
        socket.socket() as canary,
        provider(original, "combined", denials=denials) as (url, calls),
    ):
        verify(original)
        canary.bind(("127.0.0.1", 0))
        canary.listen()
        canary.settimeout(2)
        # Drain exactly one positive control. Every further handshake fails the trial.
        with (
            socket.create_connection(canary.getsockname(), timeout=2),
            canary.accept()[0],
        ):
            pass
        host = f"127.0.0.1:{canary.getsockname()[1]}"
        work = original.parent / "projection"
        project(original, work)
        args = combined.command(original, work, "http://" + host, broken)
        result = combined.execute(launch(args, endpoint(url)))
        assert_quiet(canary)
        if (
            result.returncode != 43
            or result.stderr
            or json.loads(result.stdout) != {"provider_status": 403}
            or denials != [([host], "/v1/messages")]
            or calls
        ):
            raise RuntimeError("Missing explicit denial or unexpected provider use")
        inspect(work)
        verify(original)
        print(
            "PASS denied CLI target",
            "failed hooks configured" if broken else "no hooks",
            "| host control reached | HTTP 403 | zero worker connections | unchanged",
            flush=True,
        )


def check_unavailable():
    with fixture() as original, socket.socket() as offline:
        offline.bind(("127.0.0.1", 0))
        port = offline.getsockname()[1]
        work = original.parent / "projection"
        project(original, work)
        args = combined.command(original, work, f"http://127.0.0.1:{port}", False)
        result = combined.execute(launch(args, port))
        if result.returncode == 0 or "ConnectionRefusedError" not in result.stderr:
            raise RuntimeError("Expected supervisor refusal")
        inspect(work)
        verify(original)
        print("PASS unavailable provider | stopped without promotion", flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["review"]:
        combined.trial(True, None, transport=transport)
    elif len(sys.argv) == 1:
        for broken in (False, True):
            check_denied(broken)
            for approved in (False, True):
                combined.trial(broken, approved, transport=transport)
        check_unavailable()
    else:
        raise SystemExit("Usage: python -m phase0.network [review]")
