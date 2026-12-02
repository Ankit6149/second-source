/**
 * Local investigation engine client.
 *
 * The engine is a separate local operator service
 * (scripts/investigation_engine.py, 127.0.0.1:8765) that runs the
 * deterministic NON_AI pipeline by default. An explicitly authorized
 * muse-repair run can make ONE bounded real Meta call and accept a
 * model edit only if a fresh PUBLIC replay improves conformance.
 * This is local-only; it is not the hosted control plane. No held-out
 * tests are sent to the model or evaluated by the local workbench.
 */
const DEFAULT_ENGINE_BASE = 'http://127.0.0.1:8765';
export const ENGINE_BASE = DEFAULT_ENGINE_BASE;

/** Dev-only override: ?engine=http://127.0.0.1:PORT (loopback, validated). */
export function resolveEngineBase(search: string): string {
  const raw = new URLSearchParams(search).get('engine') || '';
  return /^http:\/\/127\.0\.0\.1:\d{1,5}$/.test(raw) ? raw : DEFAULT_ENGINE_BASE;
}

/** Hosted engine URL from build env (public value, never a key). */
export function resolveEngineEnv(value: string): string | null {
  const env = value.replace(/\/$/, '');
  if (/^https:\/\/[A-Za-z0-9.-]+(:\d{1,5})?$/.test(env)) return env;
  if (/^http:\/\/127\.0\.0\.1:\d{1,5}$/.test(env)) return env;
  return null;
}

function engineBase(): string {
  let search = '';
  try { search = typeof globalThis.location === 'undefined' ? '' : globalThis.location.search; } catch { search = ''; }
  const param = resolveEngineBase(search);
  if (param !== DEFAULT_ENGINE_BASE) return param;
  try {
    const fromEnv = resolveEngineEnv(import.meta.env?.VITE_ENGINE_URL || '');
    if (fromEnv) return fromEnv;
  } catch { /* fall through to loopback default */ }
  return DEFAULT_ENGINE_BASE;
}
export interface EngineHealth {
  ok: boolean;
  model_calls: boolean;
  muse_repair_targets: string[];
  vision: { regions: string; regions_endpoint_host: string | null; motion_physics: string };
  spend: { used_usd: number; cap_usd: number };
  status?: string;
  version?: string;
  engine?: string;
  providers?: string[];
}

export async function getEngineHealth(): Promise<EngineHealth | null> {
  try {
    const resp = await engineFetch('/engine/v1/health');
    if (!resp.ok) return null;
    const body = await resp.json() as EngineHealth;
    if (body.ok !== true) return null;
    return {
      ok: true,
      model_calls: body.model_calls === true,
      muse_repair_targets: Array.isArray(body.muse_repair_targets) ? body.muse_repair_targets.filter(x => typeof x === 'string') : [],
      vision: body.vision && typeof body.vision === 'object' ? body.vision : { regions: 'unconfigured', regions_endpoint_host: null, motion_physics: 'local-non-ai' },
      spend: body.spend && typeof body.spend.used_usd === 'number' && typeof body.spend.cap_usd === 'number' ? body.spend : { used_usd: 0, cap_usd: 15 },
      status: typeof body.status === 'string' ? body.status : undefined,
      version: typeof body.version === 'string' ? body.version : undefined,
      engine: typeof body.engine === 'string' ? body.engine : undefined,
      providers: Array.isArray(body.providers) ? body.providers.filter(x => typeof x === 'string') : undefined,
    };
  } catch {
    return null;
  }
}

export interface EngineEvent {
  ts: string;
  kind: string;
  state?: string;
  phase?: string;
  name?: string;
  method?: string;
  path?: string;
  status?: number;
  actor?: string;
  command?: string;
  step?: string | null;
}

