# Generic engine — how it reconstructs an authorized local HTTP API

This is the shipped HTTP adapter/tool, not the general product ceiling. See [SS-ARCH-002](GENERAL_RECONSTRUCTION_ARCHITECTURE.md) for the full black-box reconstruction direction. The generic engine reconstructs supported authorized local HTTP API patterns discovered via `/openapi.json` (or bounded custom experiments), without inspecting original source code; unsupported behaviors remain unknown or mismatched. The pipeline is
deterministic by default and needs **no model key**:

~~~text
scope check -> OpenAPI discovery -> probe wave -> NON_AI spec
-> held-out differential verification -> emitted runnable FastAPI project
~~~

An optional BYOK model patch may run between inference and final
verification, kept only on measured improvement (see
[Model-patch gating](#model-patch-gating-optional-off-by-default)).

This document describes the shipped behavior in
`src/second_source/generic/` (`scope.py`, `plan.py`, `infer.py`,
`verify.py`, `service.py`, `emit.py`, `http_api.py`), driven identically by
the CLI (`src/second_source/cli.py`), the MCP server
(`src/second_source/mcp_server.py`), and the local engine HTTP API
(`generic/http_api.py`, via `second-source serve`). All three front-ends call
the same `InvestigationService`; there is one engine, not three.

## Scope rules (fail-closed)

Every investigation starts from a `GenericScope` and is refused **before**
any request is sent if it falls outside scope
(`generic/scope.py:GenericScope.validate_target` / `check`):

| Rule | Behavior |
|:--|:--|
| Loopback only by default | Hosts `127.0.0.1`, `localhost`, `::1` (and other loopback IPs) are allowed. Anything else is refused unless `allow_remote` is set **and** an authorization statement (>= 12 characters) stating you own or are authorized to test the target is recorded. That statement is kept in every report. |
| Metadata endpoints always refused | `169.254.169.254`, `metadata.google.internal`, and all link-local addresses raise `ScopeViolation` unconditionally. |
| Address classification | Targets are classified by **resolved IP** (DNS answers, IPv4-mapped unwrapped), not hostname spelling — integer/hex host forms cannot smuggle private or metadata addresses in. Link-local, multicast, and unspecified addresses are refused even with `allow_remote`; private/LAN addresses additionally require the authorization statement to explicitly mention the private/internal network. DNS is re-resolved per connection by the HTTP stack, so a rebinding window remains a documented residual risk for authorized remote targets. |
| Redirects refused | The client never follows 3xx redirects; the redirect response itself is the observation. A target therefore cannot bounce probes (or an `Authorization` header) to an unapproved host, and every request sent is budget-counted. Provider calls use the same no-redirect rule. |
| Path encoding | Paths containing `%`, `?`, `#`, `;`, backslashes, `..` segments, or `//` are rejected before sending, so scope matching cannot diverge from target-server routing. Two infrastructure exemptions apply (still bound by the loopback/remote rules): `GET /openapi.json` discovery and the operator's `POST` reset hook. |
| Base URL shape | `base_url` is `scheme://host[:port]` with an optional plain mount prefix such as `/api` (prepended to every request; scope matching stays on logical paths). Credentials, fragments, queries, and traversal segments are rejected. |
| Path allowlist | Only paths matching `allowed_paths` may be probed. Patterns are anchored: exact match, `/foo/*` (exactly one more segment), `/foo/**` (deep). Default is `/**`; prefer tighter patterns such as `/notes/**`. Paths containing `..`, backslashes, or `//` are rejected. Steps generated outside scope are filtered out and recorded as skipped, never sent. |
| Method allowlist | Only `GET`, `POST`, `PUT`, `PATCH`, `DELETE`, further restricted by `allowed_methods`. |
| Budgets | `max_requests` (default 300, max 5000), `timeout_s` (default 10s), and `max_body_bytes` (default 256 KiB) bound every run. The report records `requests_made`. |
| Auth by env-var name only | `auth_header_env` names an environment variable holding the `Authorization` header value (header name configurable via `auth_header_name`); a scripted login recipe (`login_path` + `login_username_env`/`login_password_env`) captures a bearer token and/or session cookies into the in-memory session driver. Values are read per-request / at login time by the local client and never written into specs, observations, or reports — only variable *names* are stored. If a named variable is unset, or login yields no token/cookie, the run fails closed with `ScopeViolation`. When credentials are configured, anonymous boundary probes (`actor: "anonymous"`) settle which collections reject unauthenticated access, and the candidate enforces that boundary. |
| Reset hook | If `reset_path` is set, it is POSTed before each scenario to reset target state and is excluded from the discovered route set (it is infrastructure, not a route to reconstruct). |

## Discovery

Discovery prefers the target's own OpenAPI document — an authorized,
observable artifact, not source code (`generic/service.py:_run_inner`,
`generic/plan.py:routes_from_openapi`):

1. `GET /openapi.json`. On a 200 JSON response, routes are extracted from
   `paths` for the five known methods, with request-body schemas resolved
   through local `#/...` `$ref`s.
2. Routes are grouped into **CRUD collections** and **standalone routes**
   (`plan.py:group_collections`): a path exposing both `POST` and `GET`
   becomes a collection, paired with an item path of the form
   `<collection>/{param}` when one exists. Everything else is standalone.
3. If no in-scope probe steps can be built (no `/openapi.json` and no custom
   steps supplied), the investigation fails honestly with that error recorded
   — it never fabricates a result. Custom scenario steps (CLI
   `--steps <file.json>`) **extend** the generated probe wave when OpenAPI
   discovery succeeded; when it did not, they become the probe wave and
   held-out verification runs value-mutated copies of them (fresh string
   values, same shapes), so custom steps never double as their own held-out
   set. Without discovered collection structure, inference has little to
   compile — expect a mostly-unknowns spec. Generated steps outside scope
   are skipped and listed in `steps.json`. The discovery document itself
   (`GET /openapi.json`) is infrastructure: it is fetched even when
   `allowed_paths` is tight, so `--paths "/notes/**"` still discovers.

Sample request bodies are generated deterministically from the resolved
JSON schemas (`plan.py:sample_value`, seeded RNG, CLI `--seed`, default 7):
`example` wins, then `enum[0]`, then type-shaped values (strings from a fixed
word list plus a per-step tag, integers within declared bounds when known).

## Probe experiments

Probe steps are designed as experiments: each step distinguishes a behavioral
hypothesis (`plan.py:collection_probe_steps`). Every step has a `name`, an
`intent`, and may reference earlier responses with `$step.$id` /
`$step.field` bindings, resolved per-side with that side's own concrete ids
(`generic/normalize.py:resolve_bindings`). Per collection, the probe wave
runs the following intents (concrete step names use the collection slug as a
prefix, e.g. `notes_create_a`):

| Probe intent | How | What it distinguishes |
|:--|:--|:--|
| Baseline list shape | `GET <collection>` before any writes | List status; wrapped (`{items: [...]}`) vs bare-array shape |
| Create success + echo | `POST` a full sample body (`create_a`) | Create status (200 vs 201), echoed fields, server-generated fields (id kind: int / uuid / str, timestamps) |
| Exact duplicate | `POST` the same body again (`create_dup`) | Whether duplicates are rejected at all; conflict status |
| Second distinct create | `POST` a different body (`create_b`) | Creates are not one-shot; id progression |
| List after creates | `GET <collection>` | Created items visible; ordering |
| Fetch created item | `GET <item>/$create_a.$id` | Item-get status and shape |
| Fetch missing id | `GET <item>/$create_a.$missing` — a well-typed nonexistent id derived from the created id's type (large int / zero UUID / prefixed string) | Not-found status + error template |
| Missing required field (per declared `required`, up to 6) | `POST` body minus one field | Required-field enforcement; validation status (e.g. 400 vs 422); a field declared required but accepted when omitted is demoted — evidence wins over the schema |
| Wrong type | `POST` with the first string field set to a number | Strict typing vs coercion; validation status |
| Whitespace trimming | `POST` first string field padded with spaces | Whether the echoed value is trimmed |
| Empty string | `POST` first required string field as `""` | Non-empty (nonblank) enforcement |
| Uniqueness attribution (per string field, up to 3) | `POST` a fresh body keeping exactly one string field identical to `create_a`, varying everything else | Rejection implicates that field as unique; conflict status |
| Case-insensitive uniqueness | Same as above with the shared field upper-cased | Whether uniqueness ignores case |
| Below minimum / above maximum (per integer field with declared bounds, up to 3) | `POST` with `minimum-1` / `maximum+1` | Whether declared bounds are actually enforced |
| Server defaults | `POST` with only required fields (`create_minimal`) | Defaults for omitted optionals, read back from the response |
| Update semantics | `PUT` or `PATCH` (whichever the item path exposes) then `GET` | Update status; whether the update persisted |
| Delete semantics | `DELETE` the created item, `GET` it again, `DELETE` it again | Delete status (200 vs 204), whether delete returns the item, deleted-item and second-delete statuses |
| Final list | `GET <collection>` | End-state consistency |

Standalone (non-collection) routes get **one sample request each** per wave
(`plan.py:standalone_steps`) — see [Limitations](#limitations) for what that
does and does not prove.

The **held-out** wave (`plan.py:collection_heldout_steps`) is generated with
a different seed, fresh values, and adversarial ordering, and is **never
shown to inference or to any model**: baseline list, two creates, an exact
duplicate of the first, list, a case-variant duplicate of the first string
field, an empty-string create, a negative-integer (`-1`) create for the first
integer field, a create with an unknown field (`zz_unknown_field`), fetch,
fetch-missing, delete-missing, delete, fetch-deleted, final list.

## Inference rules + unknowns discipline

The evidence compiler (`generic/infer.py:infer_spec`) turns probe
observations into a `BehavioralSpec` (`spec.json`,
`kind: second-source/behavioral-spec`, version 1). OpenAPI declarations are
treated as **hypotheses**: observed behavior wins on conflict, and a declared
constraint is only kept in the spec when enforcement was actually observed.

Per collection the spec records: `item_path`, `id_field` / `id_kind`
(detected from the create echo), `fields` (per-field rules), `server_fields`
(fields present in the response but not the request), `response_fields`,
`list_wrapper` (wrapper key when lists are wrapped, else `null`),
`statuses`, `error_templates` (normalized observed error bodies per failure
kind), `list_meta` (sibling fields proven to mirror the item count, e.g.
`total`), `allow_unknown_fields`, and delete-body shape
(`delete_returns_item`, or `delete_wrapper` when the removed item returns
under a key such as `deleted`).

Per-field rules are set only from direct probe evidence:

| Spec rule | Set when (probe evidence) |
|:--|:--|
| `type`, `required` (initial) | From the OpenAPI schema; if no request schema was discovered, types are guessed from one create sample **and** that guess is recorded under `unknowns`. |
| `required` (confirmed / demoted) | The omit-one-field probe is rejected (confirmed, and its status becomes `statuses.validation`), or accepted despite a `required` declaration (demoted to optional, with an "evidence wins" hypothesis note). |
| `default` | The minimal-create response contains the field when it was not sent (also seeded from a schema `default` when present). |
| `trim` | The padded-create echo equals the sent value stripped and differs from the sent value. |
| `nonempty` | The empty-string create is rejected. |
| `unique` | The same-value probe for that field is rejected; `statuses.conflict` takes its status. |
| `unique_case_insensitive` | The upper-cased same-value probe is also rejected. |
| `minimum` / `maximum` | The below-minimum / above-maximum probe is rejected (bounds are never copied from the schema on faith). |

Statuses (`create`, `list`, `get`, `update`, `delete`, `not_found`,
`delete_missing`, `validation`, `conflict`) are read from the corresponding
observations rather than assumed; the defaults (201/200/200/200/204/404/404/
422/409) apply only until an observation replaces them. `allow_unknown_fields`
follows the schema's `additionalProperties` (unknown fields are disallowed
only when the schema explicitly forbids them); the unknown-field case itself
is exercised in the held-out wave, so a wrong assumption shows up as a
measured mismatch instead of a silent pass.

Two lists ship inside every spec, and this distinction is load-bearing:

- **`hypotheses`** — rules that were proven, each string citing its evidence,
  e.g. `/notes.title is unique (evidence: same-value probe -> 409)`.
- **`unknowns`** — everything the probe wave could not settle, recorded
  instead of being guessed silently. This currently includes, per collection:
  unknown-field handling, auth, pagination, and concurrency ("not settled by
  the probe wave"); plus situational entries such as a failing baseline
  create ("collection behavior is largely unknown"), an accepted/coerced
  wrong-type value, a duplicate rejection that could not be attributed to a
  single field (possible composite rule), and every standalone route
  ("replayed from one observation (low confidence)").

If the baseline create fails, inference returns the skeleton spec plus an
`unknowns` entry saying so; the run still proceeds to verification so the
report shows measured failures rather than claiming a reconstruction.

### The bundled demo as a worked example

`second-source demo` runs this exact pipeline against the bundled Notes API
(`src/second_source/demo_api.py`). Its quirks are never told to the engine
and are inferred from probes: titles are trimmed and must be non-empty,
titles are unique case-insensitively (409 on conflict), `priority` defaults
to 3 and must stay within 1..5, unknown fields are rejected, missing notes
return 404. In `tests/test_generic_engine.py` the inferred spec asserts
exactly those rules (`title.unique`, `title.unique_case_insensitive`,
`title.trim`, `title.nonempty`, `priority.default == 3`, `minimum == 1`,
`maximum == 5`, `statuses.create == 201`, `statuses.conflict == 409`,
`allow_unknown_fields is False`) and held-out verification fully matches
(`failed == 0`).

## Verification semantics

Verification is a **differential** check on the held-out wave
(`generic/verify.py:compare_runs`): the same steps run against the live
reference and against the in-memory candidate interpreter built from the
inferred spec (`generic/candidate.py`), then step results are compared by
name.

- **Normalized comparison.** Two servers never produce the same ids or
  timestamps, so bodies are compared after `normalize()`
  (`generic/normalize.py`) replaces volatile leaves with typed placeholders:
  `id` / `*_id` fields -> `<id>`, UUID-shaped strings -> `<uuid>`,
  ISO-timestamp-shaped strings and timestamp-named fields -> `<timestamp>`.
  Everything else must match **exactly** for success responses: same status
  and `ref_normalized == cand_normalized`.
- **Error signature for 4xx/5xx.** When the reference status is >= 400, the
  comparison requires the **same status** and the same *structural
  signature* instead of identical text: leaf values are replaced by type
  placeholders (`<str>`, `<num>`, `<bool>`), lists keep only their first
  element's signature, and nesting is capped at depth 2 (below that,
  objects/arrays collapse to `<object>` / `<array>`). Human-readable error
  text legitimately varies (and frameworks echo the offending payload), so
  exact-text matching would fail equivalent errors; the report keeps both
  full normalized bodies for every mismatch so nothing is hidden.
- **Indeterminate is not a pass.** A step is `indeterminate` when the
  reference was unreachable (`transport_error`), a `$step` binding failed,
  or the candidate step is missing. Indeterminate steps count in the
  denominator.
- **Score and verdict.** The result reports `passed`/`failed`/`indeterminate`,
  `score` as `"passed/total"`, per-step details, and full mismatch records
  (intent, both statuses, both normalized bodies). The verdict is
  `match_on_measured_cases` (at least one pass, zero failures),
  `partial_match` (some passes, some failures), or `cannot_verify` (no
  passes). A score covers **only** the measured cases, that reference, and
  that spec digest (SHA-256 recorded in the report). It is not a claim of
  full equivalence, and upgrades of a partial match into "equivalent" are
  never made by the tooling.

Ad-hoc comparisons (MCP `second_source_compare_behavior`, HTTP
`POST /engine/v1/investigations/{id}/compare`) reuse the same comparator
against the stored spec and are labeled NON_AI public comparisons; they never
change any stored score.

## Artifacts and emitted project layout

Each investigation persists under
`~/.second-source/investigations/<id>/` (override via the service root):

| File | Contents |
|:--|:--|
| `scope.json` | The exact `GenericScope` (auth stored as env-var name only). |
| `steps.json` | Probe + held-out step lists and scope-skipped step names. |
| `observations.json` | Raw probe observations (status, body, normalized body). |
| `spec.json` | The inferred behavioral spec (rules + hypotheses + unknowns). |
| `verification.json` | Held-out reference run + full comparison result. |
| `report.json` / `report.md` | State, origin label, verification summary, spec SHA-256, `requests_made`, hypotheses, unknowns, mismatches. |
| `control.json` | Interactive control state (`run`/`pause`/`cancel` + approved step names). Written atomically; the Lab and HTTP `POST /{id}/control` drive it. With `require_approval_for_mutations`, every mutating step (including the reset canary create) blocks in `waiting_for_approval` until approved by name. |
| `events.jsonl` | Append-only timeline: state transitions, control commands, and per-step observations (method/path/status/actor only — never bodies or secrets). Served at `GET /{id}/events`. |

Captured browser sessions (L2) live outside run artifacts in
`~/.second-source/vault/<ref>.json` (DPAPI-encrypted on Windows; owner-only file permissions on other platforms, not encryption).
`second-source capture-session <url> --ref NAME` lets the operator sign
in personally in a real browser (MFA included); investigations then
pass `--session-ref NAME` and the driver loads cookies/token in memory
only. A run can also start its own trusted local target with
`investigate --sandbox-command '<JSON argv>'` (Stage-1 process
lifecycle: free loopback port, env allowlist, readiness wait,
guaranteed stop — not isolation for untrusted code).

`export_project` (`generic/emit.py:emit_project`, CLI `--out` / `export`,
MCP `second_source_export_project`) writes a standalone runnable project:

~~~text
<out>/
|-- app.py                   # FastAPI app; embeds the candidate interpreter verbatim
|-- spec.json                # the verified BehavioralSpec (behavior definition)
|-- conformance_cases.json   # public probe cases + expected status/normalized body
|-- test_conformance.py      # pytest replay of the public probe cases
|-- requirements.txt         # fastapi, uvicorn
|-- REPORT.md                # investigation id, origin, held-out score
`-- README.md                # how to run it
~~~

The emitted `app.py` embeds the candidate-interpreter source between the
`EMBED START` / `EMBED END` markers of `generic/candidate.py` — the exact
code verification executed. Deployment and persistence settings can still affect
observed behavior; independently test the emitted app. Run it with `pip install -r requirements.txt && uvicorn
app:app --port 8000`. It serves `GET /` (provenance + collection list),
`POST /__reset__` (clears test state), and dispatches all other routes
through the interpreter. State is in-memory by default; setting `SECOND_SOURCE_STATE_FILE=state.db` enables SQLite persistence across restarts.
`test_conformance.py` replays the public probe cases: statuses must match
exactly; success bodies must match after volatile normalization
(in `tests/test_generic_engine.py` the emitted demo project's own conformance
test passes under `pytest`).

## Model-patch gating (optional, off by default)

With `--model-patch` (CLI), `model_patch: true` (MCP/HTTP), and a BYOK key,
one bounded model call may **propose** spec edits
(`src/second_source/providers.py:propose_patch`). Providers: `muse`
(`MODEL_API_KEY`, default model `muse-spark-1.3`), `openai`
(`OPENAI_API_KEY`), `anthropic` (`ANTHROPIC_API_KEY`), `gemini`
(`GEMINI_API_KEY`), and local `ollama` (no key). The gating is strict:

1. The patch path runs **only if** the NON_AI verification already has
   failures; a fully matching spec is never modified by a model call.
2. The model receives **public evidence only**: the current spec, the public
   probe observations, and aggregate mismatch *categories* (intent + both
   statuses). Held-out steps, values, and bodies are never sent.
3. Proposed edits must survive an allowlist (`providers.py:apply_patch`, at
   most 20 ops): `set_field_rule` (only `unique`, `unique_case_insensitive`,
   `trim`, `nonempty`, `required`, `minimum`, `maximum`, `default`, `type`),
   `set_status` (known status keys, 100–599), `set_allow_unknown_fields`,
   `set_list_wrapper`. Anything else — unknown op, unknown collection/field —
   rejects the whole patch.
4. The patched spec is re-verified against the **same** held-out reference
   run. It is kept **only on measured improvement**
   (`passed` strictly increases *and* `failed` strictly decreases). Otherwise
   the NON_AI spec stands. The report's `origin` becomes `MODEL_PATCHED` only
   when a patch is kept, and records provider, model, response id, ops, and
   `score_before` / `score_after` either way.

An API call alone proves nothing; provider errors and rejected patches are
recorded in the report and leave the NON_AI result unchanged.

## Limitations

- **CRUD-shaped APIs work best.** Collections (list/create plus item
  get/update/delete) get the full experiment design above. RPC-style
  endpoints, computed/derived responses, file uploads, streaming, and
  multi-step workflows are only partially observable with the current probes.
- **Standalone routes are low-confidence replay.** A non-collection route is
  reconstructed by replaying the single observed status + normalized body
  template. That is a recording, not inferred behavior; every such route is
  flagged in `unknowns`, and held-out values differing from the probe sample
  may mismatch.
- **Discovery requires `/openapi.json`** (or operator-supplied custom steps).
  Field rules are inferred from the declared request schema plus probes;
  APIs with untyped or undocumented bodies get types guessed from one create
  sample — recorded under `unknowns`, not hidden.
- **Auth covers static headers, scripted JSON logins, OAuth form
  grants, and captured browser sessions.** The login recipe captures a
  token/cookies in memory for the run; `login_grant` additionally
  supports `client_credentials`, `refresh_token`, and the OAuth
  **device flow** (user code surfaced as a `device_code` event /
  `waiting_for_human_auth` state; the driver only polls).
  Authorization-code flows are handled by signing in personally in a
  real browser via `capture-session` and reusing `--session-ref`.
  Anonymous boundary and second-persona probes settle whether
  collections reject unauthenticated access and whether data is
  per-user isolated (the candidate enforces both; credential
  *validation* itself is not reconstructed — the emitted app treats
  any presented Authorization/Cookie header as authenticated, keyed
  by a hash of the presented credential). A mid-run 401 pauses in
  `waiting_for_human_auth` for re-authentication instead of recording
  misleading failures. Roles beyond measured personas, and token
  refresh *rotation* semantics beyond re-login, stay under
  `unknowns`. Secret values never enter artifacts, but the engine
  does send them to the (in-scope) target on each request.
- **No pagination inference yet.** Page/limit parameters, cursors, totals,
  filtering, and sorting semantics are not probed; list ordering beyond the
  observed snapshots is unproven. Pagination is listed under `unknowns` for
  every collection.
- **Concurrency and time are unprobed.** Races, idempotency keys, TTLs, and
  rate limiting are outside the probe wave (also listed under `unknowns`).
- **In-memory reconstruction.** The emitted project keeps state in process
  memory with `POST /__reset__`; persistence, migrations, and multi-instance
  consistency are out of scope.
- **Measured cases only.** Even a `match_on_measured_cases` verdict proves
  nothing beyond the held-out steps named in the report. Read `unknowns` in
  `spec.json` before relying on any behavior the probes did not exercise.

## Entry points (same engine)

| Surface | How |
|:--|:--|
| CLI | `second-source demo`, `second-source investigate <url> --out <dir>`, `list`, `show`, `export`, `providers` (`src/second_source/cli.py`) |
| MCP (stdio) | `second-source mcp` — see [MCP integration](MCP_INTEGRATION.md) |
| Local HTTP API | `second-source serve` — `GET /engine/v1/health`, `GET /engine/v1/targets`, `POST/GET /engine/v1/investigations[...]` on loopback only (`generic/http_api.py`). Pinned legacy presets are reported there as unavailable with a pointer to `scripts/investigation_engine.py`; they are not silently served by the generic engine. |

The earlier **legacy presets** remain measured, bounded results of the legacy
local engine (`scripts/investigation_engine.py`), not of this generic engine:
Vikunja 19/19, File Browser 7/7, Gitea 6/6 public, PocketBase 9/9 baseline.
Keep those provenances separate; do not present any of them as generic-engine
scores or as whole-application equivalence.

## Sandbox tiers, benchmarks, release gates

Targets can be brought up by the engine itself. **Stage 1**
(`--sandbox-command '<JSON argv>'`) manages an operator-trusted local
process lifecycle: free loopback port, readiness wait, canary-proven
reset, guaranteed teardown. It is a lifecycle manager, not a security
boundary. **Stage 2** (`--container-image IMAGE@sha256:<64 hex>`,
`--container-port`, `--container-command '<JSON argv>'`) runs the
target in a hardened container: digest-pinned image required, internal
network with loopback-only publish, read-only filesystem with tmpfs,
all capabilities dropped, `no-new-privileges`, unprivileged user,
memory/CPU/PID limits, env allowlist, forced cleanup. When no
Docker/Podman binary exists it raises `SandboxUnavailable` and stops;
it never silently downgrades untrusted code to a host process.

The **public benchmark corpus** (`benchmarks/`) runs full
investigations against targets the engine has never seen the source
of — validation quirks (including distinct error bodies per failure
class), `limit`/`offset` pagination, and login + per-user isolation —
and publishes every result in `benchmarks/SCOREBOARD.md`. Run it with
`python -m benchmarks.run_benchmarks`. Releases are gated on the
corpus plus the full test sweep; see
[RELEASE_GATES.md](RELEASE_GATES.md).


