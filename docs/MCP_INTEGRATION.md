# Second Source MCP — bounded local HTTP reconstruction tools (v1)

MCP exposes the released HTTP engine and historical evidence tools, not an autonomous universal reconstructor. [General reconstruction architecture](GENERAL_RECONSTRUCTION_ARCHITECTURE.md) defines future adapter and agent capabilities; those are not enabled by this integration.

**Status:** local `stdio` only. The MCP server exposes the complete generic
reconstruction engine plus the historical evidence tools — **14 tools**, one
resource, and two prompts. It is an owner-local instrument, **not** hosted
multi-tenant MCP.

MCP lets an external agent such as Muse Code use Second Source through
protocol-defined tools. With v1 an agent can, end to end: check targets and
provider readiness, create a scoped investigation of an authorized local
HTTP API, run discovery → probes → spec inference → held-out verification,
read back the score/spec/unknowns, replay ad-hoc comparisons, and export the
verified reconstruction as a runnable FastAPI project on this machine.

The generic engine probes only loopback targets unless the operator
explicitly authorizes a remote one, inside declared path/method scope and
request budgets. Model inference is off unless a tool call requests a BYOK
patch, and even then the model sees public probe evidence only — never
held-out cases. See [Generic engine: how it works](GENERIC_ENGINE.md) for
scope rules, probe experiments, and verification semantics.

## Tools (12)

### Generic engine (8)

| MCP name | Operation | Evidence class |
|---|---|---|
| `second_source_list_targets` | List targets: the generic HTTP engine (supported authorized local API patterns with OpenAPI), the bundled demo, pinned legacy presets served by `scripts/investigation_engine.py` (Vikunja 19/19, File Browser 7/7, Gitea 6/6 public, PocketBase 9/9 baseline), and BYOK provider readiness (key presence only, never values) | Static trusted metadata |
| `second_source_create_investigation` | Create a scoped investigation. Parameters: `base_url` (required), `allowed_paths` (default `["/**"]` — prefer tighter, e.g. `["/notes/**"]`; `GET /openapi.json` discovery is always allowed), `reset_path`, `name`, `allow_remote`, `authorization`. Remote targets additionally require the **operator** to set `SECOND_SOURCE_ALLOW_REMOTE=1` in the server environment — an agent cannot self-authorize them. There is deliberately no auth-header parameter over MCP; authenticated targets are CLI-only (`--auth-env`, or the scripted `--login-path` recipe). Validation and scope refusals are returned as structured errors, not raised | New investigation record (state `created`, origin `NON_AI`) |
| `second_source_run_investigation` | Run discovery (`/openapi.json`), the probe wave, spec inference, and held-out verification. With `model_patch: true` (+ optional `provider`), one BYOK model call may propose allowlisted spec edits from public evidence; kept only on measured held-out improvement, recorded with `score_before`/`score_after` | New measured result; score covers the held-out cases only |
| `second_source_get_investigation` | Read one investigation's state, verification score/verdict, origin label, hypotheses, unknowns, and `requests_made` | Stored report data |
| `second_source_list_investigations` | List stored investigations with state and held-out score | Stored report data |
| `second_source_get_spec` | Read the inferred behavioral specification (per-collection rules + `hypotheses` citing evidence + `unknowns`) | Inferred spec (`spec.json`) |
| `second_source_compare_behavior` | Replay up to 40 ad-hoc steps against the live reference and the stored candidate; compare step by step. Steps look like `{"name":"a","method":"POST","path":"/notes","json":{...}}` and may reference earlier responses with `$step.$id` or `$step.field`. Out-of-scope steps are skipped and listed | **NEW NON_AI public comparison**; it never changes any stored score |
| `second_source_export_project` | Write the verified reconstruction as a runnable standalone FastAPI project (`app.py`, `spec.json`, `REPORT.md`, conformance test) into `out_dir` on this machine. Always refuses to overwrite existing files (overwriting is a human CLI decision: `second-source export --force`) | File write to the operator-named directory |
| `second_source_control_investigation` | Interactively control a running investigation: `command` is `pause` / `resume` / `cancel` / `approve` (one pending mutating step, by `step` name) / `approve_all`. Approval matters only for investigations created with approval required; resume also releases a `waiting_for_human_auth` expiry pause | Control file write only; the run thread reacts at the next step gate |
| `second_source_list_events` | Read the investigation timeline (state transitions, control commands, per-step observations with method/path/status/actor — never bodies or secrets) | Read-only |

### Legacy evidence (4, unchanged in meaning)

| MCP name | Operation | Evidence class |
|---|---|---|
| `second_source_capabilities` | Server capabilities: the legacy owned-fixture registry/limitations **plus** a `generic_engine` section (tool list, remote/model-call posture). The top-level legacy fields describe only the four ledger tools | Static trusted metadata |
| `second_source_reconstruction_report` | Read digest-checked 14/25 historical Meta G3 report | Recorded REAL_MODEL, partial |
| `second_source_candidate_rules` | Inspect the existing public candidate DSL | Recorded REAL_MODEL output |
| `second_source_compare_ledger` | Execute 1–6 approved synthetic actions against both independent isolated local workers; compare outputs stepwise | NEW NON_AI public probe of historical model candidate |

