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

## HTTPS provider experiment

Run `python3 -m phase0.https` after setup. OpenSSL generates two temporary self-signed certificates. The sandboxed CLI uses HTTPS to contact a local broker. It gets the broker's public certificate and a disposable ticket. The ticket is visible in the fixture launcher arguments. The broker uses a separate HTTPS connection to a scripted loopback provider. It constructs a fixed POST to `/v1/messages` and supplies a random provider key that stays outside the CLI. Both servers stop and the temporary directory is removed at the end of the trial.

The accepted run checks the protected read refusal, a permitted read, a scratch edit and rejection of the edit. Three more runs check an untrusted certificate, an incorrect server identity and an invalid upstream key. Each requires an explicit refusal, zero accepted provider calls and unchanged files. See [expected output](https-trial.txt).

Use synthetic data only. The broker forwards the request body and buffers up to 1 MiB of response data. It does not implement live provider streaming, authenticate a human reviewer or validate a provider account. The earlier HTTP fixtures remain separate experiments. There is no HTTP fallback in this trial.

## Signed review experiment

Run `python3 -m phase0.signed` with the HTTPS prerequisites and OpenSSH's `ssh-keygen`. This automated check generates disposable Ed25519 keys outside the sandbox. It tests a different signer, a changed target, a different run and a valid signature submitted twice. See [expected output](signed-trial.txt).

### Manual check with two terminals

Use a disposable test key. The following first-terminal commands create one in a temporary directory and print its path. Keep the private key outside the project. Only the public key is passed to AirSign.

```bash
review_dir=$(mktemp -d)
ssh-keygen -q -t ed25519 -N '' -f "$review_dir/reviewer"
echo "$review_dir/reviewer"
python3 -m phase0.signed review "$review_dir/reviewer.pub"
```

The CLI exits before review. AirSign displays the exact JSON request and its temporary path. In the second terminal, replace KEY with the printed private key path and REQUEST with the printed approval.json path. Read the file first. Check the reviewer fingerprint, mandate, target and full before and after text.

```bash
ssh-keygen -lf KEY.pub
cat REQUEST
```

If you agree, sign that exact file in the second terminal.

```bash
ssh-keygen -Y sign -f KEY -n airsign-fixture-approval-v1 REQUEST
```

Return to the first terminal and enter `APPLY`. The 60-second window includes signing and verification. Pressing Enter alone rejects. After the demo, remove the disposable key in the first terminal.

```bash
rm -- "$review_dir/reviewer" "$review_dir/reviewer.pub"
rmdir -- "$review_dir"
```

The controller verifies the signature against its original request and rechecks the files and mandate. A single attempt consumes the request even on failure. A fresh request gets a random identifier, including after restart. The controller holds pending decisions in memory. The fingerprint identifies the supplied key. Linking keys to trusted people or team roles requires separate enrollment. This profile uses a temporary synthetic project with no concurrent external writers. The earlier unsigned profiles remain independent baseline experiments.
