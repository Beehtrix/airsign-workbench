import json
import platform
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch

from airsign.cli import app
from typer.testing import CliRunner

runner = CliRunner()


def test_help() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "doctor" in result.stdout


def test_installed_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == f"AirSign Workbench {version('airsign-workbench')}"


def test_diagnostics() -> None:
    with patch("airsign.cli.shutil.which", return_value="/usr/bin/git"):
        result = runner.invoke(app, ["doctor", "--json"])
    assert result.exit_code == 0
    assert json.loads(result.stdout) == {
        "version": version("airsign-workbench"),
        "python": platform.python_version(),
        "git_on_path": True,
        "protected_mode": False,
    }


def test_missing_git() -> None:
    with patch("airsign.cli.shutil.which", return_value=None):
        result = runner.invoke(app, ["doctor", "--json"])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["git_on_path"] is False


def test_module_outside_repo(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-I", "-m", "airsign", "doctor"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Protected mode is disabled" in result.stdout
    assert not list(tmp_path.iterdir())


def test_no_agent_commands() -> None:
    assert runner.invoke(app, ["run"]).exit_code == 2
