# Security policy

## Authorized use only

Second Source probes software behavior over HTTP. Use it **only** against
systems you own or are explicitly authorized to test. By default the
generic engine accepts loopback targets only; probing a remote target
requires an explicit opt-in plus a recorded authorization statement.
There is no supported use against third-party systems without permission.

## Reporting a vulnerability

Please report security issues privately via GitHub Security Advisories
("Report a vulnerability" on the repository's Security tab). Do not open
a public issue for a vulnerability, and do not include real API keys,
tokens, or target data in any report.

We aim to acknowledge reports within 7 days. This is an indie research
project; patches land on `main` with a regression test where feasible.

## Built-in controls (generic engine)

- Loopback-only by default; targets classified by resolved IP.
  Link-local/metadata addresses are always refused; private/LAN
  remotes need an explicitly-worded authorization statement, and
  HTTP/MCP remote probing needs the operator env
  `SECOND_SOURCE_ALLOW_REMOTE=1` (callers cannot self-authorize).
- Redirects are never followed; encoded path tricks fail closed;
  request budgets bound every run.
- Exports refuse to overwrite existing files unless explicitly forced.
- The loopback engine API validates the `Host` header (DNS-rebinding
  defense) and enforces `SECOND_SOURCE_ENGINE_TOKEN` as a Bearer token
  when the operator sets it. Without a token, any local process can
  drive the engine — set one on shared machines.
- Credential-shaped response/request fields are redacted before
  evidence is stored or sent to a model. Investigation artifacts under
  `~/.second-source/` may still contain target response data; treat
  them as sensitive as the target itself.

## Secrets

- Model provider keys are read from environment variables only
  (`MODEL_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`,
  `GEMINI_API_KEY`). They are sent solely to the chosen provider,
  never logged, persisted, or placed in specs/reports.
- Target auth headers are referenced by environment-variable *name*
  (`--auth-env`), never by value, in scopes and evidence artifacts.
- `.env*` files (except `.env.example`) are gitignored. If you ever
  commit a key by mistake, rotate it immediately; removing the commit
  is not enough.

## Scope notes for researchers

Highest-value areas: scope-guard bypasses (path/method/host checks),
request-budget escapes, leakage of held-out cases into model context,
unsafe behavior in emitted projects, and MCP tool boundary violations.
Held-out verification data must never reach inference or model prompts;
a counterexample is a security bug, not a tuning issue.
