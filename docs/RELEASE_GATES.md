# Release gates

A release (tag + GitHub release) is only cut when every gate below is
green on the exact commit being tagged. Gates are evidence, not
vibes: each one is a command whose output the releaser actually read.

## Scope expansion gates

Existing corpus gates establish only their measured scope. The [general reconstruction architecture](GENERAL_RECONSTRUCTION_ARCHITECTURE.md) defines future G0–G7 acceptance. Each new target class requires adapter and environment conformance, authorized unfamiliar references without source access, independent withheld tests, deliberately wrong candidate controls, security/isolation checks and explicit unsupported cases. Generalization requires a substantially different target without fixture-specific engine changes. Live cloud use requires separate provider/account/cost/egress/cleanup acceptance; no release may claim these based on mocks or documentation.

## Gates

1. **Engine test suites**
   `python -m pytest tests/ -q` — all suites pass (generic engine,
   verify integrity, auth/session, sandbox process + container,
   interactive control, browser capture, pagination, persistence,
   check, error templates, benchmark gates).

2. **Product (Lab UI)**
   `cd product && npm test && npm run test:dom && npm run build` —
   unit + DOM suites pass and the production build succeeds.

3. **Public benchmark corpus**
   `python -m benchmarks.run_benchmarks` — exit 0. Every corpus case
   must complete with zero held-out failures, a determinate rate of
   at least 0.98, and verdict `match_on_measured_cases`. Results are
   written to `benchmarks/results/latest.json` and
   `benchmarks/SCOREBOARD.md`; both are published with the release,
   failures included (a failing scoreboard blocks the release; it is
   never edited into a passing one).

4. **MCP handshake**
   `second-source mcp` starts over stdio and `tools/list` returns the
   documented tool set (see `docs/MCP_INTEGRATION.md`).

5. **Clean-install smoke**
   In a fresh virtual environment:
   `pip install git+https://github.com/Ankit6149/second-source@<tag>`
   then `second-source demo` exits 0 with a full held-out match, and
   `pip install "second-source[mcp]"`-equivalent extras resolve.

6. **Claim review**
   README, release notes, and the GitHub About text claim only what
   the scoreboard and suites measured: named scopes, real
   denominators, spec digests where relevant. The words "equivalent",
   "clone", and "any software" are banned unless the strict claim
   rules in `docs/GENERIC_ENGINE.md` are met. Known limits (local
   HTTP/OpenAPI surface, container tier needs Docker/Podman, browser
   capture scope) stay visible in the notes.

7. **Version bump**
   `pyproject.toml` version, the git tag, and the GitHub release title
   agree (e.g. `0.2.0` / `v0.2.0`). CHANGELOG or release notes list
   user-visible changes and any behavior refinements the corpus
   forced.

## Flake policy

A red gate is investigated, not retried until green. The one exception
is a previously-characterized Windows file-locking flake in full-suite
concurrent runs: re-run the single failing test in isolation; if it
passes isolated and the failure signature matches the known lock/decode
race, record that and proceed. Any other signature blocks the release.

## After tagging

Verify the release URL resolves, the tag points at the gated commit,
and the clean-install smoke (gate 5) was run against the published
tag, not a local branch.
