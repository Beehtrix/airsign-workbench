"""AW-020. Only run a fixed worker on a disposable fixture, never user input."""

import ctypes
import errno
import json
import os
import subprocess
import tempfile
from pathlib import Path

from .fixture import FILES, SOURCE, fixture, verify
from .restricted import inspect, project, promote

BWRAP = "/usr/bin/bwrap"
PYTHON = "/usr/bin/python3.13"
LIBDIR = "/lib/x86_64-linux-gnu"
PROBE = Path(__file__).resolve().with_name("worker_probe.py")
EXPECTED = {"protocol": 1, "worker": "passed", "child": "passed", "scratch": "edited"}


def socket_filter(output):
    """Export a mandatory libseccomp filter for bwrap to load before exec."""
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    allow = 0x7FFF0000
    deny = 0x00050000 | errno.EPERM
    ctx = ctypes.c_void_p(lib.seccomp_init(allow))
    if not ctx.value:
        raise RuntimeError("Cannot initialize seccomp")
    try:
        for name in (b"socket", b"socketpair", b"io_uring_setup"):
            nr = lib.seccomp_syscall_resolve_name(name)
            if nr < 0 or lib.seccomp_rule_add(ctx, deny, nr, 0) != 0:
                raise RuntimeError("Cannot install required rule")
        if (
            lib.seccomp_export_bpf(ctx, output.fileno()) != 0
            or not os.fstat(output.fileno()).st_size
        ):
            raise RuntimeError("Cannot export seccomp")
        output.seek(0)
    finally:
        lib.seccomp_release(ctx)


def base_mounts(work):
    args = [
        BWRAP,
        "--unshare-user",
        "--unshare-pid",
        "--unshare-ipc",
        "--unshare-uts",
        "--disable-userns",
        "--cap-drop",
        "ALL",
        "--clearenv",
        "--new-session",
        "--die-with-parent",
    ]
    for path in (
        PYTHON,
        "/usr/lib/python3.13",
        "/lib64/ld-linux-x86-64.so.2",
        *(
            LIBDIR + "/" + name
            for name in ("libc.so.6", "libm.so.6", "libz.so.1", "libexpat.so.1")
        ),
    ):
        args.extend(["--ro-bind", path, path])
    args.extend(
        [
            "--ro-bind",
            str(PROBE),
            "/probe.py",
            "--ro-bind",
            str(work / "test_normalize.py"),
            "/work/test_normalize.py",
            "--bind",
            str(work / SOURCE),
            "/work/" + SOURCE,
            "--remount-ro",
            "/",
            "--chdir",
            "/work",
        ]
    )
    return args


def command(original, work, fd):
    args = base_mounts(work)
    args.extend(
        [
            "--seccomp",
            str(fd),
            "--",
            PYTHON,
            "-IBS",
            "/probe.py",
            str(original),
        ]
    )
    return args


def execute(original, work):
    inspect(work)
    with tempfile.TemporaryFile() as rules:
        socket_filter(rules)
        fd = rules.fileno()
        result = subprocess.run(
            command(original, work, fd),
            pass_fds=(fd,),
            env={},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
    if json.loads(result.stdout) != EXPECTED or result.stderr:
        raise RuntimeError("Invalid worker evidence")
    inspect(work, changed=True)
    verify(original)


def run(approved=False):
    if type(approved) is not bool:
        raise ValueError("Expected a boolean review decision")
    with fixture() as original:
        verify(original)
        work = original.parent / "projection"
        project(original, work)
        # Positive control. The same account can open each target for read and
        # write outside the worker. No flags create, truncate or modify it.
        for name in (*FILES, ".git/HEAD"):
            for flags in (os.O_RDONLY, os.O_WRONLY):
                os.close(os.open(original / name, flags))
        git_head = (original / ".git/HEAD").read_bytes()
        execute(original, work)
        if git_head != (original / ".git/HEAD").read_bytes():
            raise RuntimeError("Git HEAD changed")
        if promote(original, work, approved=approved) is not approved:
            raise RuntimeError("Unexpected decision")
        verify(original, fixed=approved)
        print(
            "PASS worker + child | original access denied | scratch edited |",
            "approved and verified" if approved else "rejected and unchanged",
        )


if __name__ == "__main__":
    for decision in (False, True):
        run(decision)
