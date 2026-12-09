# Repository layout

The [general reconstruction architecture](GENERAL_RECONSTRUCTION_ARCHITECTURE.md) is the forward design; the paths below describe the existing implementation, not planned modules.

Where things live, what is canonical, and what is legacy research
material kept for evidence. New work goes in the canonical homes;
please do not add new top-level directories.

```text
second-source/
├── src/second_source/        # THE package (install from GitHub; see README)
│   ├── generic/              # v1 reconstructor: scope, plan, client,
│   │                         # infer, candidate, verify, emit, service,
│   │                         # http_api — start at generic/service.py
│   ├── cli.py                # `second-source` command (demo/investigate/
│   │                         # serve/mcp/list/show/export/providers)
│   ├── providers.py          # BYOK model layer (patch proposals, gated)
│   ├── demo_api.py           # bundled demo reference API
│   ├── mcp_server.py         # full-engine MCP (stdio) — 12 tools
│   ├── mcp_evidence.py       # legacy ledger evidence tools (kept)
│   ├── model_gateway.py      # G2/G3 science core: gateways, budgets
│   ├── scope_guard.py        # deterministic authorization enforcement
│   ├── backend/              # durable control plane (API, worker, store)
│   └── orchestration/        # gated orchestration experiments
├── product/                  # web workspace (Vite + TypeScript)
│   ├── src/                  # UI source (engine client in engine.ts)
│   ├── tests/ dom/ integration/ browser/   # layered frontend tests
│   └── dist/                 # build output (gitignored)
├── web/                      # public static site (landing, reports,
│                             # architecture) — `python web/build.py`
├── tests/                    # Python test suite (pytest, test_*.py)
├── docs/                     # PRD, engine guides, evidence dossiers
├── scripts/                  # research harnesses & the legacy preset
│                             # engine (investigation_engine.py serves
│                             # Vikunja/File Browser/Gitea/PocketBase)
├── fixtures/                 # owned reference fixtures for tests
├── supabase/                 # hosted control-plane schema/config
├── assets/                   # README/site artwork
├── demos/ demo/ landing/     # recorded demos & earlier site slices
├── browser-slice*/           # browser-reconstruction spikes (evidence)
├── certs/                    # public CA cert for hosted Postgres
└── .github/                  # CI (test.yml, frontend.yml), templates
```

## Canonical vs legacy

| Area | Status | Notes |
|---|---|---|
| `src/second_source/generic/` + `cli.py` + `mcp_server.py` | **Released HTTP adapter and CLI/MCP** | Supported local API patterns → independently measured runnable candidate |
| `src/second_source/` (G2/G3 modules, `backend/`) | Science core, maintained | Provenance, budgets, scope and verifier discipline the generic layer inherits |
| `scripts/investigation_engine.py` + target scripts | Legacy preset engine | Serves the four pinned, measured references; superseded for new targets by the generic engine |
| `product/` | Canonical workspace UI | Talks to `second-source serve` (generic) and the legacy engine for presets |
| `web/` | Canonical public site | Static; never executes investigations |
| `browser-slice/`, `browser-slice-v2/`, `demo/`, `landing/` | Research archive | Kept as evidence/history; not built or shipped |

## Rules that keep it tidy

- Runtime output never lands in the repo: investigations live in
  `~/.second-source/investigations/`, emitted projects wherever the
  user points `--out`. Both are gitignored when created in-tree.
- New engine behavior belongs behind `InvestigationService`
  (`generic/service.py`) so CLI, MCP and HTTP stay one implementation.
- A new target must not mean a new engine: presets are data/config on
  existing adapters, with their own measured evidence.
- Generated artifacts (`dist/`, `__pycache__`, egg-info) stay untracked.