export interface EngineInvestigation {
  id: string;
  target: string;
  status: 'running' | 'completed' | 'failed' | 'cancelled';
  stage: string;
  provenance: string;
  state?: string;
  pending_step?: { name: string; method: string; path: string; actor?: string } | null;
  base_url?: string | null;
  name?: string;
  origin?: string;
  scope?: { name?: string; base_url?: string; allowed_paths?: string[] };
  hypotheses?: string[];
  unknowns?: string[];
  verification?: { verdict?: string; passed?: number; failed?: number; indeterminate?: number; total?: number; score?: string };
  observations?: { count: number; sha256?: string };
  compiled?: { routes: string[]; provenance: string; label: string };
  public_conformance?: { passed: number; total: number; divergences: string[] };
  held_out?: { status: string; reason: string };
  model?: {
    called: boolean; mode?: string; reason?: string; outcome?: string;
    accepted?: boolean; failure_class?: string; target_route?: string[];
    receipt?: { response_id?: string; input_tokens?: number; output_tokens?: number; estimated_cost_usd?: number };
    baseline?: { passed: number; total: number };
    gate_baseline?: { passed: number; total: number };
    gate_attempted?: { passed: number; total: number };
  };
  error?: string;
}

async function engineFetch(path: string, init: RequestInit = {}, timeoutMs = 3000): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(engineBase() + path, { ...init, signal: controller.signal, cache: 'no-store' });
  } finally {
    clearTimeout(timer);
  }
}

export async function checkEngine(): Promise<boolean> {
  try {
    const resp = await engineFetch('/engine/v1/health');
    if (!resp.ok) return false;
    const body = await resp.json() as EngineHealth;
    return body.ok === true;
  } catch {
    return false;
  }
}

export async function createEngineInvestigation(target = 'vikunja-v1', modelMode: 'none' | 'muse-repair' = 'none'): Promise<EngineInvestigation> {
  const resp = await engineFetch('/engine/v1/investigations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ target, model_mode: modelMode }),
  }, 10000);
  if (!resp.ok) {
    let reason = '';
    try { reason = (await resp.json() as { detail?: string }).detail || ''; }
    catch { /* preserve status on malformed responses */ }
    throw new Error(`Local engine refused the request (${resp.status})${reason ? ': ' + reason : ''}`);
  }
  return await resp.json() as EngineInvestigation;
}

const ENGINE_TARGET_LABELS: Record<string, string> = {
  'vikunja-v1': 'Vikunja v2.4.0',
  'pocketbase-v1': 'PocketBase v0.28.4',
  'filebrowser-v1': 'File Browser v2.63.23',
  'gitea-v1': 'Gitea 1.22.6',
};

/** Known presets get their pinned label; anything else shows its own
 * name or base URL, never a preset it is not. */
export function engineTargetLabel(target?: string | null, baseUrl?: string | null): string {
  const name = (target || '').trim();
  if (name && ENGINE_TARGET_LABELS[name]) return ENGINE_TARGET_LABELS[name];
  if (name && name !== 'generic-http' && name !== 'custom-api') return name;
  const url = (baseUrl || '').trim();
  if (url) return url;
  return 'Custom local API';
}

/** Loopback base URL for a custom target. Unlike api.ts validatedOrigin
 * (an origin for the hosted backend), a path such as /api is allowed.
 * Returns the trimmed URL without a trailing slash, or '' if invalid. */
export function validatedLoopbackBaseUrl(value: string): string {
  const raw = value.trim();
  if (!raw || raw.length > 2048) return '';
  try {
    const u = new URL(raw);
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return '';
    if (u.username || u.password || u.search || u.hash) return '';
    const host = u.hostname.toLowerCase().replace(/^\[|\]$/g, '');
    const loopback = host === '127.0.0.1' || host === 'localhost' || host === '::1'
      || /^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(host);
    if (!loopback) return '';
    return raw.replace(/\/+$/, '');
  } catch { return ''; }
}

