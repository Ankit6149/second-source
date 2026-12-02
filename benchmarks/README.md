# Public benchmark corpus

This is the public scoreboard corpus for Second Source. Each case is
a small target application whose source the engine never reads: the
runner boots it in a managed sandbox process, runs a full
investigation (discovery → probe wave → inferred spec → held-out
verification), and records the held-out result.

## Run it

From the repository root:

    python -m benchmarks.run_benchmarks

Exit code 0 means every release gate passed. Results land in
`results/latest.json` and `SCOREBOARD.md`. Every case is published,
pass or fail — a corpus that only prints wins measures nothing.

## Cases

| Case | What it stresses |
| --- | --- |
| `notes-quirks` | Validation quirks: whitespace trim, empty-title rejection with its own error body, case-insensitive unique titles (409), bounded `priority` default 3, unknown-field rejection, server timestamps |
| `paginated-widgets` | `limit`/`offset` list slicing inferred from behavior |
| `auth-items` | Scripted JSON login, anonymous-boundary probes, per-user isolation measured with a second persona (404 across owners) |

## Gates

A case passes only if the run completes with zero held-out failures,
determinate rate ≥ 0.98, and verdict `match_on_measured_cases`.
Indeterminate cases never count as passes. Gate logic lives in
`run_benchmarks.py` (`evaluate_gates`) and is unit-tested in
`tests/test_benchmark_gates.py`; see `docs/RELEASE_GATES.md` for how
the corpus fits into releases.

## Adding a case

1. Create `benchmarks/targets/<name>.py` exposing `app` (a FastAPI
   app) and `CASE` (id, title, scope kwargs, env vars to set,
   personas).
2. The app must expose `GET /health` and a `POST /__reset__` hook
   that restores pristine state (the engine proves reset with a
   canary before trusting any result).
3. Add the module name to `CASE_MODULES` in `run_benchmarks.py`.
4. Run the corpus. If the engine falls short, that is a finding:
   fix the engine (with a failing-first test) or document the gap —
   never weaken the case or the gates to go green.

Targets must be local, self-contained, and safe to boot unattended:
no network calls, no external services, loopback only.
