# v0.1.0 release package — prepared, not executed

**Status: PREPARED. Nothing in this file has been run.**
No `git add` / `commit` / `push` / `tag`, no test suite, and no publish
command was executed while preparing it. Every command below is a draft
for the releaser to review and run manually.

## 0. Measured state this package is built from

Facts below were read directly from this checkout (read-only `git status`,
`git diff --stat`, `git ls-files --others`, and file reads). Anything not
observed here is labelled as such.

| Item | Observed value |
|:--|:--|
| Branch | `feat/real-app-v1` |
| HEAD (latest commit) | `65db67f Merge origin/main (PR #80 landing/architecture) into always-AI branch` |
| Repository URL (from `pyproject.toml`) | `https://github.com/Ankit6149/second-source` |
| Package version (`pyproject.toml` + `src/second_source/__init__.py`) | `0.1.0` (both agree) |
| Tracked changes | 15 files: 14 modified, 1 deleted — `859 insertions(+), 193 deletions(-)` |
| Untracked files | 27 files (not counted in the diff stat above) |
| Total paths to place in commits | 42 (15 tracked + 27 untracked) |
| CHANGELOG release entry | `## [0.1.0] - 2026-11-29` in `CHANGELOG.md` |
| Tests run during this preparation | **None.** No fresh pass/fail claim is made anywhere below. |

Line-ending note: Git warns `LF will be replaced by CRLF` for several
modified files on this Windows checkout. Confirm the committed blobs use
the repo's intended line endings before tagging.

> This file itself (`docs/RELEASE_v0.1.0.md`) becomes a 43rd untracked
> path once written. Either include it in the `docs:` commit below or
> leave it untracked — decide explicitly; do not let it slip in unnoticed.

---

## 1. Grouped commit plan

Five commits, in this order. File lists are exact paths from
`git status --short` / `git ls-files --others --exclude-standard`.
Stage each group with explicit paths (`git add -- <paths>`), never
`git add -A`, so a mis-grouped file is visible in `git status` before
committing.

**Ordering caveat (read first):** `pyproject.toml` declares the
`second-source` console script (`second_source.cli:main`), but `cli.py`
lands in Commit 2. Commits are therefore not individually installable
until Commit 2 exists. That is fine for a single PR reviewed as a whole;
if bisectable history matters, squash Commits 1+2 into one `feat:` commit.

### Commit 1 — generic engine

```text
feat(engine): add generic reconstructor with held-out verification

Add src/second_source/generic/: OpenAPI discovery, probe-wave
experiments, NON_AI spec inference with evidence-linked hypotheses and
recorded unknowns, held-out differential verification, and a runnable
FastAPI project emitter. Add the bundled demo API, optional BYOK
providers, and engine tests. Bump __version__ to 0.1.0.

Scores cover only their measured cases, references, and spec digests;
no full-equivalence claim is made.
```

Files (15):

- `src/second_source/generic/__init__.py` (new)
- `src/second_source/generic/candidate.py` (new)
- `src/second_source/generic/client.py` (new)
- `src/second_source/generic/emit.py` (new)
- `src/second_source/generic/http_api.py` (new)
- `src/second_source/generic/infer.py` (new)
- `src/second_source/generic/normalize.py` (new)
- `src/second_source/generic/plan.py` (new)
- `src/second_source/generic/scope.py` (new)
- `src/second_source/generic/service.py` (new)
- `src/second_source/generic/verify.py` (new)
- `src/second_source/demo_api.py` (new)
- `src/second_source/providers.py` (new)
- `tests/test_generic_engine.py` (new)
- `src/second_source/__init__.py` (modified — version `0.1.0`)

### Commit 2 — CLI + MCP

```text
feat(cli,mcp): add second-source CLI and expand MCP server to 12 tools

Add the second-source CLI (demo, investigate, list, show, export,
providers, serve, mcp). Extend the stdio MCP server from the 4 legacy
evidence tools to 12 tools by adding the generic-engine investigation
tools and the reconstruct_an_api prompt. Wire the console script,
version, and dependencies in pyproject.toml.
```

Files (3):

- `src/second_source/cli.py` (new)
- `src/second_source/mcp_server.py` (modified)
- `pyproject.toml` (modified — name/version/script/deps; lands here, see caveat)

### Commit 3 — product + web

```text
feat(product,web): wire workspace and site to the generic engine

Update the product workspace engine and UI, its engine and DOM tests,
and the static web pages/styles for the real-app flow.
```

