# Contributing to Second Source

Second Source aims to reconstruct authorized running software without its original source code and measure the match on independent tests. The released HTTP engine and historical CLI/browser experiments are bounded foundations, not the product's capability ceiling. Read the [general reconstruction architecture](docs/GENERAL_RECONSTRUCTION_ARCHITECTURE.md) before proposing a new adapter or runtime. Contributions are welcome — with one non-negotiable
theme: **every claim needs evidence**. If a behavior was not measured, the
code and docs must say so.

## Generalization and evidence

Contribute reusable capabilities, adapter contracts, and independent tests rather than fixture-specific logic. Each new target class needs an authorized reference, observable-behavior contract, supported environment, explicit exclusions, independent evaluator, negative controls and reproducible evidence. Reference source, implementation bundles, private credentials and withheld evaluator cases must never enter the builder context. A passing demo does not establish broad software support. New cloud resources or paid calls require separate owner approval.

## Development setup

Requirements: Python 3.11+, Node.js/npm (for the `product/` workspace UI),
Git.

```bash
git clone https://github.com/Ankit6149/second-source.git
cd second-source

python -m venv .venv

# macOS / Linux
source .venv/bin/activate

# Windows PowerShell (instead)
# .\.venv\Scripts\Activate.ps1

python -m pip install -e ".[dev,mcp]"
```

### Run the checks

```bash
# Python test suite (pytest is configured in pyproject.toml: pythonpath=src)
python -m pytest -q

# Focused areas while you work
python -m pytest tests/test_generic_engine.py -q     # generic engine + demo + MCP handshake
python -m pytest tests/test_mcp_evidence.py -q       # legacy evidence tools

# Product workspace (Vite/TypeScript) — only if you touched product/
cd product
npm install
npm test        # unit tests (node --test over tests/*.test.ts)
npm run build   # tsc --noEmit && vite build
```

### Try the engine end-to-end (no key needed)

```bash
second-source demo                                              # bundled Notes API
second-source investigate http://127.0.0.1:8000 --out ./reconstructed
second-source providers                                         # BYOK readiness (optional)
```

The default workflow is NON_AI and needs **no** model key. If you test the
optional BYOK model patch, set the key for your provider in the environment
only (`MODEL_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`,
`GEMINI_API_KEY`; `ollama` needs none). Never commit a key, paste one into
an issue, or print one in logs or test output.

Where things live:

| Area | Path |
|:--|:--|
| Generic reconstructor | `src/second_source/generic/` (`scope.py`, `plan.py`, `infer.py`, `verify.py`, `service.py`, `emit.py`, `http_api.py`) |
| CLI / providers / demo | `src/second_source/cli.py`, `providers.py`, `demo_api.py` |
| MCP server | `src/second_source/mcp_server.py` (+ `mcp_evidence.py` for legacy tools) |
| Legacy preset engine | `scripts/investigation_engine.py` |
| Product UI | `product/` |
| Docs | `docs/` — start with `docs/GENERIC_ENGINE.md` and `docs/MCP_INTEGRATION.md` |

## Ground rules

1. **Evidence discipline.** Spec rules are set only from observed probe
   evidence; anything unproven goes in `unknowns`, never guessed silently.
   Keep origin labels honest (`NON_AI` vs `MODEL_PATCHED` vs recorded
   historical results) and keep public probes, ad-hoc comparisons, held-out
   verification, and sealed scores as distinct concepts in code, tests, and
   docs.
2. **No fake scores.** Never hard-code, round up, or "representative-example"
   a score. A reported number must name its reference, candidate/spec
   digest, test suite, and run. If a run failed or a case was indeterminate,
   say so — `cannot_verify` and visible unknowns are correct outputs, not
   embarrassments to hide. Never present a partial match or a public probe
   as full equivalence, and never carry the legacy measured presets
   (Vikunja 19/19, File Browser 7/7, Gitea 6/6 public, PocketBase 9/9
   baseline) over to new code paths as if the new code had earned them.
3. **Scope guard is non-negotiable.** Loopback-only by default; remote
   targets require explicit opt-in **plus** a recorded authorization
   statement; cloud metadata endpoints are always refused; method/path
   allowlists and request budgets are enforced before any request is sent.
   Do not weaken, bypass, or "temporarily" disable `GenericScope` checks for
   convenience, tests, or demos — extend the scope model openly instead and
   add refusal tests. Only target software you own or are explicitly
   authorized to investigate.
4. **Held-out separation.** Held-out steps, values, and bodies must never
   reach inference or a model prompt. Model patches see public probe
   evidence and aggregate mismatch categories only, must pass the op
   allowlist in `providers.py`, and are kept solely on measured held-out
   improvement. Auth secrets and provider keys are referenced by env-var
   name and never enter artifacts.
5. **Tests required.** Every behavior change lands with tests. New probe
   intents need a demo/fixture case proving the inferred rule; new scope
   rules need a refusal test; emitter changes must keep the emitted
   project's own conformance test passing. Run the full suite (and
   `npm test` / `npm run build` for `product/` changes) before opening a PR.
   A change that makes an existing test fail is a contract to satisfy, not
   a test to delete or skip.
6. **Small, honest PRs.** Keep diffs scoped; update docs in the same PR when
   behavior changes (README, `docs/GENERIC_ENGINE.md`,
   `docs/MCP_INTEGRATION.md`, `CHANGELOG.md`). Describe what you measured,
   list the commands you ran, and call out anything you deliberately left
   unverified.

## Good first issues (areas, not promises)

These are bounded, truth-in-advertising-friendly places to start. Open an
issue describing your approach before large work.

- **New probe intents** for the generic engine — e.g. pagination parameters,
  filtering/sorting, `PATCH` partial-update semantics — each with a fixture
  API case and an inference rule wired to evidence (anything unsettled must
  land in `unknowns`).
- **Sample-value generation**: more JSON-schema shapes (nested objects,
  arrays, formats like email/date) in `generic/plan.py`, with deterministic
  seeded tests.
- **Emit targets**: a second emitter flavor (e.g. persisted storage instead
  of in-memory) that reuses the verified interpreter semantics and keeps the
  conformance replay green.
- **Error-signature refinement** in `generic/verify.py` with regression
  cases from real framework error bodies (FastAPI/DRF/Express shapes) — must
  not weaken success-body exact matching.
- **Docs and examples**: a walkthrough reconstructing a small open-source
  local API you run yourself, with the real report (including any
  mismatches) pasted verbatim.
- **Product UI**: wiring more of the generic-engine HTTP API
  (`generic/http_api.py`) into `product/` views, with `npm test` + build
  coverage.

## Reporting issues

Include: the exact command or MCP tool call, the investigation `report.md`
(or `report.json` with secrets redacted — there should be none, but check),
the target kind (loopback/remote-authorized, with/without OpenAPI), and
whether the demo (`second-source demo`) reproduces the problem. For
conformance mismatches, attach the mismatch records from
`verification.json`; they already contain both normalized bodies.

## License

By contributing you agree your work is released under the MIT License (see
`LICENSE`).

**Build from evidence. Measure the difference. Preserve the uncertainty.**
