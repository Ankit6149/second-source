# Second Source — General software reconstruction architecture

**SS-ARCH-002 | 10 December 2026 | Owner-confirmed product direction; proposed engineering design.**
This document governs the post-hackathon architecture direction. It does not certify implementation, security, universal reconstruction, hosting, cost or release readiness. The original [Master PRD](MASTER_PRD.md), frozen experiments and releases remain historical evidence.

## 1. North star and boundaries

Given a running piece of software that the user owns or has explicit rights to investigate and independently reimplement, learn its observable behavior without access to its original source code; independently design, build, run and verify a replacement. Input is software, not its repository or a prompt describing it. The user may specify scope and constraints, but need not write the specification. The output is new source, runnable software, a behavior model, evidence, measured differences and unknowns. A demo is a benchmark, not the product.

A finite black-box trace cannot identify a unique implementation or prove arbitrary future behavior. Hidden logic, unavailable roles, external systems, data, nondeterminism, platform differences and rights restrictions constrain the result. Preserve independent implementation; do not retrieve source bundles, source maps, decompile binaries, bypass access controls/DRM or copy proprietary assets. Public access alone is not authorization. Obtain rights for reference testing AND reimplementation/distribution. Output should reproduce permitted behavior, not claim original implementation or identity. Regulated/safety-critical systems require specialist review and are not initial autonomous targets.

## 2. Evidence baseline (not a new acceptance run)