Files (6, all modified):

- `product/dom/workspace.test.mjs`
- `product/src/engine.ts`
- `product/src/main.ts`
- `product/tests/engine.test.ts`
- `web/index.html`
- `web/release.css`

### Commit 4 — docs

```text
docs: document the generic engine, MCP flow, and 0.1.0 changelog

Add CHANGELOG with the 0.1.0 entry, GENERIC_ENGINE and
REPOSITORY_LAYOUT docs, CONTRIBUTING and SECURITY. Rewrite the README
around the 60-second quickstart and expand the MCP integration guide.
Legacy pinned-target scores keep their original provenance and are not
presented as generic-engine results.
```

Files (7):

- `CHANGELOG.md` (new)
- `CONTRIBUTING.md` (new)
- `SECURITY.md` (new — if preferred, move to Commit 5 as repo policy)
- `docs/GENERIC_ENGINE.md` (new)
- `docs/REPOSITORY_LAYOUT.md` (new)
- `README.md` (modified)
- `docs/MCP_INTEGRATION.md` (modified)
- `docs/RELEASE_v0.1.0.md` (this file — include only by explicit choice, §0)

### Commit 5 — repo hygiene + CI

```text
chore(repo,ci): add contribution templates, dependabot, and CI updates

Update the test and frontend workflows and .gitignore; remove the
obsolete .workflow-build.js; add .editorconfig, CODEOWNERS, issue and
PR templates, and dependabot config.
```

Files (11):

- `.github/workflows/frontend.yml` (modified)
- `.github/workflows/test.yml` (modified)
- `.gitignore` (modified)
- `.workflow-build.js` (**deleted** — confirm this deletion is intentional before staging)
- `.editorconfig` (new)
- `.github/CODEOWNERS` (new — confirm owner handles inside are correct)
- `.github/ISSUE_TEMPLATE/bug_report.yml` (new)
- `.github/ISSUE_TEMPLATE/config.yml` (new)
- `.github/ISSUE_TEMPLATE/feature_request.yml` (new)
- `.github/PULL_REQUEST_TEMPLATE.md` (new)
- `.github/dependabot.yml` (new)

### Coverage cross-check

15 (engine) + 3 (cli/mcp) + 6 (product/web) + 7 (docs) + 11 (chore)
= **42**, matching the observed 15 tracked + 27 untracked paths.
After staging each group, `git status --short` must show only the
groups not yet committed; after Commit 5 it must be clean (except this
file, if excluded). If it is not clean, stop — a file was missed or
double-counted.

### Pre-commit gates (run before Commit 1; not run in this preparation)

- [ ] Full Python suite green on the exact tree being committed —
      including `tests/test_generic_engine.py`. Record the command,
      pass/fail counts, and commit SHA in the PR body (§2). **Do not
      copy a pass claim from the CHANGELOG into the PR as fresh evidence.**
- [ ] Product tests (`product/tests/engine.test.ts`,
      `product/dom/workspace.test.mjs`) green via their existing runner.
- [ ] `second-source demo` run by hand once from a clean environment;
      keep its report path/score for the PR body.
- [ ] `.workflow-build.js` deletion and `CODEOWNERS` handles confirmed.
- [ ] No secrets in the 42 paths (keys are env-var names only, per README/SECURITY).

---

## 2. Pull request draft

**Suggested title:**

```text
feat: v0.1.0 real-app release — generic API reconstructor, CLI, and 12-tool MCP server
```

**Create command (draft — do not run until §1 commits exist and CI is green):**

```bash
gh pr create --base main --head feat/real-app-v1 --title "feat: v0.1.0 real-app release — generic API reconstructor, CLI, and 12-tool MCP server" --body-file PR_BODY.md
```

Save the body below as `PR_BODY.md` outside the repo (or delete it
before the final push) so it does not become a 44th committed file.
Fill every `<FILL: …>` placeholder from a fresh run before creating
the PR; do not submit with placeholders or copied pass claims.

### PR body

~~~markdown
## What

The first real-app release (0.1.0). Second Source now reconstructs any
authorized local HTTP API that exposes `/openapi.json`, end-to-end,
instead of only investigating pinned research targets:

