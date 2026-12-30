"""Offline checks after uv sync. No provider integration trials run here."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    python = sys.executable
    env = {
        k: os.environ[k]
        for k in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "LANG")
        if k in os.environ
    }
    env.update(UV_OFFLINE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONNOUSERSITE="1")
    for command in [
        [python, "-m", "ruff", "check", "runtime", "scripts", "tests"],
        [python, "-m", "ruff", "format", "--check", "runtime", "scripts", "tests"],
        [python, "-m", "mypy"],
        [python, "-m", "pytest", "-q"],
        [python, "-m", "unittest", "discover", "-q"],
        [python, "-m", "phase0.fixture"],
        ["airsign", "--version"],
        ["airsign", "doctor", "--json"],
    ]:
        print("+", *command, flush=True)
        subprocess.run(command, cwd=ROOT, env=env, check=True)


if __name__ == "__main__":
    main()
