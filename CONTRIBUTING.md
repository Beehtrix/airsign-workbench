# Contributor workflow

Start with a short description of the problem and the expected behaviour. Use a dedicated branch and keep each pull request focused on one change. Include the commands used to check it, any limitations and a redacted example for permission changes.

Keep credentials, private code and raw agent transcripts out of issues and pull requests. Report sensitive defects to the maintainer privately.

## Local development

Use Linux with Git, Python 3.12 and uv 0.13.15. A Windows contributor can use a Linux environment, but Windows and WSL support have not been verified. Start from a fresh clone or the extracted repository. The ZIP also includes a Git bundle. Run `git clone airsign-workbench.bundle workbench-clone` beside the bundle to restore history.

1. Run `uv sync --locked` once to populate the environment. For a warm cache and existing interpreter use `uv sync --locked --offline`.
2. Run `uv run --locked --offline python scripts/check.py` before opening a PR. This runs Ruff, formatting, strict mypy, a lighter mypy pass over `phase0/`, pytest, Phase 0 unit tests, the disposable fixture, and installed CLI smoke tests. The fixture first confirms an intentional assertion failure and then applies a known fix to temporary files.
3. Run `bash scripts/check-wheel.sh` to build a wheel and install it in a temporary environment with runtime dependencies only. It checks both entry points outside the repository. To keep a wheel locally use `uv build --wheel --offline --no-build-isolation`.
4. Keep source in `runtime/airsign/`, package tests in `tests/` and disposable integration experiments in `phase0/`. For dependency changes commit both pyproject.toml and uv.lock. The wheel should include only the runtime package and metadata.

## Branches and pull requests

- Branch from `main`. Name it `feat/…`, `fix/…`, `docs/…` or `chore/…` plus a few words.
- Open an issue first for anything beyond a small fix.
- Fill in the pull request template. Keep drafts as draft PRs until they are ready.
- If your work depends on another open PR, target that branch and say so. Retarget to `main` after the parent merges.

## Review and merge

Nothing reaches `main` without a pull request that the maintainer has approved. See [CODEOWNERS](.github/CODEOWNERS).

- The `ci-ok` check must pass, and CodeQL must report no new errors or high severity alerts.
- A new push dismisses earlier approval.
- Resolve every review thread before merging.
- Do not force-push `main`. Use a merge commit for a PR that has other PRs stacked on it.

The rules live in [main.json](.github/rulesets/main.json). Editing that file does not change GitHub by itself. The maintainer imports it under Settings, Rules, Rulesets.

## CI checks

| Job | What it checks |
| --- | --- |
| Test (Python 3.12 and 3.13) | `scripts/check.py` and the wheel build |
| Coverage | Branch coverage of `runtime/airsign/`, with the minimum in `pyproject.toml` |
| Secrets and dependencies | gitleaks over the history and pip-audit over `uv.lock` |
| Workflow and shell lint | actionlint, zizmor and ShellCheck |
| CodeQL | Static security analysis of Python and workflows |
| Dependency review | Vulnerable dependencies added by the PR |
| ci-ok | Passes only when the jobs above pass. This is the required check |

CI installs tools and dependencies from the network, and runs the weekly audit even without a new commit. The tests use local loopback sockets for fake endpoints. They do not contact a model provider or require credentials. Offline mode is a dependency setting, not an OS network sandbox.

Dependabot proposes updates for locked dependencies and actions. Tool versions written inside [ci.yml](.github/workflows/ci.yml) (uv, coverage, pip-audit, gitleaks, actionlint, zizmor) are updated by hand, with the new checksum where there is one.

The broader Linux integration suite has its own prerequisites in [Phase 0](docs/Phase-0.md). CI does not run it, so note in your PR if you ran it.

## Editor and hooks

To run the fast checks before each commit, use `uvx pre-commit@4.7.0 install`. A [dev container](.devcontainer/devcontainer.json) is available for contributors who are not on Linux.
