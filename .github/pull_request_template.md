## Summary

<!-- What changes, and why. Link the issue: "Closes #123". -->

## Changes and user impact

## How it was tested

<!-- Commands you ran and what you saw. Redact paths, keys and private code. -->

## Security impact

<!-- Does this touch permissions, approvals, the sandbox, credentials, stored data or CI? Write "none" if not. -->

## Coverage limits and recovery

<!-- What is not covered, and how to undo the change if it goes wrong. -->

## Checklist

- [ ] One focused change, with tests for new behaviour
- [ ] `uv run --locked --offline python scripts/check.py` passes
- [ ] Updated relevant documentation
- [ ] Checked for secrets and private data
- [ ] Dependency changes include both `pyproject.toml` and `uv.lock`
- [ ] Stacked PR: the parent PR is named above