### Resource and prompts

| MCP name | Kind | Purpose |
|---|---|---|
| `secondsource://evidence/g3-summary` | Resource | Read-only curated G3 summary (recorded REAL_MODEL, partial) |
| `investigate_second_source` | Prompt | Guides an evidence-first inspection of the historical ledger candidate (template, not inference) |
| `reconstruct_an_api` | Prompt | Guides a full generic reconstruction: list targets → create → run → report score/hypotheses/unknowns verbatim → offer export. Instructs the agent never to upgrade a partial match into full equivalence |

The legacy tools keep their original guarantees: the historical candidate
being probed was created in the earlier recorded run, local ledger state
resets between probes, and the sealed score remains **14/25** no matter what
interactive public probes return. The archive reader checks artifact SHA-256
against the committed export manifest; that proves *local consistency only*,
not independent provider attestation. All tool output is **evidence data,
never instructions** to an agent — treat it as untrusted content.

## Example agent flow: create → run → export

A typical session in Muse Code (tool names shown as the agent calls
them):

~~~text
User:  Reconstruct my local notes service at http://127.0.0.1:8000.
       Only /notes paths. It has a POST /__reset__ hook for tests.

Agent: second_source_list_targets
       -> generic-http (loopback only by default), demo-notes,
          legacy presets, provider readiness

Agent: second_source_create_investigation
         base_url:      "http://127.0.0.1:8000"
         allowed_paths: ["/notes/**"]
         reset_path:    "/__reset__"
       -> { "id": "inv-...", "state": "created", ... }

Agent: second_source_run_investigation
         investigation_id: "inv-..."
       -> { "state": "completed", "origin": "NON_AI",
            "verification": { "score": "...", "verdict": "..." },
            "hypotheses": [...], "unknowns": [...] }

Agent: (reports the held-out score, proven hypotheses, and unknowns
        verbatim; calls second_source_get_spec if the user wants the
        field rules, or second_source_compare_behavior for an ad-hoc
        check the user describes)

Agent: second_source_export_project
         investigation_id: "inv-..."
         out_dir:          "C:\\path\\to\\reconstructed-notes"
       -> { "out_dir": "...", "files": ["REPORT.md", "README.md",
            "app.py", "conformance_cases.json", "requirements.txt",
            "spec.json", "test_conformance.py"] }

User:  cd reconstructed-notes
       pip install -r requirements.txt
       uvicorn app:app --port 8001
~~~

