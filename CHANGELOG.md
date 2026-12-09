# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Verification scores named below cover only their stated measured cases,
references, and spec digests. They are not claims of full equivalence.

## [Unreleased]

### Documentation

- Reaffirm general black-box reconstruction without original source access; add [SS-ARCH-002](docs/GENERAL_RECONSTRUCTION_ARCHITECTURE.md), target-class matrix, agent/runtime design and acceptance gates. Current v0.2.0 remains a bounded release; no new reconstruction functionality or provider activation.
- Align README, contributor/security guidance, technical docs, package metadata, website and workspace copy with measured capabilities. Clarify optional SQLite persistence and local vault protection. Historical release scores unchanged.

## [0.1.0] - 2026-11-29

The first generic HTTP release: Second Source reconstructs supported authorized
local HTTP API patterns and emits runnable projects, extending beyond pinned
research targets. This is not universal API coverage.

### Added

- **Generic reconstructor** (`src/second_source/generic/`): discovers routes
  from the target's `/openapi.json`, groups them into CRUD collections and
  standalone routes, runs a deterministic probe-wave experiment set
  (duplicates, uniqueness attribution, trimming, defaults, bounds,
  update/delete semantics, …), and compiles a **NON_AI** behavioral spec
  where every rule cites its probe evidence and everything unproven is
  recorded under `unknowns`. OpenAPI declarations are treated as hypotheses;
  observed behavior wins on conflict.
- **Held-out differential verification**: fresh held-out scenarios (never
  shown to inference or any model) run against the live reference and the
  candidate interpreter. Success bodies must match exactly after volatile
  normalization (ids, UUIDs, timestamps); error bodies must match on status
  plus structural signature. Reports include score, verdict
  (`match_on_measured_cases` / `partial_match` / `cannot_verify`), per-step
  details, full mismatch records, spec SHA-256, and request counts.
- **Runnable project emitter**: exports a standalone FastAPI project
  (`app.py`, `spec.json`, `conformance_cases.json`, `test_conformance.py`,
  `requirements.txt`, `REPORT.md`, `README.md`). The emitted `app.py`
  embeds the exact candidate-interpreter source the verifier measured, so
  the shipped app cannot drift from the measured behavior.
- **CLI** (`second-source`): `demo`, `investigate`, `list`, `show`,
  `export`, `providers`, `serve` (loopback engine HTTP API for the web
  workspace), and `mcp`.
- **Bundled demo** (`second-source demo`): reconstructs a Notes API
  end-to-end with no key and no external service. Its hidden quirks —
  title trimming, case-insensitive unique titles (409), `priority` default
  3 in range 1..5, unknown-field rejection — are inferred from probes, and
  held-out verification fully matches in tests
  (`tests/test_generic_engine.py`).
- **Full MCP server (stdio, 12 tools)**: the 4 legacy evidence tools plus
  `list_targets`, `create_investigation`, `run_investigation`,
  `get_investigation`, `list_investigations`, `get_spec`,
  `compare_behavior`, and `export_project`, with a `reconstruct_an_api`
  prompt guiding the create → run → export agent flow. See
  `docs/MCP_INTEGRATION.md`.
- **BYOK model patch (optional, off by default)**: providers `muse`,
  `openai`, `anthropic`, `gemini`, and `ollama` via environment keys
  (`MODEL_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`).
  A model may propose allowlisted spec edits from public probe evidence
  only; a patch is kept solely on measured held-out improvement and
  recorded with before/after scores. The default engine needs no key.
- **Fail-closed scope guard for generic targets**: loopback-only by
  default; non-loopback requires explicit opt-in plus a recorded
  authorization statement; cloud metadata endpoints always refused;
  method/path allowlists and request budgets enforced before any request;
  auth referenced by env-var name only.
- Documentation: `docs/GENERIC_ENGINE.md` (engine design and limitations),
  rewritten `docs/MCP_INTEGRATION.md`, `CONTRIBUTING.md`, and this
  changelog. README rewritten around the 60-second quickstart while keeping
  the full evidence sections.

### Changed

- Scope framing updated from "not yet an arbitrary-link generator" to the
  shipped scope: **supported authorized local HTTP API patterns** (OpenAPI-discovered).
  Arbitrary-website cloning and full-equivalence claims remain explicitly
  out of scope.
- Package version bumped to 0.1.0 (`second_source.__version__`).

### Kept (legacy, unchanged provenance)

- Pinned preset results from the legacy local engine
  (`scripts/investigation_engine.py`): Vikunja 19/19, File Browser 7/7,
  Gitea 6/6 public, PocketBase 9/9 baseline. These remain measured results
  of that engine on those bounded scopes — not generic-engine scores.
- The 4 legacy MCP evidence tools and the historical Muse Spark 14/25
  report keep their original meaning; interactive probes never change the
  sealed score.

### Known limitations

- CRUD-shaped APIs work best; standalone routes are low-confidence replay
  from a single observation.
- Auth is a static header value from an env var only (no login/OAuth
  flows); no pagination inference yet; emitted projects are in-memory.
  See `docs/GENERIC_ENGINE.md` for the full list.

## [0.0.1] - 2026-11-05

Research preview.

### Added

- Evidence-first reconstruction foundations: scoped observations,
  evidence-linked hypotheses, a restricted declarative candidate spec, and
  independent withheld-suite evaluation on an owned synthetic ledger
  fixture.
- Pinned professional-target investigations via the legacy local engine
  (`scripts/investigation_engine.py`) with measured public conformance:
  Vikunja v2.4.0 19/19, File Browser 7/7, Gitea 6/6, PocketBase v0.28.4
  9/9 compiler baseline.
- Genuine Meta Muse Spark 1.3 experiments (historical ledger result 14/25,
  partial, with incomplete provider attestation) and an opt-in, gated
  public-repair stage.
- Hosted product website and workspace with a bounded authenticated NON_AI
  investigation path; local durable API → worker → evaluator workflow.
- Review-stage MCP evidence instrument (4 tools, one resource, one prompt)
  over local stdio.

[Unreleased]: https://github.com/Ankit6149/second-source/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Ankit6149/second-source/compare/v0.0.1...v0.1.0
[0.0.1]: https://github.com/Ankit6149/second-source/releases/tag/v0.0.1
