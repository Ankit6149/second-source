<div align="center">

![Second Source — Rebuild the behavior. Prove the match.](assets/readme-hero.svg)

**Rebuild the behavior of software you own. Prove the match on held-out cases.**

**Vision:** give Second Source authorized running software, without access to its original source code. It should autonomously learn observable behavior, independently build a replacement, run it, and verify it.

**Current release (v0.2.0):** bounded HTTP API reconstruction, local CLI/MCP tooling and research benchmarks. General autonomous application reconstruction is not yet implemented. The demo is evidence of a narrow capability, not the finished product.

[Next-generation architecture and target coverage](docs/GENERAL_RECONSTRUCTION_ARCHITECTURE.md)

[Quickstart](#quickstart) · [How it works](#how-second-source-works) · [What works today](#what-works-today) · [MCP for coding agents](#mcp-for-coding-agents) · [Try it locally](#try-it-locally) · [Architecture](#system-architecture)

[![Tests](https://github.com/Ankit6149/second-source/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/Ankit6149/second-source/actions/workflows/test.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-264c3a)
![License](https://img.shields.io/badge/license-MIT-264c3a)
![MCP](https://img.shields.io/badge/MCP-stdio-264c3a)
![Scope](https://img.shields.io/badge/targets-authorized%20only-264c3a)

</div>

## Product direction and current maturity

Second Source is a research-stage general software reconstruction system. Web, authenticated apps, native desktop/mobile, CLI/TUI, APIs, libraries, services, games, offline and hardware-connected systems are target classes to evaluate through independent adapters, **not a list of supported features**. We do not read original source, decompile binaries, copy protected assets or bypass authentication. Rights to investigate and independently reimplement are required.

| Surface | Today | Direction |
|---|---|---|
| HTTP API | Bounded supported local patterns, OpenAPI/custom probes | Adaptive experiments and broader protocol adapters |
| CLI | Owned ledger research fixture; no generic CLI reconstruction | Shell/PTY adapter, file and exit-code verification |
| Web | Browser capture and bounded motion research; no general full-app loop | Authenticated browser exploration and independent full-stack build |
| Desktop/mobile/other software | Not supported for general reconstruction | Native adapters and appropriate execution hosts, gated by evidence |
| Cloud computer + autonomous agent harness | Proposed, not activated or validated | Provider-neutral isolated reference, build, evaluation and preview environments |

[Read the detailed architecture, security boundaries, coverage matrix and acceptance gates](docs/GENERAL_RECONSTRUCTION_ARCHITECTURE.md). No claim of arbitrary software equivalence. No paid cloud jobs have been activated by this documentation update.

## Quickstart

~~~bash
pip install git+https://github.com/Ankit6149/second-source@v0.2.0

# 60-second demo: reconstructs the bundled Notes API end-to-end, no key, no external service
second-source demo

# Reconstruct your own authorized local API (must expose /openapi.json)
second-source investigate http://127.0.0.1:8000 --out ./reconstructed

# Run the emitted reconstruction
cd ./reconstructed
pip install -r requirements.txt
uvicorn app:app --port 8001
~~~

The `demo` command starts a small Notes API locally, probes it, infers its rules, verifies the candidate on held-out cases, and writes a runnable project. Its quirks — title trimming, case-insensitive unique titles (409), `priority` default 3 in range 1..5, unknown-field rejection. Schema-declared values (the default, the bounds) are treated as hypotheses and kept only after probes observe enforcement; trimming, case-insensitive uniqueness, and empty-string rejection are not in the schema at all — probes discover them. In tests the demo reconstruction matches on all held-out cases (see [measured results](#what-works-today)).

### What you get

| Artifact | What it is |
|:--|:--|
| **Runnable project** | A standalone FastAPI project (`app.py` + `requirements.txt`) whose embedded interpreter is the same code the verifier measured — the emitted interpreter shares the measured implementation; deployment behavior still requires verification. State is in-memory by default; set `SECOND_SOURCE_STATE_FILE=state.db` for optional SQLite persistence. `POST /__reset__` clears test state. See the generic engine guide. |
| **`spec.json`** | The inferred behavioral specification: per-collection field rules, status codes, and error templates, plus `hypotheses` (each citing its probe evidence) and `unknowns` (what probes could not settle). |
| **Evidence report** | `report.md` / `report.json` with the held-out verification score, origin label (`NON_AI` or `MODEL_PATCHED`), spec SHA-256, mismatches, and request count. Full probe and verification dumps (`observations.json`, `verification.json`) are kept per investigation under `~/.second-source/investigations/<id>/`. |

A score covers only the measured cases, this reference, and this spec digest. It is **not** a claim of full equivalence. See [Generic engine: how it works](docs/GENERIC_ENGINE.md) for scope rules, probe experiments, inference rules, and limitations.

Other commands: `second-source list`, `show <id>`, `export <id> --out <dir>`, `providers`, `serve` (loopback engine API for the web workspace), and `mcp` (stdio MCP server, below). Run `second-source --help` for options.

## MCP for coding agents

Second Source ships a local **stdio MCP server** with **14 tools**: 4 legacy evidence tools plus the full generic engine (`second_source_list_targets`, `second_source_create_investigation`, `second_source_run_investigation`, `second_source_get_investigation`, `second_source_list_investigations`, `second_source_get_spec`, `second_source_compare_behavior`, `second_source_export_project`). An agent can create an investigation, run it, read the score and spec, and export the runnable project without leaving the coding session. Details, tool table, and safety boundaries: [MCP integration guide](docs/MCP_INTEGRATION.md).

Install once (the MCP SDK is an optional dependency):

~~~bash
pip install "second-source[mcp] @ git+https://github.com/Ankit6149/second-source@v0.2.0"
second-source mcp   # speaks MCP over stdin/stdout; your agent host launches this
~~~

**Muse Code** — merge this entry into `~/.config/muse/settings.json` (keep your existing settings; adjust the path to the Python that has the package installed):

~~~json
{
  "mcp_servers": {
    "second-source": {
      "transport": "stdio",
      "command": "C:\\path\\to\\.venv\\Scripts\\python.exe",
      "args": ["-m", "second_source.mcp_server"],
      "enabled": true,
      "mode": "optional"
    }
  }
}
~~~

**Generic stdio host** (any client that launches a server process by command):

~~~json
{
  "mcpServers": {
    "second-source": {
      "command": "second-source",
      "args": ["mcp"]
    }
  }
}
~~~

## BYOK: works with no key

The default engine is a deterministic **NON_AI** compiler — **no model key is needed** for `demo`, `investigate`, or the MCP tools. Optionally, with `--model-patch` (or the MCP `model_patch` option) your own key lets a model *propose* allowlisted spec edits from public probe evidence only; an edit is kept only if held-out verification measurably improves. Providers (defaults, overridable via `SECOND_SOURCE_MODEL`): `muse` / muse-spark-1.3 (`MODEL_API_KEY`), `openai` / gpt-4o-mini (`OPENAI_API_KEY`), `anthropic` / claude-sonnet-4-5 (`ANTHROPIC_API_KEY`), `gemini` / gemini-2.0-flash (`GEMINI_API_KEY`), and local `ollama` / llama3.1 (no key). Check readiness with `second-source providers`. Keys are read from the environment, sent only to the chosen provider endpoint, and never logged or stored.

**Scope:** loopback targets only by default. A non-loopback target is refused unless you explicitly pass `--allow-remote` with an authorization statement that you own or are authorized to test it (recorded in every report). Cloud metadata endpoints are always refused. Redirects are never followed (a 3xx is recorded, not chased), encoded path tricks fail closed, exports refuse to overwrite existing files unless forced, and the local engine API validates the loopback Host and honors an optional `SECOND_SOURCE_ENGINE_TOKEN` bearer token. Remote probing via HTTP/MCP additionally requires the operator to set `SECOND_SOURCE_ALLOW_REMOTE=1` — callers cannot self-authorize it. See [SECURITY.md](SECURITY.md).

> [!IMPORTANT]
> **What this project is — and is not.** Second Source is a behavioral software reconstructor: it studies how authorized software behaves and builds an independent, verifiable replacement. This release investigates software through **a local HTTP API with an OpenAPI document** (CRUD-shaped services work best): probe wave → inferred spec → held-out differential verification → emitted runnable FastAPI project. It does **not** clone arbitrary websites, extract source code, or guarantee full behavior equivalence. Standalone routes are low-confidence replay (see [limitations](docs/GENERIC_ENGINE.md#limitations)). The earlier pinned presets (Vikunja, File Browser, Gitea, PocketBase) remain available through the legacy local engine `scripts/investigation_engine.py` with their measured results below. Do not treat hosted execution, local candidate conformance, or historic model-only scores as interchangeable.

## The idea

Most AI coding workflows begin with a description of what to build. **Second Source starts with an existing, authorized system whose behavior is not fully described.**

Instead of treating a screenshot or prompt as the specification, it asks: *What does this software actually do?* It observes permitted inputs and outputs, forms hypotheses about rules and state transitions, designs experiments to distinguish those hypotheses, proposes an independent implementation, and checks that candidate against a separate evaluator.

**The intended deliverable is not merely code.** It is a scoped implementation **plus the evidence, test results, limitations, and provenance needed to judge how closely it matches the reference**.

## Why not just ask AI to copy a website?

Imagine you own an older web application and prompt a coding assistant:

> “Build me a website that looks and works exactly like this one.”

The assistant may reproduce the layout, colors, pages, and obvious interactions. That can be the right solution for a visual prototype. But what should happen with unusual inputs, repeated actions, failed network requests, stored state, permissions, or an action taken in a different order? **The reference's screenshot does not answer those questions.** A capable coding agent can investigate and test those behaviors too—but it must be given that job, access, boundaries, and a way to verify its conclusions.

Second Source is an attempt to make **behavioral discovery and independent measurement** the core workflow, rather than optional follow-up prompting.

| Question | Typical “make me a site like this” workflow | Second Source's research workflow |
|:--|:--|:--|
| **What is the starting point?** | Screenshot, URL, and human instructions | Explicitly authorized, observable reference + declared scope |
| **Where do the requirements come from?** | Mostly the prompt, visible UI, and assumptions | Evidence-linked hypotheses and controlled reference experiments |
| **What about hidden state and edge cases?** | May be inferred, manually specified, or missed | Actively probed within allowed operations and budgets |
| **What gets generated?** | A plausible implementation of the requested experience | A scoped **independent** candidate tied to an inferred behavioral specification |
| **How is correctness assessed?** | Visual review and whatever tests are written | Reference-versus-candidate tests under a separate, withheld evaluation boundary |
| **What happens when it differs?** | More prompting and manual debugging | Recorded mismatches; at most one optional BYOK model patch, kept only on measured held-out improvement; fuller feedback-conditioned repair remains future work |
| **What does the result prove?** | That the output looks or behaves convincing in inspected examples | Only the explicitly measured match on the tested cases, with unknowns left visible |

**The difference is not “AI builder versus better AI builder.” It is generation from an assumed specification versus reconstruction from experimentally observed behavior.** It does not guarantee perfect equivalence, and a standard AI coding agent with rigorous testing can achieve similar results on a well-specified task.

### A concrete example: two identical-looking applications

Suppose two implementations display the same ledger UI: **Add**, **Remove**, **List**, and **Total**.

They may be visually indistinguishable, yet differ when you:

- add an entry twice, then list entries;
- remove an entry that was never added;
- perform the same actions in a different order;
- enter a boundary value or malformed input;
- inspect whether totals and errors remain consistent after state changes.

These are **example questions, not claims about what a particular reference returns**. A screenshot cannot settle them. An authorized experiment can. The current repository's owned-ledger fixture provides a small, stateful CLI target for exercising this scientific method without touching somebody else's software.

~~~mermaid
flowchart LR
    subgraph PROMPT["Prompt-first reconstruction"]
      direction TB
      P["Screenshot / written prompt"] --> G["Generate UI and logic"]
      G --> V["Looks convincing?"]
    end
    subgraph SCIENCE["Evidence-first reconstruction"]
      direction TB
      R["Authorized reference"] --> O["Observe and question"]
      O --> H["Test hypotheses"]
      H --> C["Build independent candidate"]
      C --> E["Compare against withheld tests"]
      E --> A["Report matches, failures, unknowns"]
    end
    classDef input fill:#e6f1e7,stroke:#4a7a5a,color:#173324;
    classDef output fill:#d4edda,stroke:#34734d,color:#173324;
    classDef neutral fill:#eef1ef,stroke:#738f7d,color:#233b2c;
    class P,R input;
    class V,A output;
    class G,O,H,C,E neutral;
~~~

## How Second Source works

The central design is **CODE — Capture, Organize, Distill, Execute**. These are the product's durable lifecycle stages; within them, observation, hypothesis-driven experiments, candidate generation, and independent evaluation form the scientific loop.

| Stage | What the system does | What the user should be able to inspect |
|:--|:--|:--|
| **01 / Capture** | Define an authorized reference, allowed actions, exclusions, and a finite experiment budget. Record permitted observations. | Scope and evidence IDs |
| **02 / Organize** | Assemble observations, state transitions, provenance, and competing explanations. | Evidence-linked hypotheses and uncertainties |
| **03 / Distill** | Select informative experiments; freeze the approved context for generation. | Why a probe was chosen; approved request and digests |
| **04 / Execute** | Propose a candidate, admit its bounded specification, run it separately, and compare behavior. | Candidate identity, independent score, failures, and report |

~~~mermaid
flowchart TD
    S["Owner grants a narrow scope"] --> G{"Allowed operation?"}
    G -->|No| X["Reject and record boundary"]
    G -->|Yes| O["Reference observations"]
    O --> H["Evidence-linked hypotheses"]
    H --> Q["Model proposes distinguishing experiments"]
    Q --> V["Scope guard validates probes"]
    V --> O
    H --> F["Freeze approved generation context"]
    F --> M["Model-generated candidate specification"]
    M --> A{"Strict candidate admission"}
    A -->|Rejected| U["Record rejection; no score claimed"]
    A -->|Accepted| C["Bounded candidate execution"]
    C --> E["Independent withheld-suite evaluation"]
    E --> R["Evidence report: passed / failed / indeterminate"]
    R -. "Optional BYOK patch (kept only on measured gain)" .-> F
    classDef gate fill:#fff0da,stroke:#ad7a31,color:#51370d;
    classDef evidence fill:#e0f0e3,stroke:#4c825d,color:#193a26;
    classDef muted fill:#eef1ef,stroke:#819186,color:#26362b;
    class G,A,V gate;
    class O,H,E,R evidence;
    class S,X,Q,F,M,U,C muted;
~~~

### The trust boundary matters

**Second Source does not inspect or recover private reference source code.** An approved adapter exposes only permitted observable behavior. Model-facing inputs are redacted and scope-bound; the evaluator's sealed cases, reference internals, and gold answers are not sent to the candidate generator. Candidate execution is bounded, and results must retain **origin labels**: genuine model output, mock control, or trusted hand-authored control.

Its first candidate format is a **restricted, declarative specification**, not an unrestricted claim that it can clone arbitrary applications or safely execute arbitrary model-written programs. Pluggable adapters and isolated execution are part of the longer-term design.

## What works today

Second Source is building toward **authorized reference in → independently reconstructed software out, with evidence for every claim**. The current release performs that full loop for **supported authorized local HTTP APIs** discovered via `/openapi.json` (probe wave → inferred spec → held-out verification → emitted runnable project). It does not clone arbitrary websites or guarantee full equivalence; every score below names its measured scope.

| Capability | Current status | How to use or verify it |
|:--|:--|:--|
| Generic reconstruction (supported authorized local HTTP API) | **Shipped** | `second-source investigate http://127.0.0.1:8000 --out ./reconstructed`. Discovers routes via `/openapi.json`, runs a probe-wave experiment set, compiles a NON_AI spec, verifies on held-out cases, and emits a runnable FastAPI project. See [Generic engine](docs/GENERIC_ENGINE.md). |
| Bundled demo (Notes API) | **Measured in tests** | `second-source demo`. The hidden quirks (trim, case-insensitive unique titles → 409, `priority` default 3 range 1..5, unknown-field rejection) are inferred and held-out verification fully matches in tests (`tests/test_generic_engine.py`). |
| Public product website + hosted workspace | **Deployed** | [Open the website](https://second-source-alpha.vercel.app/) or [workspace](https://second-source-alpha.vercel.app/app/). Sign-in, supported scope, investigation/job tracking and a bounded hosted **NON_AI** execution path exist. |
| Professional-target reconstruction (legacy presets) | **Local legacy engine; bounded** | Run `scripts/investigation_engine.py` alongside the local app. The generic evidence compiler and interpreter were tested on pinned software references. |
| Vikunja v2.4.0 | **19/19 public conformance** | Reference probes, evidence-compiled independent candidate, fresh-reference public replay; separate frozen and extended suites previously recorded 6/6 and 6/6. The 19/19 is **not** a model-generated-source-code score. |
| File Browser / Gitea | **7/7 and 6/6 public cases** | Supported bounded API actions in local measurements. Not whole-application cloning or general web reconstruction. |
| PocketBase v0.28.4 | **9/9 compiler baseline** | An initial bounded target; separate Muse route-review proposals were gated. Do not interpret the baseline as a successful AI-authored improvement. |
| Meta Muse Spark 1.3 | **Real API experiments + opt-in local repair stage** | Muse identified a default-project rule for Vikunja, later derived generically from public evidence by the compiler. The server-side model gateway can propose a bounded edit; a fresh independent public gate admits only measured improvements. Provider responses can fail or be rejected. |
| Independent reports and exports | **Implemented for supported paths** | Download the chosen local candidate specification and measured report, or use the hosted bounded job's separate export workflow. Keep model and NON_AI provenance separate. The generic engine also emits a runnable FastAPI project with a conformance test. |
| Interactive Reconstruction Lab | **Shipped (local)** | `second-source serve` + the product UI. Watch probes live, pause/resume/cancel a run, approve (or approve all) mutations one by one, inspect the events timeline, and take over when a sign-in token expires mid-run (`waiting_for_human_auth`). Same engine as CLI/MCP. |
| Sign-in coverage | **Shipped in tiers** | Static header (`--auth-env`), scripted JSON login and OAuth `client_credentials` / `refresh_token` / device flow, named personas for measured per-user isolation, and `second-source capture-session` for a real browser sign-in you perform yourself (session stored locally using Windows DPAPI where available; elsewhere owner-only file permissions, not encryption; MFA/CAPTCHA/passkeys are never bypassed). |
| Sandboxed targets | **Two tiers** | Stage 1: `--sandbox-command` starts/stops your local target process with a canary-proven reset. Stage 2: `--container-image IMAGE@sha256:...` runs the target in a hardened container (digest-pinned, internal network, read-only, cap-dropped) and **fails closed** when no Docker/Podman is present. |
| Persistent reconstructions + regression check | **Shipped** | Emitted projects persist to SQLite and survive restarts. `second-source check <investigation-id>` replays held-out cases against your evolving original and reports drift. |
| Public benchmark corpus | **Live scoreboard** | `python -m benchmarks.run_benchmarks` runs full investigations against unpublished-behavior targets (validation quirks, pagination, auth isolation) and publishes every result in [the scoreboard](benchmarks/SCOREBOARD.md). Gates: zero held-out failures, determinate rate ≥ 0.98. |
| MCP server (14 tools) | **Shipped (stdio, local)** | `second-source mcp`. Four legacy evidence tools plus ten generic-engine tools (`list_targets`, create/run/get/list investigations, `get_spec`, `compare_behavior`, `export_project`, `control_investigation`, `list_events`). See [MCP guide](docs/MCP_INTEGRATION.md). |
| BYOK model patch (optional) | **Implemented; off by default** | `--model-patch` with your own key (`muse` / `openai` / `anthropic` / `gemini` / `ollama`). The model proposes allowlisted spec edits from public evidence only; an edit is kept only on measured held-out improvement. No key is needed for the default NON_AI compiler. |
| General authorized web app → independent implementation | **Research direction; not implemented** | The released engine covers bounded local HTTP patterns; general authorized web reconstruction is not implemented. [Interactive full architecture](https://second-source-alpha.vercel.app/architecture/). General connectors, isolated build/repair, and visual reconstruction remain future engineering work. |

**Demonstration guidance:** For a judge or evaluator, use localhost for the most complete supported-target engine. Use the public site to understand the product, explore architecture and review reports. Do not describe the hosted NON_AI worker as the full local Muse-powered professional-target reconstruction engine. The end goal is ambitious; the scores above refer only to explicitly named, measured scopes.

## Benchmarks

Don't take our word for any score — run the public corpus yourself:

```bash
python -m benchmarks.run_benchmarks
```

Each case boots a target whose behavior the engine has to discover (validation quirks with per-class error bodies, `limit`/`offset` pagination, login + per-user isolation), runs a full investigation, and publishes the held-out result. The current scoreboard is committed at [benchmarks/SCOREBOARD.md](benchmarks/SCOREBOARD.md) with machine-readable results in `benchmarks/results/latest.json`. Releases are cut only when every corpus gate passes — see [release gates](docs/RELEASE_GATES.md). New corpus targets are welcome; [benchmarks/README.md](benchmarks/README.md) explains how to add one (and why a failing case is a finding, not something to edit away).

## Try it locally

**Fastest path (generic engine):** use the [Quickstart](#quickstart) above — `second-source demo` for the bundled Notes API, or `second-source investigate http://127.0.0.1:8000 --out ./reconstructed` for a supported authorized local API with `/openapi.json`. Add `--paths "/notes/**"` to narrow scope (repeatable; default `/**`), `--reset-path` if the target exposes a state-reset hook, and `--auth-env VAR` to send the `Authorization` header value held in that environment variable (the value itself never enters specs or reports). For sign-in-protected APIs, add `--login-path /login --login-username-env VAR --login-password-env VAR` to run a scripted JSON login for a disposable test account (token/cookies stay in memory only; anonymous boundary probes then prove which routes reject signed-out access), `--persona-login bob:USER_ENV:PASS_ENV` to measure per-user isolation as a second test user, or capture a real browser sign-in once with `second-source capture-session <url> --ref myapp` and reuse it via `--session-ref myapp`. Add `--sandbox-command '<JSON argv>'` to have Second Source start/stop your local target itself, and use the workspace's interactive mode to pause, approve mutations, or cancel a live run. Non-loopback targets additionally require `--allow-remote` and `--authorization "<statement>"`. To drive the same engine from the web workspace UI, run `second-source serve` (loopback engine API, default port 8765).

**Full checkout (legacy presets + product UI) requirements:** Python 3.11+, Node.js/npm, Git, the appropriate supported local reference service and a reviewed checkout. The default NON_AI workflow needs **no** model key. The optional BYOK model-patch mode (below) is separate and off by default. Provider keys (`MODEL_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`) must never be committed, logged publicly or sent to a browser.

~~~bash
git clone https://github.com/Ankit6149/second-source.git
cd second-source

python -m venv .venv

# macOS / Linux
source .venv/bin/activate

# Windows PowerShell (instead)
# .\.venv\Scripts\Activate.ps1

python -m pip install -e ".[dev]"
python -m pytest -q

# Observe, generate and evaluate the owned fixture with a mock provider.
python -m second_source.reconstruct --mode mock

# --- The real product UI, locally (input -> working -> output) ---
# Terminal 1: the local investigation engine (real probes, compile, conformance)
python scripts/investigation_engine.py --port 8765
# Terminal 2: the app
cd product && npm install && npm run dev   # open the printed local URL
# In the app: New investigation -> pick Vikunja / File Browser / Gitea ->
# describe what to investigate -> watch real observations, the compiled
# candidate, public-conformance score, and download the report/evidence ZIP.
# References: Vikunja/File Browser are started by the engine/operator locally;
# Gitea must be running at 127.0.0.1:3000, File Browser at 127.0.0.1:3471.
# Optional genuine Meta Muse public-repair call (paid; disabled by default):
# On the *local engine process only*, set MODEL_API_KEY securely and
# SECOND_SOURCE_ALLOW_MUSE_REPAIR=true, then explicitly authorize Muse in
# the app. The stage allows one model call with a $0.50 estimated cap.
# For Windows, scripts/start-local-muse.ps1 -Muse performs checks and starts
# the local engine/app, but requires an already-set MODEL_API_KEY.
# No hidden evaluation data is sent to the model and no improvement is
# claimed unless an independent public replay measures it.

# Or exercise the local durable API → worker → evaluator workflow.
python -m second_source.backend --data-dir ../second-source-operator-data mock
~~~

The reconstruct command writes create-once run artifacts under `.runs/<run-id>/`, including a report and private candidate/broker evidence. The local backend command uses a data directory **outside the checkout** for its durable SQLite store. Keep that directory private and protected, as described in the [backend operations guide](docs/BACKEND_OPERATIONS.md). Results remain **NON_AI**.

**Windows bootstrap** (from a fresh checkout):

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/bootstrap-windows.ps1
.\.venv\Scripts\python.exe -m second_source.reconstruct --mode mock
~~~

For an offline-friendly public-site preview:

~~~bash
python web/preview.py
# Open http://127.0.0.1:8766/
# The product is at /app/; measured results live under Reports & exports.
~~~

This web preview **does not** authenticate users, launch model inference, or execute backend jobs. See [web/README.md](web/README.md) for the allowlisted Vercel build instructions.

### MCP server (optional, local)

The **stdio MCP server** exposes the full generic engine plus the historical evidence tools to agents such as Muse Code — **14 tools** in total (see the [Quickstart MCP section](#mcp-for-coding-agents) for install snippets). Model inference stays off unless a tool call explicitly requests a BYOK patch, and even then the model sees public probe evidence only, never held-out cases. The four legacy tools keep their original meaning: the historical Muse Spark 14/25 report and its candidate, plus bounded live comparisons against the owned ledger fixture (NON_AI replay of a previously recorded candidate, not a new model call or sealed score).

~~~bash
python -m pip install -e ".[dev,mcp]"
python -m pytest tests/test_mcp_evidence.py tests/test_generic_engine.py -q
python -m second_source.mcp_server   # or: second-source mcp
~~~

See [MCP setup, tool table, configuration, and boundaries](docs/MCP_INTEGRATION.md).

## System architecture

Second Source separates the **scientific engine**, **trusted control plane**, **model boundary**, and **independent verifier**. The modularity is intentional: learning a new target class should require a reviewed adapter and test contract, not a new hard-coded reconstruction engine.

~~~mermaid
flowchart TB
    U["Product UI / operator CLI"]
    API["Authenticated control plane<br/>scope, jobs, approvals, lifecycle"]
    DB[("Durable state<br/>SQLite local / PostgreSQL prepared")]
    W["Bounded worker / engine adapter"]
    REF["Authorized reference adapter"]
    G2["Observations + hypotheses"]
    META["Approved model gateway"]
    SPEC["Admitted CandidateSpec"]
    VER["Independent evaluator<br/>withheld tests"]
    ART["Private artifacts + sanitized report"]

    U --> API
    API --> DB
    API --> W
    W --> REF
    REF --> G2
    G2 --> META
    META --> SPEC
    SPEC --> VER
    REF --> VER
    VER --> ART
    ART --> API

    classDef trusted fill:#dfeee4,stroke:#4e805d,color:#183628;
    classDef boundary fill:#fff0da,stroke:#ab7835,color:#5a3c14;
    classDef neutral fill:#eef1ef,stroke:#819186,color:#26362b;
    class API,DB,W,ART trusted;
    class REF,META,VER boundary;
    class U,G2,SPEC neutral;
~~~

**Live vs local vs roadmap:** The hosted Vercel frontend, Render API and Supabase-backed account/investigation control plane are deployed. The hosted backend has a bounded **NON_AI** execution worker, independent of the local engines. Locally, the **generic engine** reconstructs supported authorized local HTTP API end-to-end (probe → spec → held-out verification → emitted runnable project), and the **legacy engine** (`scripts/investigation_engine.py`) serves the pinned presets with their measured conformance. An opt-in BYOK model patch (including the genuine Meta Muse Spark 1.3 route) may propose bounded spec edits; an edit is kept only when an independent held-out replay measures an improvement. An API call alone proves neither success nor final equivalence. Full hosted generic execution and visual-app reconstruction are still roadmap work. E2B/Daytona are possible future sandboxes, not active deployment fallbacks.

## Where this could go

The long-term objective is a **general black-box reconstruction platform** for software owners: CLI/TUI, APIs, web, native desktop and mobile, libraries, services, offline tools, games and hardware-connected systems, each subject to rights, environment, observability, and independent acceptance gates. The system must learn from the running reference without original source code. Cloudflare Computer is an execution-provider candidate, not a shipped dependency. [Full architecture and target matrix](docs/GENERAL_RECONSTRUCTION_ARCHITECTURE.md).

For a complex target, the intended approach is to discover observable subsystems, decompose behavior into independently testable contracts, map dependencies, reconstruct each component, and test integration boundaries. **This is a roadmap, not a claim that arbitrary websites, authenticated third-party systems, desktop applications, or production services are supported today.**

The research questions are measurable: does active experimentation reveal behavior missed by passive examples? Does bounded feedback improve withheld-test conformance? Can evidence explain failures without leaking the hidden evaluator? A convincing result requires real model-origin receipts and independent, reproducible scoring—not a polished screenshot.

## Repository guide

| Start here | What it contains |
|:--|:--|
| [Generic engine](docs/GENERIC_ENGINE.md) | Scope rules, probe experiments, inference rules, verification semantics, emitted project layout, limitations |
| [MCP integration](docs/MCP_INTEGRATION.md) | MCP tool catalog, agent flow, Muse Code and generic stdio configuration, safety boundaries |
| [Contributing](CONTRIBUTING.md) | Dev setup, evidence discipline, and change rules |
| [Changelog](CHANGELOG.md) | Release history (0.1.0 generic engine vs 0.0.1 research preview) |
| [General reconstruction architecture](docs/GENERAL_RECONSTRUCTION_ARCHITECTURE.md) | Current product direction, target coverage, agent/browser/compute boundaries and milestone gates |
| [Master PRD](docs/MASTER_PRD.md) | Product goals, scientific method, architecture, constraints, roadmap |
| [Delivery board](docs/G3_DELIVERY_BOARD.md) | Historical evidence checkpoints and release gates |
| [Reconstruction operator guide](docs/G3_RECONSTRUCT.md) | Mock, preflight and gated real-mode CLI contracts |
| [Backend operations](docs/BACKEND_OPERATIONS.md) | Local API, worker, SQLite durability, cancellation, export |
| [Cloud backend operations](docs/CLOUD_BACKEND_OPERATIONS.md) | Prepared Render/Supabase deployment and missing acceptance gates |
| [Frontend ↔ backend contract](docs/FRONTEND_BACKEND_CONTRACT.md) | Typed API workflow and supported/unavailable capabilities |
| [Independent evaluator acceptance](docs/G3_VERIFIER_ACCEPTANCE.md) | Controls, boundaries and sealed-suite test protocol |
| [Hackathon demo/runbook](docs/HACKATHON_SUBMISSION_RUNBOOK.md) | Reproducible demonstration and submission evidence |
| [Web preview](web/README.md) | Static site preview, assets and Vercel configuration |

## Responsible use and limitations

Second Source is designed **only for software you own or are explicitly authorized to investigate**. It is not a source-code extractor, access-control bypass, DRM circumvention tool, or guarantee of complete behavior equivalence. Every experiment must stay inside explicit permissions, scope, rate and spending budgets.

A reported score is meaningful **only for its identified reference, candidate, test suite, evaluator version, and run provenance**. Unexpected errors, unavailable operations, indeterminate results, and incomplete evidence must remain visible. The system should say *cannot verify* rather than imply a match it cannot support.

---

<div align="center">

**Build from evidence. Measure the difference. Preserve the uncertainty.**

<sub>Second Source · Meta Global AI Developer Hackathon · indie research project</sub>

</div>