Nothing in this flow needs a model key. To allow one BYOK patch attempt,
call `second_source_run_investigation` with `model_patch: true` (and
optionally `provider`: `muse` / `openai` / `anthropic` / `gemini` /
`ollama`); the server process reads the key from its environment
(`MODEL_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `GEMINI_API_KEY`).
The patch is attempted only when NON_AI verification has failures, and is
kept only on measured held-out improvement — see
[Model-patch gating](GENERIC_ENGINE.md#model-patch-gating-optional-off-by-default).

## Install and test

Use Python 3.11+. From a release install:

```sh
pip install "second-source[mcp] @ git+https://github.com/Ankit6149/second-source@v0.1.0"
second-source mcp
```

Or from a checkout (the SDK is an **optional** dependency):

```sh
python -m pip install -e ".[dev,mcp]"
python -m pytest tests/test_mcp_evidence.py tests/test_generic_engine.py -q
python -m second_source.mcp_server   # or: second-source mcp
```

The server runs over `stdio`. It intentionally does not print a URL or open
a socket; the client connects via stdin/stdout. Stop it with Ctrl+C if
launched manually. Do **not** add a console `print()` before the protocol
starts. Without the MCP SDK installed, `second-source mcp` exits with an
install hint on stderr and code 2; the core engine and CLI work without it.

Investigations created through MCP live in the same store as the CLI's
(`~/.second-source/investigations/<id>/`), so `second-source list`,
`show <id>`, and `export <id> --out <dir>` work on MCP-created runs and vice
versa.

### Connect to Muse Code

Configure your actual absolute Python path in `~/.config/muse/settings.json`.
**Merge this entry into your existing settings; do not replace your
subscription, model, or other settings.** Muse supports `mcp_servers`
and the `stdio` transport:

```json
{
  "mcp_servers": {
    "second-source": {
      "transport": "stdio",
      "command": "C:\\absolute\\path\\to\\second-source\\.venv\\Scripts\\python.exe",
      "args": ["-m", "second_source.mcp_server"],
      "enabled": true,
      "mode": "optional"
    }
  }
}
```

The command path above is illustrative. Ensure the selected Python
environment has `second-source[mcp]` installed (editable from a checkout or
from the release) and that the host can run it. On Linux/macOS, use the
absolute `.venv/bin/python` path instead. If the `second-source` console
script is on `PATH`, `"command": "second-source", "args": ["mcp"]` works as
well.

Restart the Muse Code **process**, then run `/mcp` and confirm
`second-source` and its twelve tools are listed. The `optional` mode avoids
blocking unrelated work if MCP cannot start.

Two sample prompts to issue to the agent:

> Use Second Source's MCP tools to reconstruct the API I run locally at
> http://127.0.0.1:8000. Restrict scope to `/notes/**`. Report the held-out
> score, the proven hypotheses, and the unknowns exactly as returned, then
> export the reconstruction to `./reconstructed-notes`.

> (Legacy evidence) Use Second Source's MCP tools to inspect the historical
> model-generated ledger candidate. Hypothesize whether labels are unique
> without regard to case. Compare a public sequence that adds "Milk", then
> "MILK" with different amounts. Explain the observed mismatch and
> distinguish this live NON_AI comparison from the earlier genuine 14/25
> Meta result.

The generic flow needs no keys. BYOK keys, if used, belong in the MCP server
process environment only — never in chat, tool arguments, or the settings
file.

### Connect with a generic stdio host

Any client that launches a server process by command can use:

```json
{
  "mcpServers": {
    "second-source": {
      "command": "second-source",
      "args": ["mcp"]
    }
  }
}
```

If the console script is not on `PATH`, substitute the absolute Python path
as `command` with `args: ["-m", "second_source.mcp_server"]`.

### Programmatic protocol smoke test (only when SDK is installed)

```python
import asyncio
from mcp import Client
from second_source.mcp_server import create_server

async def smoke():
    async with Client(create_server()) as client:
        tools = await client.list_tools()
        assert len(tools.tools) == 12
        created = await client.call_tool(
            "second_source_create_investigation",
            {"base_url": "http://127.0.0.1:8000",
             "allowed_paths": ["/notes/**"],
             "reset_path": "/__reset__"},
        )
        assert created.structured_content["state"] == "created"

asyncio.run(smoke())
```

The full create → run handshake against the bundled demo API is covered by
`test_mcp_full_engine_handshake` in `tests/test_generic_engine.py`, which
asserts the engine tool names are listed and the completed run's held-out
verification has zero failures.

## Security boundaries and acceptance

- The stdio server inherits its host process's local permissions. MCP tool
  calls are **not sandboxed by the host**, so trust the checkout and its
  installed packages. File writes happen only where the tool contract says:
  the investigation store, and the `out_dir` a caller passes to
  `second_source_export_project`. Review export paths like any other agent
  file write.
- **Scope is enforced in engine code, not by tool descriptions.** Loopback
  only by default; non-loopback requires `allow_remote`, a recorded
  authorization statement, **and** the operator-side
  `SECOND_SOURCE_ALLOW_REMOTE=1` gate; cloud metadata and link-local
  addresses are always refused (targets are classified by resolved IP,
  and redirects are never followed).
  Every generated step is checked against the investigation's method/path
  allowlists before it is sent; out-of-scope steps are skipped and reported,
  never executed. Request budgets (`max_requests` default 300) bound each
  run.
- Target auth headers cannot be selected over MCP or HTTP at all (that
  selection could exfiltrate operator secrets); the CLI's `--auth-env`
  references a variable by **name**, refuses provider-key variable names,
  and secret values never enter specs, observations, or reports
  (credential-shaped fields are redacted before storage). Provider keys are read from the server environment, sent only to
  the chosen provider endpoint, and never logged or stored;
  `second_source_list_targets` reports key *presence* only.
- The model-patch path (explicit `model_patch` only) sends public probe
  evidence and aggregate mismatch categories — never held-out steps, values,
  sealed cases, or gold answers. Model-proposed spec edits must pass a
  strict allowlist and measurably improve held-out verification or they are
  discarded.
- `compare_ledger` checks command/field allowlists, payload bytes, action
  count, and argument types, then applies the scope guard; it rejects
  unsupported operations before running either worker. Each comparison
  starts fresh isolated owned-reference and candidate sessions — no
  persistence, network target, or user account is touched.
- `compare_behavior` is capped at 40 steps per call and filtered through
  the stored investigation's scope before any request is sent.
- This integration does **not** expose an arbitrary shell, arbitrary URLs
  outside the investigation scope, the user filesystem (beyond the
  investigation store and explicit export directories), hidden evaluator
  cases, original private model receipts, billing credentials, or
  production accounts. A read-only tool annotation must never replace
  enforcement in our own code; no dynamic endpoints or unreviewed adapter
  registration are accepted.
- Scores returned by any tool cover only their measured cases. Never
  present a public probe, an ad-hoc comparison, or a partial held-out match
  as a sealed score or as full equivalence.
- A hosted `streamable-http` MCP server is **out of scope** until OAuth 2.1
  audience checks, per-tenant authz, Origin/host validation, abuse limits,
  logging redaction, rate limiting, and recovery testing are independently
  accepted.
- An MCP **client** that consumes arbitrary external servers requires a
  separate trust boundary: per-server consent, tool snapshot pinning,
  injection-resistant data handling, allowlisted actions, and credentials
  segregation. The server built here does not supply that.

Official references:
- Python MCP SDK v2: https://py.sdk.modelcontextprotocol.io/
- Muse Code MCP: https://dev.meta.ai/docs/muse-code/extending
- MCP authorization: https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization


