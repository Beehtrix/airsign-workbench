# AirSign Workbench

Give developers a way to see what a coding agent intends to do, control consequential actions before they happen and review the evidence afterwards.

**Phase 1 development · 0.1.0.dev0** · The installable CLI checks the local environment. Agent execution and protected mode remain disabled. This is a separate project from the AirSign gesture extension.

## Quick start

Use Python 3.12, Git and uv 0.13.15 on Linux. Run these commands from the repository root. Initial setup downloads the locked dependencies unless the uv cache is populated.

```bash
uv sync --locked
uv run --offline --locked airsign --version
uv run --offline --locked airsign doctor
uv run --offline --locked python scripts/check.py
bash scripts/check-wheel.sh
```

Use `airsign doctor --json` inside the environment for machine-readable results. The command reports the installed version, Python version and whether Git is on PATH. It returns exit 1 if Git is missing. No agent CLI, model account or API key is required.

The project name is `airsign-workbench`. The package and executable are both `airsign`. See [contributor setup](CONTRIBUTING.md) for packaging and CI details.

## Experiments

The [Linux experiments](docs/Phase-0.md) use synthetic repositories and scripted tool requests to explore how a developer can review a coding agent’s proposed changes before they reach the original files. The experiments require separate setup. Use disposable data only.

The installed package lives in `runtime/airsign/`. The experimental harness lives in `phase0/` and is excluded from the wheel.
