# Linux experiments

These experiments use temporary Git repositories, fake protected data and scripted local responses. The agent profiles run the real CLI. The hook-only baseline intentionally reproduces a case where a failed hook exposes the fake marker. Run in a disposable environment with synthetic data only.

## Setup

The reference host was Debian 13 x86-64 with Git, Python 3.12, system Python 3.13, Bubblewrap 0.12, libffi.so.8 and libseccomp.so.2. The OS experiments depend on that image’s library paths, unprivileged namespaces and seccomp user notification. The optional Codex diagnostic needs the Codex CLI.

```bash
npm install --prefix .airsign/cli --no-audit --no-fund @anthropic-ai/claude-code@2.1.358
export PATH="$PWD/.airsign/cli/node_modules/.bin:$PATH"
python3 -m phase0.fixture
python3 -m phase0.network review
```

The review demo displays a proposed edit after the CLI stops. Type `APPLY` exactly and press Enter within 60 seconds to change the temporary original. Any other line, a disconnect before the newline, an input error or a timeout leaves the original unchanged. Use a dedicated terminal or pipe. A preloaded approval line also works, so this experiment cannot establish the identity or presence of a human reviewer. The fixture is removed after the run.

## Reproduce the evidence

Run `python3 -m phase0.readiness` to generate Markdown and JSON reports in `.airsign/readiness/`. The runner includes the native and hook-only baselines, restricted file tools, worker containment, combined CLI, local provider and scripted review checks. The review checks use the real CLI with a scripted local provider and failed hooks. They compare a complete approval line, closed input, a disconnect after the five letters of `APPLY`, and a silent pipe held open for the full minute. Each run verifies the temporary original after the decision. The silent check adds at least a minute to the assessment. Compare individual runs with the trial traces in this directory. A successful assessment covers offline development only.

The combined filesystem profile shares host networking. The separate network experiment uses a supervisor and local HTTP fixture. It does not establish production HTTPS policies, provider identity or containment of arbitrary code. The Codex diagnostic may be blocked on hosts where the sandbox cannot initialize its network namespace.