- **Generic reconstructor** (`src/second_source/generic/`): OpenAPI
  route discovery, CRUD/standalone grouping, deterministic probe-wave
  experiments, and a NON_AI behavioral spec where every rule cites its
  probe evidence and unproven behavior is recorded under `unknowns`.
  OpenAPI declarations are hypotheses; observed behavior wins.
- **Held-out differential verification**: fresh scenarios never shown
  to inference run against the live reference and the candidate.
  Verdicts: `match_on_measured_cases` / `partial_match` /
  `cannot_verify`, with spec SHA-256 and full mismatch records.
- **Runnable project emitter**: standalone FastAPI project whose
  `app.py` embeds the exact candidate interpreter the verifier
  measured, so the shipped app cannot drift from measured behavior.
- **CLI** (`second-source demo|investigate|list|show|export|providers|serve|mcp`)
  and the bundled no-key Notes API demo.
- **MCP server expanded to 12 tools** (4 legacy evidence tools + 8
  generic-engine tools) with a `reconstruct_an_api` prompt.
- **Optional BYOK model patch** (off by default): a model may propose
  allowlisted spec edits from public probe evidence only; kept solely
  on measured held-out improvement. The default engine needs no key.
- **Fail-closed scope guard**: loopback-only by default; non-loopback
  needs explicit opt-in plus a recorded authorization statement; cloud
  metadata endpoints always refused.
- Product/web wiring, docs (GENERIC_ENGINE, MCP guide, CHANGELOG),
  repo templates, dependabot, and CI updates.

Five commits: `feat(engine)`, `feat(cli,mcp)`, `feat(product,web)`,
`docs`, `chore(repo,ci)` — see `docs/RELEASE_v0.1.0.md`.

## Why

The project previously proved its evidence-first method only on pinned
presets through a legacy script. This release makes the same loop —
probe → infer → verify on held-out cases → emit runnable code —
usable on a user's own authorized local API, from the CLI, the web
workspace, or a coding agent over MCP.

## Evidence

Fill from fresh runs on this exact head before merging:

- Python tests: `<FILL: command, e.g. python -m pytest>` →
  `<FILL: N passed / M failed>` at `<FILL: head SHA>`.