/** First loopback URL mentioned in free text, validated; '' if none. */
export function findLoopbackBaseUrl(text: string): string {
  const match = text.match(/\bhttps?:\/\/[^\s<>"']+/i)?.[0] || '';
  return match ? validatedLoopbackBaseUrl(match.replace(/[).,;]+$/, '')) : '';
}

export interface GenericInvestigationOptions {
  base_url: string;
  name?: string;
  allowed_paths?: string[];
  reset_path?: string;
  model_patch?: boolean;
  require_approval_for_mutations?: boolean;
  provider?: string;
  run_immediately?: boolean;
}

/** Generic-engine create body: only the fields the caller actually set. */
export function buildGenericInvestigationBody(options: GenericInvestigationOptions): Record<string, unknown> {
  const body: Record<string, unknown> = { base_url: options.base_url };
  if (options.name) body.name = options.name;
  if (options.allowed_paths && options.allowed_paths.length) body.allowed_paths = options.allowed_paths;
  if (options.reset_path) body.reset_path = options.reset_path;
  if (options.require_approval_for_mutations) body.require_approval_for_mutations = true;
  if (options.model_patch !== undefined) body.model_patch = options.model_patch;
  if (options.provider) body.provider = options.provider;
  if (options.run_immediately !== undefined) body.run_immediately = options.run_immediately;
  return body;
}

export async function createGenericInvestigation(options: GenericInvestigationOptions): Promise<EngineInvestigation> {
  const resp = await engineFetch('/engine/v1/investigations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(buildGenericInvestigationBody(options)),
  }, 10000);
  if (!resp.ok) throw new Error(await engineError(resp));
  return await resp.json() as EngineInvestigation;
}

export type EngineControlCommand = 'pause' | 'resume' | 'cancel' | 'approve' | 'approve_all';

export async function controlEngineInvestigation(
  id: string, command: EngineControlCommand, step?: string,
): Promise<{ id: string; control: { command: string; approved: string[] } }> {
  const resp = await engineFetch(
    `/engine/v1/investigations/${encodeURIComponent(id)}/control`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(step ? { command, step } : { command }),
    }, 10000);
  if (!resp.ok) throw new Error(await engineError(resp));
  return await resp.json() as { id: string; control: { command: string; approved: string[] } };
}

export async function getEngineEvents(id: string): Promise<EngineEvent[]> {
  const resp = await engineFetch(
    `/engine/v1/investigations/${encodeURIComponent(id)}/events`, {}, 10000);
  if (!resp.ok) throw new Error(await engineError(resp));
  const body = await resp.json() as { events?: EngineEvent[] };
  return Array.isArray(body.events) ? body.events : [];
}

export async function getEngineInvestigation(id: string): Promise<EngineInvestigation> {
  const resp = await engineFetch(`/engine/v1/investigations/${encodeURIComponent(id)}`, {}, 10000);
  if (!resp.ok) {
    let reason = '';
    try { reason = (await resp.json() as { detail?: string }).detail || ''; }
    catch { /* preserve status on malformed responses */ }
    throw new Error(`Local engine refused the request (${resp.status})${reason ? ': ' + reason : ''}`);
  }
  return await resp.json() as EngineInvestigation;
}

export interface AssistResult { reply: string; model: string; receipt: { response_id?: string; input_tokens?: number; output_tokens?: number; estimated_cost_usd?: number } }
export async function requestAssist(text: string, context = ''): Promise<AssistResult> {
  const resp = await engineFetch('/engine/v1/assist', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text, context }) }, 90000);
  if (!resp.ok) throw new Error(await engineError(resp));
  return await resp.json() as AssistResult;
}
export interface CaptureResult { host: string; status: number; content_type: string; size_bytes: number; surface: Record<string, unknown>; summary: string | null; model: { model: string; receipt: AssistResult['receipt'] } | null; note: string }
export async function requestCapture(url: string, permission: boolean, summarize: boolean): Promise<CaptureResult> {
  const resp = await engineFetch('/engine/v1/capture', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url, permission, summarize }) }, 120000);
  if (!resp.ok) throw new Error(await engineError(resp));
  return await resp.json() as CaptureResult;
}
async function engineError(resp: Response): Promise<string> {
  let reason = '';
  try { reason = (await resp.json() as { detail?: string }).detail || ''; }
  catch { /* keep status only */ }
  return `Local engine refused the request (${resp.status})${reason ? ': ' + reason : ''}`;
}
export function engineCandidateUrl(id: string): string {
  return `${engineBase()}/engine/v1/investigations/${encodeURIComponent(id)}/candidate`;
}

/** Only a completed local run can return the evidence-backed Markdown report. */
export function engineReportUrl(id: string): string {
  return `${engineBase()}/engine/v1/investigations/${encodeURIComponent(id)}/report`;
}