* v0.2.0 published release: bounded local HTTP reconstruction, OpenAPI/custom probes, inferred rules, FastAPI candidate, measured held-out comparison, export and local MCP. CRUD-like patterns work best; unsupported behavior is not guaranteed.
* Notes fixture: no-model-key NON_AI demo. Issue #97 contains a contributor's self-reported Linux/Python 3.12.3 fresh install and 16/16 measured match; not independently reproduced in this review.
* Historical CLI ledger, HTTP Vikunja/File Browser/Gitea/PocketBase presets and motion-slice experiments: preserve named suites, origin labels and mismatches. File Browser documented admin-list and duplicate differences despite passing bounded cases. The 1.05 px recorded spring-drag RMSE is a fixture result, not general web fidelity.
* Current generic scope, session, evidence, provider, orchestration, candidate and verifier modules are reusable foundations. Local vault uses DPAPI on Windows and file permissions elsewhere (not encrypted there). The older sandbox adapter only supports a bounded approved ledger runner; E2B/Daytona activation and isolation were not verified. Hosted worker is bounded NON_AI, not autonomous general execution.
* No verified unrestricted UI-to-full-stack, desktop/mobile reconstruction, native binary rebuild, Cloudflare job or universal fidelity. See [generic engine](GENERIC_ENGINE.md), [browser evidence](BROWSER_FILEBROWSER_SLICE.md), [sandbox boundary](SANDBOX_BACKEND.md), [release](https://github.com/Ankit6149/second-source/releases/tag/v0.2.0), [external report](https://github.com/Ankit6149/second-source/issues/97).

## 3. Target and environment coverage

All rows after the bounded current HTTP/CLI experiments are planned capabilities or research, not shipped support. Each target is defined by a platform, access channel, input/output contract, observable state, reset strategy, allowed operations, dependencies and acceptance oracle. Mixed software can expose several channels. A capability negotiation step returns SUPPORTED, EXPERIMENTAL, BLOCKED, or UNSUPPORTED before a job starts.

| Target | Execution / access | Observable evidence and reconstruction | Acceptance and limits |
|---|---|---|---|
| Static sites, SPAs, SSR, PWA | Browser contexts / local browser / Browser Run | Rendered DOM, accessibility, images, interactions, offline cache effects; build independent UI/router | Responsive screenshots, navigation, forms, offline/reconnect; no original bundles |
| Authenticated SaaS, admin apps | Owner-provisioned tenant; live browser and permitted API | Role-bound workflow/state graph, validation, persistence, integration stubs; full-stack candidate | Separate test personas, resettable data, end-to-end tests; no real production writes |
| REST, GraphQL, RPC, WebSocket, SSE | Protocol adapters on authorized endpoints | Requests, responses, errors, events, ordering, schema when offered | Fresh payloads, sequences, concurrency, disconnect; bounded current HTTP only |
| CLI, TUI, scripts | Isolated OS shell / pseudo-terminal | Arguments, stdin/out/err, exit codes, files, interactive terminal cells | Fresh input corpus, subprocess and file effects, signals; ledger experiment only |
| Desktop Windows | Licensed Windows VM or approved local agent; UI Automation | Screens, accessibility tree, menus, shortcuts, dialogs, permitted files | Installer, lifecycle, multiple windows, offline/online; no binary introspection |
| Desktop macOS | Licensed Mac host; accessibility / Appium Mac2 | Menus, windows, gestures, user-visible filesystem effects | Native lifecycle, permissions, signing separately; Linux container insufficient |
| Desktop Linux | Isolated X11/Wayland desktop; AT-SPI where exposed | GUI, terminal, files, keyboard/mouse | Distribution/display-stack differences; screenshots and behavior |
| Android native/hybrid | Emulator or test device; Appium UiAutomator2 | Accessibility, touch, rotation, notifications, permission prompts | Lifecycle, offline, deep links, device matrix; no APK decompilation |
| iOS/iPadOS | macOS/Xcode simulator or approved real device; XCUITest | UI tree, gestures, lifecycle, permissions | Signing, entitlement and simulator/device differences; no extraction |
| Libraries/SDKs/plugins/extensions | Authorized installed callable package or host; isolated language runtime | Public calls, returns, exceptions, side effects, host messages | Contract tests across versions, edge cases and lifecycle; no library source |
| Daemons/services/jobs/workers | Isolated process, container, scheduler and test broker | Logs intended for user/operator, public health/IPC, event effects, retries | Startup/shutdown, duplicate/reordered events, timeouts, recovery |
| Databases/data processing/ETL | Test DBs and synthetic inputs; protocol and file adapters | Query/output schema, transactions, consistency, exported data | Metamorphic tests, rollback, reproducibility; no production data copying |
| Offline utilities/file converters | Snapshot filesystem with synthetic documents | File formats, errors, output transformations, progress | Roundtrip/property tests, malformed permitted inputs; no copyrighted asset reuse |
| Games/3D/media tools | GUI and GPU-enabled VM/test device, permitted controls | Frames, input trajectories, timing, game rules, output formats | Behavioral/visual tolerances, deterministic seeds where possible; no asset/engine copying or anti-cheat bypass |
| Embedded/IoT/hardware-connected | Emulator, simulator or explicitly authorized bench with physical interlocks | Documented I/O, protocol messages, sensor/actuator response | Hardware-in-loop and fail-safe validation by qualified operators; no unsafe autonomous actuation |
| Distributed/multi-component | Isolated test cluster, event broker, network simulation | Public interfaces, cross-service ordering, failure behavior | Dependency substitution, partitions, load, consistency; bounded scope and observability |
| Legacy proprietary / inaccessible | Licensed reference host or owner-provided access | Only exposed behavior and permitted data | Unknowns explicit; unavailable access, unsupported OS, license, safety or oracle => decline/pause |

## 4. User journey and control states

```mermaid
flowchart TD
  A[Authorized reference + intended deliverable] --> B{Rights and capability check}
  B -->|Unsupported or unsafe| X[Explain limits; do not execute]
  B -->|Accepted scope| C[Create isolated reference session]
  C --> D{Login required?}
  D -->|Yes| E[Human takeover or approved test persona]
  E --> F[Resume with scoped session handle]
  D -->|No| F
  F --> G[Explore and design experiments]
  G --> H[Evidence-backed behavior model]
  H --> I[Build independent candidate]
  I --> J[Run private preview]
  J --> K[Independent evaluation]
  K -->|Mismatch and budget available| G
  K -->|Scope accepted| L[Deliver code, preview and evidence]
  K -->|Budget/unknown/blocker| M[Partial result and explicit limitations]
```

Job lifecycle: draft -> scope_review -> ready -> investigating -> modelling -> building -> evaluating -> repair -> delivered / partial / failed / cancelled. Orthogonal wait states: waiting_for_auth, waiting_for_approval, waiting_for_capacity. Each state has a durable revision, actor, timestamps, reason and artifact references. Resume only from committed checkpoints; a crash after an external side effect with unknown outcome requires reconciliation, not blind replay. User can pause, cancel, narrow scope, revoke sessions, inspect evidence, download permitted outputs, and approve final deployment separately.

## 5. Complete subsystem map

```mermaid
flowchart TB
  U[Workspace / CLI / MCP] --> C[Control plane: scope, policy, job, budget]
  C --> H[Agent harness: reasoning, tasks, context]
  H --> R[Reference adapter and session broker]
  R --> O[Observation and sanitization]
  O --> E[Evidence store and behavioral model]
  E --> P[Experiment planner]
  P --> C
  E --> B[Independent architect and builder]
  B --> W[Build sandbox and private preview]
  W --> V[Independent verifier]
  R --> V
  V --> D[Delivery gate and evidence report]
  V -->|Sanitized mismatch only| H
```

| ID / subsystem | Interface / responsibility | Minimum acceptance |
|---|---|---|
| S01 Product workspace | Target intake, capability preflight, browser live view, progress, previews, source/evidence, approvals, CLI/MCP clients | Actual job states, no fake progress, accessible cancellation |
| S02 Policy and ownership | Signed scope manifest, tenant/role identity, consent, allowed verbs/routes/files, expiration, immutable scope digest | All adapters reject out-of-scope actions before dispatch |
| S03 Access broker | Auth handoff, disposable accounts, credentials via opaque handles, revocation, expiry, persona isolation | No secrets in prompts, logs, builder or public export; login recording suppressed |
| S04 Reference adapters | Discover capabilities, connect, observe, act, reset, health, disconnect | Conformance suite and explicit unsupported actions; no source inspection |
| S05 Observation capture | Screens, semantic/accessibility tree, visible layout, timing, protocol I/O, stdout/err/file effects | Structured events with source/clock/actor, raw secrets excluded |
| S06 Evidence and provenance | Immutable artifacts, hashes, scope, sanitization receipts, retention and lineage | Every claim has evidence IDs or UNKNOWN; artifacts tenant-scoped |
| S07 Exploration and modelling | Discover actions, states, entities, relations, affordances, role boundaries, side effects | No assumed feature promoted to observed fact; graph versioned |
| S08 Experimentation | Hypothesis generation, information gain, reset/replay, controlled input variation, risk classification | Mutations require approved disposable data; reproducible seeds/budgets |
| S09 Agent harness | Model routing, tool registry, task DAG, skill retrieval, context compaction, checkpoints and recovery | Model proposes; external policy decides; interruption tests |
| S10 Architecture planner | Select candidate platform/stack from inferred requirements and user constraints | Dependency/rights/runtime plan, traceability and unsupported features |
| S11 Builder | New source, frontend/backend/data/CLI code, dependencies, migrations, integration and Git revisions | Reproducible build, no reference credentials or gold tests |
| S12 Execution provider | Linux containers, isolates, browser, native VM/local agent interfaces | Resource and egress enforcement, filesystem/tenant isolation, cleanup receipts |
| S13 Preview | Authenticated private candidate runtime and user inspection | No public deploy by default, sandbox escapes/preview origin tested |
| S14 QA tools | Functional/UI/API/CLI/property/state/reliability tests and diagnostics | Versioned public/dev cases, repeatable comparison |
| S15 Independent evaluation | Protected suites and oracle; reference/candidate comparison, normalized nondeterminism | Candidate digest frozen; hidden tests isolated; mismatch and indeterminate retained |
| S16 Repair | Diagnose, collect new public evidence, generate and test bounded changes | No gold leakage; regression checks and fresh final suite |
| S17 Control plane | Durable job scheduling, leases, events, metering, audit, retry reconciliation, kill switch | Tenant checks on every operation, idempotency, hard budget and recovery |
| S18 Delivery | New source, manifest, private preview, test suite/report, unresolved differences, licenses/SBOM | Only scoped claim at gate; explicit approval for external deployment |

## 6. Reference and authentication broker

Login modes: anonymous authorized public surface; owner-provided disposable account; operator signs in on the remote live browser; official scoped OAuth/device flow; owner-approved native session; multi-role accounts. Temporary accounts belong to an authorized test tenant, with owner-controlled provisioning and deletion, never fake identities or entitlement bypass. An expired session pauses the run. MFA, passkeys, CAPTCHA, payments and consent require human intervention or supported legitimate flows, never circumvention.

Lease sequence: allocate isolated profile -> pause agent/recording for login -> user signs in -> verify scope and identity -> issue short-lived opaque session handle -> permit typed actions through broker -> revoke/expire -> clear session and delete artifacts according to retention. Do not export browser storage state to model or builder. Redact URLs/query strings, headers, cookies, screenshots, downloads, logs and error text before storage/model delivery. No credentials in generated source. Role switching means distinct contexts, not sharing cookies. Protect takeover links with tenant identity, expiration and anti-replay. No user credentials requested in chat.

```mermaid
sequenceDiagram
  participant U as User
  participant B as Broker
  participant R as Reference browser
  participant A as Investigator
  U->>B: Approve scope and test persona
  B->>R: Create isolated session
  R-->>U: Authenticated human takeover
  U->>R: Login / MFA
  R-->>B: Session ready (secret stays broker-side)
  B-->>A: Opaque scoped capability
  A->>B: Propose permitted action
  B->>R: Validate and execute
  R-->>B: Observation
  B-->>A: Sanitized evidence
  U->>B: Revoke
  B->>R: Terminate / clear
```

## 7. Observation, exploration and active learning

A scraper is only one capture tool. Prefer rendered semantic trees and user-visible output; screenshots and coordinate actions are fallback for canvas/native surfaces. Browser requests may expose permitted protocol semantics but not implementation source. CLI adapter captures argv, stdin, stdout, stderr, exit, duration and authorized file diffs. Desktop/mobile adapters record visible controls, gestures, accessibility and lifecycle. Every event has run/target/actor/role/time/input/output/state_before/state_after/artifact hashes and redaction receipt.

Behavior model: a typed, versioned graph of screens, entities, operations, state transitions, guards, effects, dependencies, observations, hypotheses and uncertainties. Rules have evidence refs, observed/inferred/unknown status, confidence rationale, counterexamples and last verified reference revision. Normalize unstable timestamps/IDs only via declared comparator rules. Separate observed absence from untested behavior. No copy of private implementation.

Example: observe task form; test valid synthetic title, empty title, repeated title, deadline boundary, refresh, status change, second authorized role and disposable delete/reset. Learn validation and persistence from reference responses, not assumptions. For CLI: compare help, exit status, stdin/file inputs, invalid flags and repeated invocation. For GUI: explore menu, dialog, keyboard, undo and restart. Experiment planner ranks expected information gain against risk, cost and novelty, with state checkpoints and hard policy. No destructive tests against live data. Stop when scoped uncertainty is reduced enough, budget exhausted or access fails; report unvisited states.

## 8. Agents, harness and context

Start with investigator, builder and verifier; other responsibilities are on-demand roles (explorer, analyst, experimenter, architect, frontend/backend/data/native specialist, integration/QA, repair). Lead investigator coordinates a dependency DAG, not uncontrolled swarms. Tool calls have typed schemas, capability IDs, run/tenant identity, budgets, timeout, idempotency and provenance; untrusted content is data, not an instruction. Models may not grant scope, approve spend, access secrets or alter evaluator criteria.

Context tiers: immediate working context; per-task summary linked to evidence; durable behavior graph and artifact index; isolated build workspace; protected evaluator context. Compaction preserves unknowns and provenance. Use model abstraction/BYOK, route cheaper tasks to small models and deterministic tools, stronger reasoning only when justified. Retry provider failures under cap; no silent paid fallback. Benchmark single agent vs delegated roles, tool accuracy, cost, latency, checkpoint restore and leakage.

## 9. Compute and trust boundaries

```mermaid
flowchart LR
  H[Trusted control plane] --> R[Reference environment: scoped session]
  H --> B[Builder: isolated filesystem and shell]
  H --> V[Verifier: sealed tests]
  H --> P[Private preview: generated app]
  R -->|Redacted evidence only| B
  R -->|Controlled oracle| V
  B -->|Frozen candidate hash| V
  B -->|Approved artifact| P
  V -->|Public diagnostic only| B
```

Reference credentials stay in reference broker. Builder has only sanitized evidence, approved package mirrors, separate workspace and bounded execution. Verifier has independently issued reference capability, protected suite, fresh candidate instance and scoring code; no shared writable state with builder. Preview runs candidate with synthetic credentials/data; treat it as untrusted. Trust zones may be separate processes/containers/VMs, not necessarily four always-on computers. Deny default egress, metadata/private network access, arbitrary host mounts, container sockets and secret inheritance; pin permitted destinations, handle redirects and DNS rebinding. Network controls must be enforced outside model-written code. Check CPU/RAM/disk/PIDs/time/log/output limits, resource accounting, forced termination and cleanup. Do not assume a provider sandbox by name proves these guarantees.

## 10. Cloudflare and provider decisions

Cloudflare Computer is a preview workspace/runtime combining durable files and execution backends, not a universal desktop OS. Browser Run provides live view/human takeover, and internal hostnames for private development previews. Sandbox supplies Linux execution; Dynamic Workers can run compatible lightweight JS; Agents SDK offers Think, Pi and OpenCode harnesses. Think APIs are experimental. Workflows/Durable Objects can coordinate state; R2 can store artifacts; AI Gateway can meter inference. These are candidate integrations, not activated features. Platform-specific native VM/local agent adapters are still needed. Keep Python engine and verification; add a provider-neutral TypeScript/HTTP control adapter only after contract tests.

| Option | Strength | Gate / tradeoff |
|---|---|---|
| Local Playwright + isolated container | No new cloud fee, reproducible owned targets | Operator machine capacity; no unrestricted host shell; OS differences |
| Cloudflare Computer + Sandbox + Browser Run | Durable agent workspace, browser and private dev server | Preview API stability, paid compute, prove egress/tenant isolation and cleanup |
| E2B / Daytona | Alternative Linux execution; desktop options require assessment | Verify live SDK, template identity, egress, lifecycle, price; no automatic fallback |
| Native VM / local connector | Windows, macOS, Linux GUI and peripheral access | Licensing, signing, isolation, device availability, physical safety |
| Appium / native accessibility | Mobile/desktop observable UI | Driver and OS support varies; real devices/simulators and permissions required |

Provider contract: allocate(capabilities, limits, policy), attach_browser/terminal, read/write scoped workspace, exec approved task, snapshot, restore, expose_private_preview, collect artifact, terminate. Return explicit capability receipt and resource ledger; tests prove enforcement. Browser time, compute, storage, egress and model tokens separately metered. Local-first until paid owner approval. No unrestricted public jobs. Price estimates must be checked against live pricing and account entitlements before dispatch; open source does not mean free infrastructure.

## 11. Independent builder and verifier

Use evidence graph to design interface, state/rules, API, data persistence and deployment. Choose a supported language/stack; never infer original source. Break into tasks with explicit contracts and dependency order. Build in clean environment, pin packages, record SBOM/licenses, run lint/build/dev tests, launch private preview; archive a reproducible new source tree and candidate digest. For a native app, package for target OS only after installer/permissions/signing validation. External dependencies represented by owner-approved mocks or interfaces, not fabricated integration success.

Verification separates public exploration/dev tests, feedback tests and final withheld cases. Freeze candidate SHA, reference version/tenant/fixture, scope, seed, comparator/tolerance, suite digest and evaluation version before final run. Execute reference and candidate from fresh state and independently compare UI, semantics, errors, API, file effects, role boundaries, persistence, timing and complete workflows. For stochastic output, compare distributions under prespecified repetitions/tolerances; for timing use controlled environment and repeated trials. Missing reference access or flaky oracle => indeterminate. Record pass/fail/indeterminate separately; pass rate = pass/(pass+fail), determinate rate = (pass+fail)/total, feature coverage = observed/tested scoped behaviors with denominator explicitly defined. Never label a finite match as full equivalence. Security and data-loss failures block delivery regardless of aggregate score. Repair uses public mismatch evidence and new experiments; final held-out tests never fed back, reserve a fresh suite after feedback. Stop on convergence, limit or unresolved risk.

## 12. Data, event and API contracts

Proposed core records: Tenant, TargetManifest, CapabilityReceipt, ScopeGrant, Persona, SessionHandle (secret stored elsewhere), Investigation, Job, Task, ToolCallReceipt, Observation, EvidenceArtifact, BehaviorGraphVersion, Hypothesis, Experiment, CandidateVersion, EvaluationSuite, EvaluationResult, CostLedger, Approval, DeliveryManifest. Every persisted record tenant-bound and versioned; immutable evidence content addressed; redaction and retention metadata; private artifact ACL. Secrets stored separately using envelope encryption and rotation/revocation.

Illustrative control API: POST /investigations (scope and target, idempotency key); POST /:id/authorize; POST /:id/session/takeover; POST /:id/run; GET /:id/events (resume cursor); POST /:id/pause|resume|cancel; GET /:id/evidence; GET /:id/candidates; POST /:id/evaluate; GET /:id/delivery; DELETE /:id/session. Names proposed, not existing route claims. Auth and tenant check every request; immutable scope revision and leases; separate sensitive approval endpoint. Event types include scope.accepted, auth.required, observation.recorded, hypothesis.updated, experiment.completed, candidate.built, evaluation.completed, budget.exhausted, job.cancelled. Event payloads contain artifact refs not credentials. Exactly-once external side effects cannot be assumed; durable intent, idempotency and reconciliation required.

## 13. Security, legal and trust gates

Threat model: prompt injection in target UI; data/secret leakage; SSRF/DNS rebinding; hostile downloads and generated code; cross-tenant session theft; unsafe actions; supply-chain compromise; evaluator contamination; unexpected cost; unauthorized duplication. Controls: policy outside model, explicit rights and license review, allowlisted test endpoints and operation classes, no reference source ingestion, scoped disposable accounts, redaction and human takeover, separate trust zones, vetted dependencies, artifact integrity, test-only data, least privilege, approval for write/destructive/external actions, deny egress, stop/revoke/delete. Verify controls with negative tests. For proprietary content or trade dress, independently created or licensed assets and legal review before distribution. Clinical, financial, safety-critical and physical actuation outputs are not independently validated by ordinary software conformance; stop or refer to specialist.

## 14. Repository migration and implementation gates

Preserve existing releases, tests, original evidence and historical docs. Keep `generic/` as HTTP adapter/tool, `browser_compare.py` as comparator, `generic/session.py` and `vault.py` as local prototypes, `hypotheses.py`, `planner.py`, `evidence.py`, `verifier.py`, `budgets.py`, `providers.py`, `repair_loop.py` as reusable contracts; audit before generalizing. `backend/sandbox.py` is ledger-specific, not a general secure runtime; `orchestration/` has registered-target constraints; extend contracts, do not rename-only. Proposed future package boundaries: core/contracts, policy, access, adapters/{web,http,cli,desktop,mobile}, observe, knowledge, experiment, agents, execution/providers, build, verify, repair, delivery, control. Keep current CLI compatibility.

G0: truthful docs, capability inventory and acceptance contracts. G1: policy/adapter conformance + local isolated runtime + credential/tenant negative tests. G2: general investigation loop with owned unfamiliar CLI target, no source, fresh independent tests. G3: authenticated multi-page owned web target, roles, persistent state, UI/API experiments, independent full-stack candidate, private preview. G4: second unrelated target with no target-specific engine patch; compare coverage/cost, preserve failure. G5: provider-neutral Cloudflare pilot, exact permissions/spend/egress/cleanup/recovery receipts. G6: invite-only beta with authorized targets, cost/retention controls and incident response. G7: native/mobile/other classes only after per-adapter evidence. Gates are sequential acceptance dependencies, not promised dates. In each gate run known positive, intentionally wrong candidate, unsupported target, interruption and negative scope controls; use actual evidence before promotion.

## 15. Product acceptance and economics

North-star metric: withheld behavioral conformance at declared scope and budget. Supplement with determinate rate, coverage, unknown count, reproducible builds, user intervention count, time-to-first-preview, time-to-delivery, cost per accepted run, successful recovery, scope/secret violations (zero tolerated), cleanup receipts. Never optimize a percentage by dropping hard cases. Public benchmarks should pin target versions and independently hold out cases. Measure at least two unfamiliar targets, compare prompt-only baseline vs active exploration and first candidate vs repaired candidate. Record negative results.

Budget = browser seconds + sandbox CPU/memory duration + storage/egress + inference input/output + verification repeats; cap each and total before starting. Estimate worst-case retries, stop if remaining budget insufficient. Local development first; paid integration only with explicit authorization and current pricing, no automatic credit purchase. Private preview with synthetic data before optional deployment; delivery is code plus scoped evidence, not unconditional readiness.

## 16. References and decision register

Official documentation reviewed 10 December 2026; integrations and prices must be rechecked before implementation:
- [Cloudflare Computer preview](https://developers.cloudflare.com/changelog/post/2026-08-03-cloudflare-computer/)
- [Agents harnesses](https://developers.cloudflare.com/agents/harnesses/), [Think](https://developers.cloudflare.com/agents/harnesses/think/), [Browser tool](https://developers.cloudflare.com/agents/tools/browser/)
- [Browser human takeover](https://developers.cloudflare.com/changelog/post/2026-04-15-br-observability/), [pricing](https://developers.cloudflare.com/browser-run/pricing/), [Sandbox](https://developers.cloudflare.com/sandbox/), [container pricing](https://developers.cloudflare.com/containers/platform/pricing/)
- [Playwright authentication](https://playwright.dev/docs/auth), [browser isolation](https://playwright.dev/docs/browser-contexts)
- [Appium drivers](https://appium.io/docs/en/3.5/ecosystem/drivers/), [Windows UI Automation](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-uiautomationoverview)
- [Original Master PRD](MASTER_PRD.md), [existing scope and inference](GENERIC_ENGINE.md), [MCP](MCP_INTEGRATION.md), [release gates](RELEASE_GATES.md), [Security](../SECURITY.md).

Decisions: preserve independent black-box methodology; demos are regression evidence; no fixed framework or provider defines capability; local-first; verifier outside builder; truthfully mark scope. Open: harness benchmark, actual provider/account capabilities and budgets, adapter conformance, target reset/oracle, legal review, native test hosts, long-term hosted tenancy. This document changes direction and documentation only. No infrastructure provisioning or new implementation acceptance.