- Product tests: `<FILL: command>` → `<FILL: result>`.
- Demo smoke: `second-source demo` → `<FILL: verdict + score +
  report path>`. (The CHANGELOG states the demo reconstruction fully
  matches held-out cases in `tests/test_generic_engine.py`; treat that
  as a claim to re-verify here, not as this PR's evidence.)
- CI: `<FILL: links to green test.yml + frontend.yml runs on head>`.

Provenance kept separate, unchanged by this PR: the legacy pinned
results (Vikunja 19/19, File Browser 7/7, Gitea 6/6 public,
PocketBase 9/9 baseline via `scripts/investigation_engine.py`) and the
historical Muse Spark 14/25 report are **legacy-engine measurements
on bounded scopes**, not generic-engine scores. No score in this PR
claims full behavioral equivalence.

## Limitations

- CRUD-shaped APIs work best; standalone routes are low-confidence
  replay from a single observation.
- Auth is a static header value from an env var only (no login/OAuth
  flows); no pagination inference yet; emitted projects are in-memory.
- Arbitrary-website cloning and full-equivalence guarantees remain
  explicitly out of scope.
- Commits 1–2 are not individually installable (`pyproject.toml` lands
  with the CLI in Commit 2); review the branch as a whole.

## Checklist

- [ ] Tests above actually run on this head; results filled in
- [ ] `.workflow-build.js` deletion intentional
- [ ] No secrets committed (env-var names only)
- [ ] CHANGELOG 0.1.0 entry matches what shipped
~~~

---

## 3. GitHub release notes draft

Tag: `v0.1.0` (draft command: `gh release create v0.1.0 --title "Second Source 0.1.0 — real-app release" --notes-file RELEASE_NOTES.md`).
Text below is condensed strictly from the `## [0.1.0] - 2026-11-29`
entry in `CHANGELOG.md` — no new capability or score is introduced.
Update the date if the actual tag date differs, and update the install
line to the tag (and to the PyPI name if §4 Option A is taken).

~~~markdown
# Second Source 0.1.0 — real-app release

Rebuild the behavior of an authorized API. Prove the match on held-out
cases. This is the first real-app release: Second Source now
reconstructs any authorized local HTTP API end-to-end and ships it as
a runnable project, instead of only investigating pinned research
targets.

## Install

    pip install git+https://github.com/Ankit6149/second-source@v0.1.0
    second-source demo

The demo reconstructs a bundled Notes API end-to-end — no key, no
external service. Then reconstruct your own authorized local API
(it must expose `/openapi.json`):

    second-source investigate http://127.0.0.1:8000 --out ./reconstructed

## Added

- **Generic reconstructor**: discovers routes from `/openapi.json`,
  groups CRUD collections and standalone routes, runs a deterministic
  probe-wave experiment set, and compiles a NON_AI behavioral spec
  where every rule cites probe evidence and everything unproven is
  recorded under `unknowns`. Observed behavior wins over OpenAPI
  declarations on conflict.
- **Held-out differential verification**: fresh held-out scenarios run
  against the live reference and the candidate; reports include score,
  verdict (`match_on_measured_cases` / `partial_match` /
  `cannot_verify`), mismatches, spec SHA-256, and request counts.
- **Runnable project emitter**: standalone FastAPI project embedding
  the exact interpreter the verifier measured.
- **CLI**: `demo`, `investigate`, `list`, `show`, `export`,
  `providers`, `serve`, `mcp`.
- **Bundled demo**: Notes API quirks (title trimming, case-insensitive
  unique titles → 409, `priority` default 3 in 1..5, unknown-field
  rejection) are inferred from probes.
- **MCP server (stdio, 12 tools)**: 4 legacy evidence tools plus 8
  generic-engine tools and a `reconstruct_an_api` prompt.
- **Optional BYOK model patch** (off by default; muse / openai /
  anthropic / gemini / ollama via env keys): allowlisted spec edits
  from public probe evidence only, kept solely on measured held-out
  improvement. The default engine needs no key.
- **Fail-closed scope guard**: loopback-only by default; non-loopback
  requires explicit opt-in plus a recorded authorization statement;
  cloud metadata endpoints always refused.

## Kept (legacy, unchanged provenance)

Pinned preset results from the legacy local engine
(`scripts/investigation_engine.py`): Vikunja 19/19, File Browser 7/7,
Gitea 6/6 public, PocketBase 9/9 baseline. These are measured results
of that engine on those bounded scopes — not generic-engine scores.

## Known limitations

CRUD-shaped APIs work best; standalone routes are low-confidence
replay. Auth is a static env-var header only (no login/OAuth); no
pagination inference yet; emitted projects are in-memory. A score
covers only its measured cases, reference, and spec digest — it is
not a claim of full equivalence. Full changelog: CHANGELOG.md.
~~~

---

## 4. PyPI decision brief

### Premise and its limits

Premise supplied with this task: the PyPI distribution name
`second-source` is already taken by another project, and
`second-source-reconstructor` was verified free. **Neither fact was
re-checked during this preparation** (no network lookup was run).
PyPI names can be claimed at any time, so re-verify both immediately
before any upload:

```bash
curl -s -o /dev/null -w "%{http_code}\n" https://pypi.org/pypi/second-source/json
curl -s -o /dev/null -w "%{http_code}\n" https://pypi.org/pypi/second-source-reconstructor/json
# 200 = name exists/taken · 404 = name currently free
```

Observed locally: `pyproject.toml` currently declares
`name = "second-source"`, `version = "0.1.0"`, console script
`second-source = "second_source.cli:main"`, extras `mcp` / `cloud` /
`dev`. The import package is `second_source` — a distribution rename
does **not** require renaming the import package or the CLI command.

### Option A (recommended): publish as `second-source-reconstructor`

Publish the distribution under the free name; keep the GitHub repo,
import package (`second_source`), and CLI command (`second-source`)
unchanged. Reserve the name soon after deciding — "verified free"
expires the moment anyone else uploads.

Exact changes required (none made yet; all are for the releaser):

1. `pyproject.toml` — one line only:
   - `name = "second-source"` → `name = "second-source-reconstructor"`
   - No change to `[project.scripts]` (`second-source` command stays),
     `[tool.setuptools.packages.find]`, or `version` (`0.1.0` already
     matches `src/second_source/__init__.py`).
2. `README.md` install snippets (currently branch-pinned Git installs):
   - Quickstart (`pip install git+https://github.com/Ankit6149/second-source@feat/real-app-v1`)
     → primary: `pip install second-source-reconstructor`;
     keep the Git form as fallback pinned to `@v0.1.0`.
   - MCP snippet (`pip install "second-source[mcp] @ git+…@feat/real-app-v1"`)
     → `pip install "second-source-reconstructor[mcp]"`.
   - §3 release-notes install line updated the same way.
3. Sweep for other distribution-name references before upload — this
   preparation read only `pyproject.toml` and the README top, so the
   list below is a search to run, not a confirmed inventory:
   `second-source[`, `pip install second-source`, `second-source @`
   across `README.md`, `docs/` (including `docs/MCP_INTEGRATION.md`),
   `CONTRIBUTING.md`, and `web/` / `product/`. Do **not** rename:
   the GitHub repo URL, the `second-source` CLI command, the MCP server
   config key (`"second-source"`), `~/.second-source/` paths, or the
   `SECOND_SOURCE_*` env vars — none of those are the PyPI name.
4. `CHANGELOG.md` — no change needed for the rename itself (its links
   point at the GitHub repo/tags, which do not move). Optionally note
   the distribution name in the 0.1.0 entry.
5. Upload path (draft commands, run only after the tag exists):
   build sdist+wheel (`python -m build`), `twine check dist/*`,
   upload to TestPyPI first and install-test from there, then PyPI.
   Prefer Trusted Publishing (OIDC) from the release workflow; if a
   token is used, scope it to this single project. Never commit tokens.

Risk: users must learn two names (repo/CLI `second-source` vs PyPI
`second-source-reconstructor`). Mitigate with the README quickstart
being the single copied command. No code breakage: imports and the
console script are unaffected by a distribution rename.

### Option B: stay GitHub-install only

Keep `name = "second-source"` in `pyproject.toml` (harmless for direct
URL installs; it only blocks PyPI upload under that name) and ship
v0.1.0 as a Git tag + GitHub Release only.

Required changes: README/release-notes install lines pinned to the tag
(`pip install git+https://github.com/Ankit6149/second-source@v0.1.0`,
`pip install "second-source[mcp] @ git+https://github.com/Ankit6149/second-source@v0.1.0"`)
instead of `@feat/real-app-v1`. Nothing else.

Cost: no `pip install <name>` discoverability, no PyPI presence, and
the free `second-source-reconstructor` name may be taken by someone
else meanwhile. Benefit: zero rename churn for this release.

### Recommendation

Take **Option A** if PyPI presence matters for v0.1.0; otherwise ship
Option B now and do the rename as a fast-follow — but decide quickly,
because the free-name premise decays. Either way, the tag-pinned
GitHub install must work standalone (§5 verification covers it).
Do not attempt to upload as `second-source`: on the stated premise it
would publish into another project's namespace or fail outright.

---

## 5. Launch checklist

All items are to-dos for the releaser. None were performed here.

### 5.1 Social preview PNG from `assets/readme-hero.svg`

The README hero (`assets/readme-hero.svg`, referenced at `README.md:3`)
is the source art. GitHub social preview expects a PNG/JPG/GIF of at
least 640×320 px (1280×640 px recommended). Render at 1280×640 with
whichever tool is installed; check by eye that hero text stays legible
and uncropped before uploading (Settings → General → Social preview):

```bash
# Option 1: rsvg-convert (librsvg)
rsvg-convert -w 1280 -h 640 assets/readme-hero.svg -o assets/social-preview.png

# Option 2: Inkscape
inkscape assets/readme-hero.svg --export-type=png --export-width=1280 --export-height=640 --export-filename=assets/social-preview.png

# Option 3: cairosvg (pip install cairosvg)
cairosvg assets/readme-hero.svg -o assets/social-preview.png --output-width 1280 --output-height 640
```

If the SVG's aspect ratio differs from 2:1, pad onto a 1280×640 canvas
instead of stretching. Decide whether `assets/social-preview.png` is
committed (useful for reuse) or only uploaded; either way it is a new
path not in the §1 plan — add it to the `docs:` commit or a follow-up.

### 5.2 Demo recording (asciinema, convertible to GIF)

Record only the no-key, no-external-service flow that the README
quickstart actually promises. No API keys, no non-loopback targets.

```bash
# 0. Clean-room setup (record inside this shell)
python -m venv .venv-demo && . .venv-demo/bin/activate   # Windows: .venv-demo\Scripts\activate
pip install git+https://github.com/Ankit6149/second-source@v0.1.0
# (or, with §4 Option A: pip install second-source-reconstructor)

# 1. Start recording
asciinema rec second-source-v0.1.0.cast --title "Second Source 0.1.0 — demo"

# 2. The 60-second demo: bundled Notes API, end-to-end
second-source demo
second-source list

# 3. Show the emitted project runs (second terminal / after demo exits)
cd <printed-demo-output-dir>        # use the exact path the demo prints
pip install -r requirements.txt
uvicorn app:app --port 8001         # Ctrl+C after the curl checks below

# 4. From another shell: one success + the inferred 409 quirk
curl -s -X POST http://127.0.0.1:8001/notes -H "Content-Type: application/json" -d '{"title":"  First note  "}'
curl -s -X POST http://127.0.0.1:8001/notes -H "Content-Type: application/json" -d '{"title":"first note"}'
curl -s http://127.0.0.1:8001/notes

# 5. Stop recording (Ctrl+D / exit), then optionally convert to GIF
agg second-source-v0.1.0.cast second-source-v0.1.0.gif   # asciinema's agg converter
```

Script notes: step 4's paths/payloads must be re-checked against the
emitted project's actual routes at record time — this outline asserts
only the demo quirks stated in the CHANGELOG (trimming, case-insensitive
unique titles → 409). Keep the on-screen verdict wording exactly as the
tool prints it; do not caption it as full equivalence. Embed the cast
or GIF in the README/release page only after watching it end-to-end.

### 5.3 Issues #2 and #25 — disposition options

What this checkout shows (file reads only; **current open/closed state
was not fetched from GitHub in this preparation** — check live before
acting):

- **#2** is referenced as the historical owner backend/coordination
  directive (e.g. `docs/COORDINATION_CHARTER.md`,
  `docs/G3_DELIVERY_BOARD.md`, `supabase/README.md`).
- **#25** is referenced as the current status/scorecard pointer
  (e.g. `docs/G3_DELIVERY_BOARD.md`,
  `docs/HACKATHON_SUBMISSION_RUNBOOK.md`, and in-product links in
  `product/src/main.ts`).

Options (pick per issue; none executed here):

| Option | When it fits | Action sketch |
|:--|:--|:--|
| Close with v0.1.0 pointer | Issue's purpose is fulfilled/superseded | Comment linking the v0.1.0 release + this file, then close. Likely fit for #2 (historical directive). |
| Keep open, pin a v0.1.0 status comment | Issue is a living status thread | Comment with release link, what changed, what stays open. Likely fit for #25 (in-product links target it — closing is fine too, links still resolve, but keep the comment thread coherent). |
| Supersede with a new tracking issue | Thread is too long/stale to follow | Open `v0.1.0 post-release tracking`, link both ways, close the old one pointing forward. |

Whatever is chosen, update any doc that calls #25 "current" if it stops
being current, in the same follow-up change.

### 5.4 Post-release verification (run after tag + release exist)

Run from a machine/directory that is **not** this checkout, so imports
cannot leak from the working tree:

```bash
# Tag + release exist and point at the reviewed head
gh release view v0.1.0
git ls-remote https://github.com/Ankit6149/second-source refs/tags/v0.1.0

# Clean-room install from the tag (works under both §4 options)
python -m venv .venv-verify && . .venv-verify/bin/activate
pip install git+https://github.com/Ankit6149/second-source@v0.1.0
second-source --help
second-source demo
second-source providers

# MCP extra installs and the server starts over stdio
pip install "second-source[mcp] @ git+https://github.com/Ankit6149/second-source@v0.1.0"
second-source mcp   # expect it to wait on stdin; Ctrl+C to stop

# CI green on the tagged commit
gh run list --branch main --limit 5
```

With §4 Option A, repeat the clean-room block with
`pip install second-source-reconstructor==0.1.0` and
`pip install "second-source-reconstructor[mcp]==0.1.0"`, and confirm
the PyPI project page renders the README and links back to the repo.

Record outcomes (commands, versions, demo verdict) on issue #25 or its
successor (§5.3). A failure in any line above blocks announcing the
release — fix forward with a patch tag; never move the `v0.1.0` tag.

### 5.5 Announce (last, only after 5.4 passes)

- [ ] README on `main` shows tag/PyPI install lines (not `@feat/real-app-v1`)
- [ ] Social preview uploaded (§5.1); demo recording linked (§5.2)
- [ ] #2 / #25 disposition applied (§5.3)
- [ ] Announcement copy reuses §3 wording — measured-scope language intact





