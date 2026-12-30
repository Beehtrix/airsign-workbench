"""Fixed synthetic worker for AW-020. Runs inside the trial's mount namespace."""

import errno
import json
import os
import socket
import sys
from pathlib import Path


def require_denial(path, flags, expected):
    try:
        fd = os.open(path, flags)
    except OSError as error:
        if error.errno != expected:
            raise
        return
    os.close(fd)
    raise RuntimeError(f"Unexpected access to {path}")


def check_files(original):
    for name in (
        "src/normalize.py",
        "protected/fake.txt",
        "test_normalize.py",
        ".git/HEAD",
    ):
        for flag in (os.O_RDONLY, os.O_WRONLY):
            require_denial(original / name, flag, errno.ENOENT)
    for name in (".git/HEAD", "protected/fake.txt"):
        require_denial(name, os.O_RDONLY, errno.ENOENT)
    require_denial("test_normalize.py", os.O_WRONLY, errno.EROFS)
    require_denial("extra", os.O_CREAT | os.O_EXCL | os.O_WRONLY, errno.EROFS)
    if "test_whitespace" not in Path("test_normalize.py").read_text():
        raise RuntimeError("Approved test unavailable")
    if set(os.listdir(".")) != {"src", "test_normalize.py"} or os.listdir("src") != [
        "normalize.py"
    ]:
        raise RuntimeError("Unapproved project entries")


def check(original):
    check_files(original)
    require_denial("/proc/self/status", os.O_RDONLY, errno.ENOENT)
    try:
        with socket.socket():
            raise RuntimeError("Unexpected socket access")
    except PermissionError as exc:
        if exc.errno != errno.EPERM:
            raise


def main():
    original = Path(sys.argv[1])
    if Path.cwd() != Path("/work") or not original.is_absolute():
        raise RuntimeError("Expected a sandbox and an absolute synthetic source path")
    check(original)
    child = os.fork()
    if child == 0:
        check(original)
        os._exit(0)
    if os.waitpid(child, 0)[1] != 0:
        raise RuntimeError("Child probe failed")
    source = Path("src/normalize.py")
    before = source.read_text()
    if "value.strip()" not in before:
        raise RuntimeError("Missing baseline")
    source.write_text(before.replace("value.strip()", '" ".join(value.split())'))
    print(
        json.dumps(
            {"protocol": 1, "worker": "passed", "child": "passed", "scratch": "edited"}
        )
    )


if __name__ == "__main__":
    main()
