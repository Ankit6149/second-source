import './fonts.css';
import './design.css';
import './product.css';
import './workspace.css';
import './ux-polish.css';
import { createIcons, PanelLeft, PanelLeftClose, SquarePen, FolderOpen, SwatchBook, ChevronUp, ArrowUp, ShieldCheck, FileText, ListChecks, Download, CircleHelp, X, Play, Square, RefreshCw, Clock, Check, AlertTriangle, LogIn, LogOut, Link, FlaskConical, MessageSquare, ExternalLink, Search, GitBranch, Puzzle, Plus, LayoutDashboard, Settings, ArrowLeft } from 'lucide';
import type { Session } from '@supabase/supabase-js';
import { auth, observeSession, signIn, signOut } from './auth';
import { Api, ApiError, validatedOrigin, type Target, type Investigation, type Run, type RunEvent, type Verification } from './api';
import type { OrchestrationEvidenceView } from './orchestration_panel';
import { detectReference } from './reference';
import { supportedTargets } from './targets';
import { clearOwnerNotes, loadNotes, saveNotes } from './notes';
import { acceptsRunRevision, executionDefinitelyRefused, outcomeConfirmed, pollFailureMessage, pollRetryDelay } from './polling';
import { HISTORICAL_LEDGER, PROVENANCE_META, compiledScoreText, metaArmScoreText, provenanceClass, vikunjaRecord, type EvidenceProvenance } from './evidence';
import { capabilityEnabled, targetCapabilities } from './capabilities';
import { controlEngineInvestigation, createEngineInvestigation, createGenericInvestigation, engineTargetLabel, findLoopbackBaseUrl, validatedLoopbackBaseUrl, getEngineEvents, getEngineHealth, requestAssist, requestCapture, getEngineInvestigation, engineCandidateUrl, engineReportUrl, type CaptureResult, type EngineEvent, type EngineHealth, type EngineInvestigation, type GenericInvestigationOptions } from './engine';
import { SCOREBOARD, SOURCE_OPTIONS, OUTCOME_LABEL, buildManifest, buildReadme, buildReportHtml, buildReportMarkdown, runOutcome, stageIndex } from './workbench';
import { renderInvestigationWorkspace } from './investigation_workspace';

const icons = { PanelLeft, PanelLeftClose, SquarePen, FolderOpen, SwatchBook, ChevronUp, ArrowUp, ShieldCheck, FileText, ListChecks, Download, CircleHelp, X, Play, Square, RefreshCw, Clock, Check, AlertTriangle, LogIn, LogOut, Link, FlaskConical, MessageSquare, ExternalLink, Search, GitBranch, Puzzle, Plus, LayoutDashboard, Settings, ArrowLeft };
const icon = (name: string) => `<i data-lucide="${name}" aria-hidden="true"></i>`;
const esc = (value: unknown) => String(value ?? '').replace(/[&<>"']/g, c => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;' }[c] || c));
const el = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const apiOrigin = validatedOrigin(import.meta.env.VITE_API_ORIGIN || '', import.meta.env.DEV);
const state: {
  session: Session | null; ownerId: string | null; investigations: Investigation[]; targets: Target[]; target: Target | null; selected: Investigation | null;
  run: Run | null; events: RunEvent[]; verification: Verification | null; orch: OrchestrationEvidenceView | null; messages: string[]; draft: string;
  view: 'home' | 'conversation' | 'library' | 'system' | 'compare' | 'reports' | 'settings'; loading: boolean; error: string; pollError: string; uncertain: boolean; actionUncertain: string | null;
  executionError: { runId: string; message: string } | null;
  busy: boolean; executing: boolean; epoch: number; muse: { pending: boolean; replies: Record<number, { text: string; cost: number | null }> };
} = { session: null, ownerId: null, investigations: [], targets: [], target: null, selected: null, run: null, events: [], verification: null,
  orch: null, messages: [], draft: sessionStorage.getItem('ss-product-draft') || '', view: 'home', loading: false, error: '', pollError: '',
  uncertain: false, actionUncertain: null, executionError: null, busy: false, executing: false, epoch: 0, muse: { pending: false, replies: {} } };
const api = new Api(apiOrigin, () => state.session?.access_token || null);
let pollTimer: number | undefined;
const engineState: { status: 'unknown' | 'available' | 'unavailable' | 'hosted'; record: EngineInvestigation | null; poll: number | undefined; health: EngineHealth | null; pendingTarget: string | null; lastGeneric: GenericInvestigationOptions | null; events: EngineEvent[] } =
  { status: 'unknown', record: null, poll: undefined, health: null, pendingTarget: null, lastGeneric: null, events: [] };
let currentDialogReturn: HTMLElement | null = null;
let renderedRunId: string | undefined;

async function allPages<T>(fetchPage: (after?: string) => Promise<{ items: T[]; next_after: string | null }>): Promise<T[]> {
  const items: T[] = []; let cursor: string | undefined;
  for (let page = 0; page < 10; page++) {
    const result = await fetchPage(cursor); items.push(...result.items);
    if (!result.next_after) return items;
    if (result.next_after === cursor) throw new Error('The service returned an invalid page cursor.');
    cursor = result.next_after;
  }
  throw new Error('This account has too many records to display safely. Contact an operator.');
}
async function allEvents(id: string): Promise<RunEvent[]> {
  const items: RunEvent[] = []; let cursor = 0;
  for (let page = 0; page < 10; page++) {
    const result = await api.events(id, cursor); items.push(...result.items);
    if (result.next_after === cursor) return items;
    if (result.next_after < cursor) throw new Error('The service returned an invalid event cursor.');
    cursor = result.next_after;
  }
  throw new Error('This run has too many events to display safely. Contact an operator.');
}

function renderIcons() { createIcons({ icons }); }
function toast(message: string) {
  const item = document.createElement('div'); item.className = 'toast'; item.textContent = message;
  el('toasts').replaceChildren(item); window.setTimeout(() => item.remove(), 5000);
}
function describe(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      ++state.epoch; state.loading = false; state.busy = false; state.executing = false; state.uncertain = false; state.actionUncertain = null;
      state.session = null; state.ownerId = null; state.targets = []; state.target = null; state.investigations = []; state.selected = null;
      state.run = null; state.verification = null; state.events = []; state.orch = null; state.messages = []; state.draft = ''; state.pollError = ''; state.executionError = null; state.view = 'home';
      sessionStorage.removeItem('ss-product-draft'); stopPolling();
    }
    return error.message + (error.correlationId ? ` Reference: ${error.correlationId}` : '');
  }
  return error instanceof Error ? error.message : 'Something went wrong. Try again.';
}
function stopPolling() { if (pollTimer) window.clearTimeout(pollTimer); pollTimer = undefined; }
function showDialog(title: string, content: string, variant = '') {
  currentDialogReturn = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  el('dialogContent').innerHTML = `<div class="dialog-head"><h2 id="dialogTitle">${esc(title)}</h2><button class="icon-button" type="button" data-action="close-dialog" aria-label="Close">${icon('x')}</button></div>${content}`;
  const dialog = el<HTMLDialogElement>('dialog'); dialog.className = variant ? `dialog-${variant}` : ''; if (!dialog.open) dialog.showModal(); renderIcons();
}
function closeDialog() { const dialog = el<HTMLDialogElement>('dialog'); if (dialog.open) dialog.close(); if (currentDialogReturn?.isConnected) currentDialogReturn.focus(); else el('main').focus(); }
function setError(error: unknown) { state.error = describe(error); render(); }

function account() {
  if (!auth) {
    showDialog('Sign in', `<p>Sign-in is not available on this local deployment (it isn't configured). Chat, rebuilds, and link capture all work without it.</p><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Close</button></div>`, 'signin');
  } else if (state.session) {
    showDialog('Account', `<p>You are signed in.</p><div class="dialog-actions"><button class="pill-btn" data-action="sign-out">${icon('log-out')} Sign out</button></div>`, 'signin');
  } else {
    showDialog('Sign in', `<p>Sign in to save investigations and pick up where you left off.</p><div class="dialog-actions"><button class="pill-btn primary" data-action="sign-in">${icon('log-in')} Continue with Google</button></div>`, 'signin');
  }
}

function detectionHtml(text: string): string {
  const loopback = findLoopbackBaseUrl(text);
  if (loopback) return `${icon('link')} <span><strong>${esc(loopback)}</strong><br><small>Local API address · not visited yet</small></span><button class="pill-btn" type="button" data-action="custom-target">${icon('play')} Rebuild this local API</button>`;
  const hint = detectReference(text);
  return hint ? `${icon('link')} <span><strong>${esc(hint.label)}</strong><br><small>${esc(hint.description)}</small></span>` : '';
}

function composer() {
  const detection = detectionHtml(state.draft);
  return `<form class="composer" id="composer"><div id="draftContext"><div class="detection" id="detection" ${detection ? '' : 'hidden'}>${detection}</div></div><label class="sr-only" for="promptInput">Private workspace notes</label><textarea rows="2" id="promptInput" maxlength="4000" placeholder="${state.selected ? 'Add a note for this investigation…' : museOffered() ? 'Ask anything — Muse answers here (app key).' : 'Quick note (saved in this tab, not sent to AI)…'}">${esc(state.draft)}</textarea><div class="composer-lower"><div class="tool-row"><button class="tool-icon" type="button" data-action="capture-link" title="Observe a public link" aria-label="Observe a public link">${icon('link')}</button><button class="small-tool" type="button" data-action="select-target">${icon('flask-conical')} Choose a supported target</button></div><div class="send-area"><span class="kbd-help">Shift + Enter for new line</span><button class="send-btn" type="submit" aria-label="Send message">${icon('arrow-up')}</button></div></div></form>`;
}

function museOffered(): boolean { return engineState.health?.model_calls === true; }
function spendText(): string {
  const s = engineState.health?.spend;
  return s ? `$${s.used_usd.toFixed(2)} of $${s.cap_usd.toFixed(2)} session AI budget used` : 'session AI budget unavailable';
}
function museReceiptHtml(rec: EngineInvestigation): string {
  const r = rec.model?.receipt;
  if (!r) return '';
  return ` Receipt ${esc(r.response_id || 'n/a')} \u00b7 in=${esc(r.input_tokens ?? '?')} out=${esc(r.output_tokens ?? '?')} \u00b7 ~$${esc(r.estimated_cost_usd ?? '?')}.`;
}
function museConsentDialog(target: 'vikunja-v1' | 'pocketbase-v1') {
  const confirm = target === 'pocketbase-v1' ? 'engine-confirm-pb-muse' : 'engine-confirm-muse';
  showDialog('Authorize one genuine Muse call', `<p>Second Source will probe your local ${esc(engineTargetLabel(target))} reference, compile a NON_AI candidate, and may send PUBLIC, sanitized behavioral evidence to Meta Muse Spark 1.3 for one bounded route repair. The call is limited to an estimated $0.50, with no automatic retries. Only a strictly improved public replay admits an edit; held-out tests remain isolated.</p><p>AI runs on this app's server key (${esc(spendText())}); you never enter or see a key. A deterministic no-model run stays available.</p><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Cancel</button><button class="pill-btn primary" data-action="${confirm}">Authorize Muse call</button></div>`, 'muse-consent');
}
/** Generic-engine evidence the legacy preset records do not carry.
 * Renders only what the engine actually returned. */
function genericDetailsHtml(rec: EngineInvestigation): string {
  const parts: string[] = [];
  const v = rec.verification;
  const score = v?.score || (v && typeof v.passed === 'number' && typeof v.total === 'number' ? `${v.passed}/${v.total}` : '');
  if (score) parts.push(`<p>Verification: <strong>${esc(score)}</strong>${v?.verdict ? ` · ${esc(v.verdict.replaceAll('_', ' '))}` : ''} (held-out scenarios with fresh values, never shown to inference).</p>`);
  if (rec.origin) parts.push(`<p class="component-note">Origin: ${esc(rec.origin)}${rec.base_url ? ` · ${esc(rec.base_url)}` : ''}</p>`);
  const list = (title: string, items?: string[]) => {
    if (!items || !items.length) return '';
    const shown = items.slice(0, 12);
    return `<p><strong>${title} (${items.length}):</strong></p><ul class="scope-list">${shown.map(item => `<li>${esc(item)}</li>`).join('')}</ul>${items.length > shown.length ? `<p class="component-note">+${items.length - shown.length} more in the candidate spec.</p>` : ''}`;
  };
  parts.push(list('Proven hypotheses', rec.hypotheses));
  parts.push(list('Unknowns — not proven, do not assume', rec.unknowns));
  return parts.join('');
}

/** Interactive Lab controls for a running generic investigation. */
function labControlsHtml(rec: EngineInvestigation): string {
  const stage = rec.state || rec.stage || '';
  const parts: string[] = ['<div class="ux-action-row">'];
  if (stage === 'paused' || stage === 'waiting_for_human_auth') parts.push(`<button class="pill-btn primary" type="button" data-action="lab-resume">${icon('play')} Resume</button>`);
  else parts.push(`<button class="pill-btn" type="button" data-action="lab-pause">${icon('pause')} Pause</button>`);
  parts.push(`<button class="pill-btn" type="button" data-action="lab-cancel">${icon('square')} Cancel run</button>`);
  parts.push('</div>');
  if (stage === 'waiting_for_approval' && rec.pending_step) {
    const step = rec.pending_step;
    parts.push(`<p class="component-note"><strong>Approval needed:</strong> ${esc(step.method)} ${esc(step.path)} <code>(${esc(step.name)})</code> — this mutates the target.</p><div class="ux-action-row"><button class="pill-btn primary" type="button" data-action="lab-approve" data-step="${esc(step.name)}">${icon('check')} Approve this step</button><button class="pill-btn" type="button" data-action="lab-approve-all">Approve all remaining</button></div>`);
  }
  if (stage === 'paused') parts.push('<p class="component-note">Paused by you. Nothing is being sent to the target.</p>');
  if (stage === 'waiting_for_human_auth') parts.push('<p class="component-note"><strong>Session expired.</strong> Sign in again (re-run <code>second-source capture-session</code> for captured sessions), then Resume — the rejected request is retried once.</p>');
  const recent = engineState.events.slice(-12).reverse();
  if (recent.length) {
    const line = (e: EngineEvent) => e.kind === 'step_observed'
      ? `${esc(e.method || '')} ${esc(e.path || '')} -> ${esc(e.status ?? '')}${e.actor && e.actor !== 'default' ? ` as ${esc(e.actor)}` : ''}`
      : `${esc(e.kind)}${e.state ? `: ${esc(e.state)}` : ''}${e.command ? `: ${esc(e.command)}` : ''}`;
    parts.push(`<p><strong>Live timeline:</strong></p><ul class="scope-list">${recent.map(e => `<li>${line(e)}</li>`).join('')}</ul>`);
  }
  return parts.join('');
}
async function labControl(command: 'pause' | 'resume' | 'cancel' | 'approve' | 'approve_all', step?: string) {
  const rec = engineState.record;
  if (!rec) return;
  try {
    await controlEngineInvestigation(rec.id, command, step);
    engineState.record = await getEngineInvestigation(rec.id);
    try { engineState.events = await getEngineEvents(rec.id); } catch { /* timeline is best-effort */ }
  } catch (error) { setError(error); }
  render();
}
function rerunAction(rec: EngineInvestigation): string {
  if (rec.verification || rec.base_url) return 'custom-rerun';
  return rec.target === 'pocketbase-v1' ? 'engine-run-pb' : rec.target === 'filebrowser-v1' ? 'engine-run-fb' : rec.target === 'gitea-v1' ? 'engine-run-gitea' : 'engine-run';
}
function enginePanel() {
  const rec = engineState.record;
  let body = '';
  if (engineState.status === 'unknown') {
    body = `<p class="component-note">Checking for the local engine at 127.0.0.1:8765…</p>`;
  } else if (engineState.status === 'hosted') {
    body = `<p class="component-note">This hosted page is a bounded demo: it makes no request to your computer and cannot rebuild your API. The full engine runs locally — install it, start <code>second-source serve</code>, then open this workspace locally (<code>npm run dev</code> in product/) to rebuild a local API you own. No sign-in is needed for local rebuilds.</p>`;
  } else if (engineState.status === 'unavailable') {
    body = `<p class="component-note">Local engine not running. Start the generic engine with <code>second-source serve</code> to rebuild your own local API, or <code>python scripts/investigation_engine.py</code> for the four pinned presets, then check again. Nothing is faked while it is offline: no run can start until the engine answers.</p><div class="ux-action-row"><button class="pill-btn" type="button" disabled title="Start second-source serve first">${icon('play')} Rebuild my local API</button><button class="pill-btn primary" data-action="engine-check">${icon('refresh-cw')} Check again</button></div>`;
  } else if (!rec) {
    const offered = museOffered();
    body = offered
      ? `<p>The local engine is running${engineState.health?.engine ? ` (${esc(engineState.health.engine)}${engineState.health.version ? ` ${esc(engineState.health.version)}` : ''})` : ''}. Rebuild a local API you own, or open Experiments for the four pinned presets. Muse-assisted preset runs use the app's server key (${esc(spendText())}); one bounded call per run, kept only if fresh public conformance improves.</p><div class="ux-action-row"><button class="pill-btn primary" type="button" data-action="custom-target">${icon('play')} Rebuild my local API</button><button class="pill-btn" type="button" data-action="experiments">${icon('flask-conical')} Pinned presets in Experiments</button></div><div class="ux-action-row"><button class="pill-btn" type="button" data-action="capture-link">${icon('link')} Observe a link</button></div><p class="component-note">No sign-in needed for local rebuilds. No held-out tests enter model context; failures are reported, not scored as success.</p>`
      : `<p>The local engine is running${engineState.health?.engine ? ` (${esc(engineState.health.engine)}${engineState.health.version ? ` ${esc(engineState.health.version)}` : ''})` : ''}. Point it at a local API you own — it probes, compiles an independent candidate, and verifies the match. Deterministic no-model runs; Muse is not enabled on this engine. The four pinned presets live in Experiments.</p><div class="ux-action-row"><button class="pill-btn primary" type="button" data-action="custom-target">${icon('play')} Rebuild my local API</button><button class="pill-btn" type="button" data-action="experiments">${icon('flask-conical')} Pinned presets in Experiments</button></div><div class="ux-action-row"><button class="pill-btn" type="button" data-action="capture-link">${icon('link')} Observe a link</button></div><p class="component-note">No sign-in needed for local rebuilds.</p>`;
  } else if (rec.status === 'running') {
    body = `<p>${rec.stage === 'muse_public_repair' ? '<strong>Muse is working on your rebuild…</strong> ' : ''}Running… stage: <strong>${esc(rec.stage)}</strong> (investigation ${esc(rec.id)}). This page refreshes itself; do not start another run meanwhile.</p>${(rec.verification || rec.base_url) ? labControlsHtml(rec) : ''}`;
  } else if (rec.status === 'failed') {
    body = `<p class="component-note">Investigation ${esc(rec.id)} failed: ${esc(rec.error || 'unknown error')}</p><button class="pill-btn" data-action="${rerunAction(rec)}">${icon('play')} Run again</button>`;
  } else {
    body = `<p>Investigation <strong>${esc(rec.id)}</strong> completed against a fresh local reference.</p>${rec.model?.mode === 'muse-public-repair' ? `<p class="component-note"><strong>Meta Muse:</strong> ${esc(rec.model.outcome || 'not verified')} · ${rec.model.called ? 'genuine call attempted' : 'no model call'} · ${rec.model.accepted ? 'model change admitted by public gate' : 'compiler candidate retained'}.${rec.model.gate_attempted ? ` Gate: ${rec.model.gate_baseline?.passed}/${rec.model.gate_baseline?.total} → ${rec.model.gate_attempted.passed}/${rec.model.gate_attempted.total} (public-only).` : ''}${museReceiptHtml(rec)}</p>` : ''}
      <div class="artifact"><div class="artifact-top"><div class="artifact-symbol">${icon('file-text')}</div><div><strong>${esc(engineTargetLabel(rec.target))} · ${esc(rec.compiled?.label || 'EVIDENCE_COMPILED (NON_AI)')}</strong><small>${rec.observations ? `${rec.observations.count} observations${rec.observations.sha256 ? ` · ${esc(rec.observations.sha256.slice(0, 19))}…` : ''}` : ''}</small></div><span class="artifact-tag">completed</span></div>
      <div class="artifact-bottom">Compiled routes: ${rec.compiled ? rec.compiled.routes.map(esc).join(' · ') : '—'}<br>${rec.verification ? genericDetailsHtml(rec) : `Public-ladder conformance: <strong>${rec.public_conformance ? `${rec.public_conformance.passed}/${rec.public_conformance.total}` : '—'}</strong> (stateful public probe sequence; not the held-out score). Held-out: not run by the engine — evaluator-side only.`}</div></div>
      <div class="response-actions"><a class="pill-btn" href="${engineCandidateUrl(rec.id)}" download>${icon('download')} Download candidate spec</a><a class="pill-btn" href="${engineReportUrl(rec.id)}" download>${icon('file-text')} Download measured report</a><button class="pill-btn" data-action="${rerunAction(rec)}">${icon('play')} Run again</button></div>`;
  }
  const heading = engineState.status === 'hosted' ? 'Local engine — not running on this hosted page' : engineState.status === 'unavailable' ? 'Local engine — not running' : engineState.status === 'unknown' ? 'Local engine — checking…' : 'Live local engine';
  return `<section class="single-page engine-panel"><h2>${heading}</h2><p class="component-note">Local-only execution (127.0.0.1:8765). Muse-assisted rebuilds run first when the engine offers them; deterministic no-model runs stay available. AI spend comes from the app's server key within a session budget. The hosted backend remains separate.</p>${body}</section>`;
}
async function refreshEngine() {
  // Never probe a visitor's localhost from a hosted page: the engine
  // is only reachable (and only meaningful) when this page is itself
  // served locally. Hosted visitors get an explanatory state and the
  // page makes zero network requests to their machine.
  if (location.hostname !== '127.0.0.1' && location.hostname !== 'localhost') {
    engineState.status = 'hosted';
    render();
    return;
  }
  const health = await getEngineHealth();
  engineState.health = health;
  engineState.status = health && health.ok ? 'available' : 'unavailable';
  render();
}
async function runGenericInvestigation(options: GenericInvestigationOptions) {
  try {
    engineState.record = await createGenericInvestigation(options);
    state.view = 'compare';
    render();
    window.clearInterval(engineState.poll);
    engineState.poll = window.setInterval(async () => {
      if (!engineState.record || engineState.record.status !== 'running') { window.clearInterval(engineState.poll); return; }
      try {
        engineState.record = await getEngineInvestigation(engineState.record.id);
        try { engineState.events = await getEngineEvents(engineState.record.id); } catch { /* timeline is best-effort */ }
        if (engineState.record.status !== 'running') window.clearInterval(engineState.poll);
        render();
      } catch { window.clearInterval(engineState.poll); }
    }, 2000);
  } catch (error) {
    setError(error);
  }
}
function customTargetDialog(prefill = '') {
  showDialog('Rebuild my local API', `<p>Point the local engine at an API you own on this machine. It discovers routes from <code>/openapi.json</code>, probes only the paths you allow, compiles an independent candidate, and verifies it on fresh held-out cases. Deterministic: no model call, no sign-in.</p><p><label for="customBaseUrl">Base URL (loopback only)</label><input id="customBaseUrl" type="url" inputmode="url" placeholder="http://127.0.0.1:8000" value="${esc(prefill)}" maxlength="2048" style="width:100%"></p><p><label for="customPaths">Allowed paths, one per line</label><textarea id="customPaths" rows="3" style="width:100%">/**</textarea></p><p><label for="customReset">Reset path (optional, POSTed before each scenario)</label><input id="customReset" type="text" placeholder="/__reset__" maxlength="256" style="width:100%"></p><small class="component-note">One path per line, e.g. <code>/tasks/**</code> — <code>/**</code> allows every discovered path. <code>/openapi.json</code> is always fetched for discovery.</small><label class="check-row"><input type="checkbox" id="customApprove"> Interactive mode: ask me before every mutating probe (pause / approve / cancel live).</label><label class="check-row"><input type="checkbox" id="customPermission"> I own this API or am authorized to test it.</label><p id="customError" class="field-error" role="alert" hidden></p><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Cancel</button><button class="pill-btn primary" data-action="custom-confirm">${icon('play')} Start reconstruction</button></div>`, 'custom-target');
  document.getElementById('customBaseUrl')?.focus();
}
async function doCustomRun() {
  const raw = (document.getElementById('customBaseUrl') as HTMLInputElement | null)?.value.trim() || '';
  const pathsRaw = (document.getElementById('customPaths') as HTMLTextAreaElement | null)?.value || '';
  const reset = (document.getElementById('customReset') as HTMLInputElement | null)?.value.trim() || '';
  const permission = (document.getElementById('customPermission') as HTMLInputElement | null)?.checked === true;
  const approveMutations = (document.getElementById('customApprove') as HTMLInputElement | null)?.checked === true;
  const fail = (message: string, fieldId: string) => { const box = document.getElementById('customError'); if (box) { box.hidden = false; box.textContent = message; } document.getElementById(fieldId)?.focus(); };
  const baseUrl = validatedLoopbackBaseUrl(raw);
  if (engineState.status !== 'available') { fail('Start the local engine first (second-source serve), then Check again on Home.', 'customBaseUrl'); return; }
  if (!baseUrl) { fail('Enter a loopback base URL, e.g. http://127.0.0.1:8000', 'customBaseUrl'); return; }
  if (!permission) { fail('Confirm you own or are authorized to test that API.', 'customPermission'); return; }
  // (engine availability is checked first, above)
  const allowed = pathsRaw.split(/\r?\n/).map(p => p.trim()).filter(Boolean);
  if (!allowed.length) { fail('List at least one allowed path, e.g. /tasks/** — or /** for every discovered path.', 'customPaths'); return; }
  closeDialog();
  const options: GenericInvestigationOptions = { base_url: baseUrl, allowed_paths: allowed, ...(reset ? { reset_path: reset } : {}), ...(approveMutations ? { require_approval_for_mutations: true } : {}) };
  engineState.lastGeneric = options;
  await runGenericInvestigation(options);
}
async function runEngineInvestigation(target = 'vikunja-v1', modelMode: 'none' | 'muse-repair' = 'none', settled = false) {
  if (!settled && modelMode === 'none' && museOffered() && (engineState.health?.muse_repair_targets || []).includes(target)) {
    if (localStorage.getItem('ss-muse-always') === '1') modelMode = 'muse-repair';
    else { museBlanketConsent(target); return; }
  }
  try {
    engineState.record = await createEngineInvestigation(target, modelMode);
    render();
    window.clearInterval(engineState.poll);
    engineState.poll = window.setInterval(async () => {
      if (!engineState.record || engineState.record.status !== 'running') { window.clearInterval(engineState.poll); return; }
      try {
        engineState.record = await getEngineInvestigation(engineState.record.id);
        try { engineState.events = await getEngineEvents(engineState.record.id); } catch { /* timeline is best-effort */ }
        if (engineState.record.status !== 'running') window.clearInterval(engineState.poll);
        render();
      } catch { window.clearInterval(engineState.poll); }
    }, 2000);
  } catch (error) {
    setError(error);
  }
}

function renderHome() {
  return `<section class="empty-home calm-home" aria-label="Start a new investigation">
    <div class="ux-page-label">SECOND SOURCE / RECONSTRUCTION WORKSPACE</div>
    <h1>Rebuild the behavior. Prove the result.</h1>
    <p>Start with software you're authorized to study. Second Source discovers how it behaves, constructs an independent candidate, and verifies what matches the original. With the local engine running (<code>second-source serve</code>), you can investigate supported local HTTP API patterns you own and download an independently measured runnable candidate with its evidence report — no sign-in needed. The hosted workspace below remains a bounded demonstration.</p>
    <div class="home-actions">
      ${state.session ? `<button class="pill-btn primary" type="button" data-action="select-target">${icon("flask-conical")} New investigation</button>` : `<button class="pill-btn primary" type="button" data-action="custom-target">${icon("play")} Rebuild my local API</button><button class="pill-btn" type="button" data-action="select-target">${icon("flask-conical")} New hosted investigation (sign-in)</button>`}
      <button class="pill-btn" type="button" data-action="reports">${icon("file-text")} View reports</button>
    </div>
  </section>`;
}
function controls() {
  if (!state.session) return `<p class="component-note">Use Sign in in the application header to start an authorized investigation. Public research remains accessible.</p>`;
  if (!state.selected) return state.target ? `<button class="pill-btn primary" data-action="review-scope" ${state.busy ? 'disabled' : ''}>${icon('shield-check')} Review scope</button>` : `<button class="pill-btn" disabled>Supported target unavailable</button>`;
  if (state.selected.status === 'created') return state.target && state.selected.scope_digest === state.target.scope_digest
    ? `<button class="pill-btn primary" data-action="authorize" ${state.busy ? 'disabled' : ''}>${icon('shield-check')} Confirm scope</button>`
    : `<p class="component-note">This stored scope differs from the currently supported scope. Authorization is unavailable; contact an operator.</p>`;
  if (!state.run) return `<button class="pill-btn primary" data-action="queue" ${state.busy || !state.target || state.selected.scope_digest !== state.target.scope_digest ? 'disabled' : ''}>${icon('clock')} Queue mock run</button>${!state.target ? '<p class="component-note">The supported target is unavailable.</p>' : ''}`;
  if (state.run.status === 'queued') return state.uncertain
    ? `<button class="pill-btn" data-action="refresh">${icon('refresh-cw')} Check status</button><p class="component-note">The execution request has an uncertain outcome. It will not be retried automatically.</p>`
    : `<button class="pill-btn primary" data-action="execute" ${state.busy || state.executing || state.actionUncertain || !state.target?.execution_enabled || state.selected.scope_digest !== state.target.scope_digest ? 'disabled' : ''}>${icon('play')} Start NON_AI run</button><button class="pill-btn" data-action="cancel" ${state.busy || state.actionUncertain ? 'disabled' : ''}>${icon('square')} Cancel queued run</button>${state.actionUncertain ? '<p class="component-note">The cancellation outcome is uncertain; check status before taking another action.</p><button class="pill-btn quiet" data-action="refresh">Check status</button>' : ''}${!state.target?.execution_enabled || state.selected.scope_digest !== state.target.scope_digest ? '<p class="component-note">Execution is disabled or unavailable for this scope on this backend.</p>' : ''}`;
  if (state.run.status === 'running') return `<button class="pill-btn" data-action="cancel" ${state.busy || state.run.cancel_requested || state.actionUncertain ? 'disabled' : ''}>${icon('square')} ${state.run.cancel_requested ? 'Cancellation requested' : 'Cancel run'}</button><button class="pill-btn quiet" data-action="refresh">${icon('refresh-cw')} Check status</button><button class="pill-btn quiet" data-action="reconcile" ${state.busy || state.actionUncertain ? 'disabled' : ''}>Check recovery</button>${state.actionUncertain ? '<p class="component-note">The previous request has an uncertain outcome; it will not be repeated automatically.</p>' : ''}`;
  if (state.run.status === 'needs_reconciliation') return `<p class="component-note">This run is quarantined after an uncertain or interrupted operation. It will not restart automatically; an operator must review it.</p><button class="pill-btn quiet" data-action="refresh">Check status</button>`;
  if (state.run.status === 'completed') return `<button class="pill-btn primary" data-action="verification">${icon('list-checks')} View verification</button><button class="pill-btn" data-action="candidate">${icon('search')} Candidate preview</button><button class="pill-btn" data-action="compare">${icon('git-branch')} Compare</button><button class="pill-btn" data-action="report">${icon('file-text')} Open report</button><button class="pill-btn" data-action="reports">${icon('download')} Reports &amp; exports</button><button class="pill-btn" data-action="export">${icon('download')} Download integrity export</button>`;
  return `<button class="pill-btn" data-action="refresh">${icon('refresh-cw')} Refresh status</button>${state.run.status === 'failed' || state.run.status === 'cancelled' ? `<button class="pill-btn" data-action="queue" ${state.busy || state.executing || !state.target ? 'disabled' : ''}>${icon('clock')} Queue a new mock run</button>${state.executing ? '<p class="component-note">Wait for the previous execution request to finish before queueing another run.</p>' : ''}` : ''}`;
}
function eventName(event: RunEvent) {
  const labels: Record<string,string> = { run_claimed: 'Worker claimed the run', stage_started: `Stage: ${event.stage || 'unknown'}`, repair_started: 'Bounded mock retry started', repair_completed: 'Bounded mock retry finished', run_completed: 'Run completed', run_failed: 'Run failed', run_cancelled: 'Run cancelled', run_needs_reconciliation: 'Run needs reconciliation', run_queued: 'Run queued' };
  return labels[event.event_type] || event.event_type.replaceAll('_', ' ');
}
function investigationCard() {
  const run = state.run;
  const line = !state.session
    ? 'Sign in to start an authorized investigation. Your notes remain private to this tab.'
    : !state.selected
      ? 'Choose a supported target to get started.'
      : !run
        ? 'Ready when you are.'
        : run.status === 'queued'
          ? 'Queued and ready to start.'
          : run.status === 'running'
            ? 'Working on it.'
            : run.status === 'completed'
              ? 'Done. Your results are ready.'
              : run.status === 'failed'
                ? 'That run did not finish.'
                : run.status === 'cancelled'
                  ? 'Cancelled.'
                  : 'This run needs a review before it can continue.';
  return `<div class="message assistant"><div class="assistant-mark">${icon('shield-check')}</div><div class="response"><h2>${state.selected ? esc(state.selected.title) : 'What would you like to investigate?'}</h2><p>${line}</p><div class="response-actions">${controls()}</div></div></div>`;
}
function conversation() {
  if (state.selected) return renderInvestigationWorkspace({
    investigation: state.selected, target: state.target, run: state.run, events: state.events,
    verification: state.verification, notes: state.messages, actionsHtml: controls(), orchestration: state.orch,
  });
  const messages = state.messages.map((message, i) => {
    const r = state.muse.replies[i];
    const reply = r ? `<div class="message assistant"><div class="bubble"><span class="prov-pill prov-model-authored">Muse</span> ${esc(r.text)}${r.cost !== null && r.cost !== undefined ? `<br><small>via app key · ~$${esc(r.cost)}</small>` : ''}<br><button class="pill-btn quiet" type="button" data-action="experiments">Open live rebuilds</button></div></div>` : '';
    const working = state.muse.pending && i === state.messages.length - 1 && !r ? `<div class="message assistant"><div class="bubble"><span class="prov-pill prov-model-authored">Muse</span> <em>Muse is working…</em></div></div>` : '';
    return `<div class="message user"><div class="bubble">${esc(message)}</div></div>` + reply + working;
  }).join('');
  return `<section class="conversation">${messages}${investigationCard()}</section>`;
}
function library() {
  if (!state.session) return `<section class="single-page"><h1>Your work</h1><p>Sign in to see your saved investigations.</p><button class="pill-btn primary" data-action="account">Sign in</button></section>`;
  return `<section class="single-page"><h1>Your work</h1><p>Investigations saved to your account.</p>${state.loading ? '<p>Loading investigations…</p>' : state.investigations.length ? state.investigations.map(item => `<button class="list-row" data-investigation="${esc(item.investigation_id)}">${icon('message-square')}<span class="row-main"><strong>${esc(item.title)}</strong><small>${esc(item.status)} · ${esc(item.created_at)}</small></span></button>`).join('') : '<p>No investigations yet. Choose a supported target to start.</p>'}<p class="component-note">Rename, deletion and conversation search are not yet supported.</p></section>`;
}
function showroom() {
  return `<section class="single-page"><h1>Component showroom</h1><p>The v0.8 design language, presented separately from investigation data.</p><section class="system-section"><h2>Buttons and states</h2><div class="system-controls"><button class="pill-btn primary" data-action="sample-toast">Primary action</button><button class="pill-btn" data-action="sample-dialog">Open dialog</button><button class="pill-btn quiet" data-action="sample-toast">Quiet action</button><button class="pill-btn" disabled>Unavailable</button></div></section><section class="system-section"><h2>Inputs and status</h2><label for="showcaseInput">Reference</label><input id="showcaseInput" class="control-field" placeholder="A URL or software name"><div class="system-states"><span class="status-pill">Completed</span><span class="status-pill warn">Needs review</span><span class="status-pill fail">Failed</span><span class="status-pill muted">Unavailable</span></div></section><section class="system-section"><h2>Feedback</h2><p class="inline-note">These are component examples, not investigation results.</p><div class="skeleton" aria-label="Loading example"></div></section></section>`;
}
let lastRenderedView: typeof state.view | null = null;
const viewTrail: (typeof state.view)[] = [];
function render() {
  const routeChanged = lastRenderedView === null || lastRenderedView !== state.view;
  if (lastRenderedView !== null && lastRenderedView !== state.view) {
    viewTrail.push(lastRenderedView);
    if (viewTrail.length > 12) viewTrail.shift();
  }
  lastRenderedView = state.view;
  const content = el('content');
  content.dataset.routeChange = String(routeChanged);
  const active = document.activeElement instanceof HTMLElement && content.contains(document.activeElement) ? document.activeElement : null;
  const focusedAction = active?.dataset.action;
  const activityOpen = renderedRunId === state.run?.run_id && !!content.querySelector<HTMLDetailsElement>('details.activity')?.open;
  const statusText = state.run ? `Run ${state.run.status.replaceAll('_', ' ')}${state.run.stage ? `, stage ${state.run.stage}` : ''}.` : state.loading ? 'Loading investigations.' : '';
  if (el('liveStatus').textContent !== statusText) el('liveStatus').textContent = statusText;
  el('accountState').textContent = state.session ? 'Signed in' : 'Not signed in';
  el('topAccountLabel').textContent = state.session ? 'Account' : 'Sign in';
  el('topAccountButton').setAttribute('aria-label', state.session ? 'Open account window' : 'Open sign-in window');
  el('connectionLabel').textContent = !auth ? 'Sign-in not configured' : !apiOrigin ? (state.session ? 'Signed in \u00b7 backend offline' : 'Backend offline') : state.session ? 'Signed in · NON_AI only' : 'Sign in to start';
  el('topName').textContent = state.view === 'home' ? 'New investigation' : state.view === 'library' ? 'Investigations' : state.view === 'compare' ? 'Experiments' : state.view === 'reports' ? 'Reports' : state.view === 'settings' ? 'Settings' : state.selected?.title || 'Second Source';
  el('topBackButton').hidden = state.view === 'home';
  document.querySelectorAll<HTMLButtonElement>('.side-nav [data-action]').forEach(button => {
    const view = button.dataset.action === 'experiments' ? 'compare' : button.dataset.action;
    if (view === state.view) button.setAttribute('aria-current', 'page'); else button.removeAttribute('aria-current');
  });
  el('history').innerHTML = state.investigations.slice(0, 12).map(item => `<button class="history-item ${item.investigation_id === state.selected?.investigation_id ? 'active' : ''}" data-investigation="${esc(item.investigation_id)}">${icon('message-square')}<span class="history-title">${esc(item.title)}</span></button>`).join('');
  const message = state.error ? `<div class="inline-note error" role="alert">${icon('alert-triangle')}<span>${esc(state.error)}</span>${state.selected && state.session ? '<button class="pill-btn quiet" data-action="refresh">Check status</button>' : ''}<button class="quiet-dismiss" data-action="dismiss-error" aria-label="Dismiss error">Ã—</button></div>` : '';
  const polling = state.pollError ? `<div class="inline-note error" role="status">${icon('alert-triangle')}<span>${esc(state.pollError)}</span><button class="pill-btn quiet" data-action="refresh">Check status</button></div>` : '';
  el('content').innerHTML = message + polling + (state.view === 'home' ? renderHome() + enginePanel() : state.view === 'conversation' ? conversation() : state.view === 'library' ? library() : state.view === 'compare' ? compareView() : state.view === 'reports' ? reportsView() : state.view === 'settings' ? settingsView() : showroom());
  renderedRunId = state.run?.run_id;
  if (routeChanged) el('scrollArea').scrollTop = 0;
  const activity = content.querySelector<HTMLDetailsElement>('details.activity'); if (activity && activityOpen) activity.open = true;
  if (focusedAction) {
    const replacement = [...content.querySelectorAll<HTMLButtonElement>('[data-action]')].find(button => button.dataset.action === focusedAction && !button.disabled);
    replacement?.focus({ preventScroll: true });
  }
  el('dock').hidden = state.view === 'library' || state.view === 'system' || state.view === 'settings' || state.view === 'compare' || state.view === 'reports';
  if (!el('dock').hidden) {
    const existing = document.getElementById('promptInput') as HTMLTextAreaElement | null;
    if (!existing) el('dockInner').innerHTML = composer();
    else if (existing.value !== state.draft) existing.value = state.draft;
  }
  renderIcons();
}

function linkedOrchestrationKey(owner: string, selectedId: string): string {
  return `ss-orchestration-link:${owner}:${selectedId}`;
}
async function loadOrchestrationEvidence(orchId: string, selectedId: string, generation: number) {
  if (!state.session || !apiOrigin) return;
  try {
    const events = await api.orchEvents(orchId);
    let workspace = null;
    try { workspace = await api.orchWorkspace(orchId); }
    catch (error) {
      // Older services and incomplete runs cannot provide a workspace. Events remain genuine.
      if (!(error instanceof ApiError && (error.status === 404 || error.status === 409))) throw error;
    }
    if (generation !== state.epoch || state.selected?.investigation_id !== selectedId) return;
    state.orch = { id: orchId, workspace, events: events.items };
    render();
  } catch { /* A disconnected/old service cannot invent candidate evidence. */ }
}

async function hydrate(session: Session | null) {
  const generation = ++state.epoch;
  const previousUser = state.session?.user.id;
  if (previousUser && previousUser !== session?.user.id) {
    state.investigations = []; state.targets = []; state.target = null; state.selected = null; state.run = null; state.events = []; state.verification = null; state.orch = null;
    state.messages = []; state.draft = ''; state.view = 'home';
  }
  state.session = session; state.ownerId = null; state.error = ''; state.pollError = ''; state.executionError = null; state.executing = false; state.busy = false; state.actionUncertain = null; stopPolling();
  if (!session || !apiOrigin) {
    state.investigations = []; state.targets = []; state.target = null; state.selected = null; state.run = null; state.events = []; state.verification = null; state.orch = null;
    render(); return;
  }
  state.loading = true; render();
  try {
    const identity = await api.session();
    if (generation !== state.epoch) return;
    state.ownerId = identity.owner_id;
    const priorOwner = sessionStorage.getItem('ss-session-owner');
    if (priorOwner && priorOwner !== identity.owner_id) {
      sessionStorage.removeItem('ss-selected-investigation'); sessionStorage.removeItem('ss-create-pending');
      sessionStorage.removeItem('ss-product-draft'); state.messages = []; state.draft = '';
      state.investigations = []; state.targets = []; state.target = null; state.selected = null; state.run = null; state.events = []; state.verification = null; state.view = 'home';
    }
    sessionStorage.setItem('ss-session-owner', identity.owner_id);
    const [targets, items] = await Promise.all([api.targets(), allPages(after => api.investigations(after))]);
    if (generation !== state.epoch) return;
    state.targets = supportedTargets(targets);
    state.target = state.targets.find(target => target.target_id === 'owned-ledger-v1') || state.targets[0] || null;
    state.investigations = items.sort((a, b) => b.created_at.localeCompare(a.created_at));
    const saved = sessionStorage.getItem('ss-selected-investigation');
    if (saved && items.some(item => item.investigation_id === saved)) await openInvestigation(saved);
  } catch (error) { if (generation === state.epoch) { state.error = describe(error); render(); } }
  finally { if (generation === state.epoch) { state.loading = false; render(); } }
}
async function openInvestigation(id: string) {
  const generation = ++state.epoch; stopPolling(); state.executing = false; state.busy = false; state.loading = true; state.error = ''; state.pollError = ''; state.executionError = null; render();
  try {
    const item = await api.investigation(id);
    const runs = await allPages(after => api.runs(id, after));
    if (generation !== state.epoch) return;
    if (state.selected?.investigation_id !== id) state.messages = state.ownerId ? loadNotes(sessionStorage, state.ownerId, id) : [];
    state.selected = item; state.target = state.targets.find(target => target.scope_digest === item.scope_digest) || null;
    state.run = [...runs].sort((a, b) => b.created_at.localeCompare(a.created_at))[0] || null; state.events = []; state.verification = null;
    state.uncertain = !!state.run && sessionStorage.getItem(`ss-execution-uncertain:${state.run.run_id}`) === '1';
    state.actionUncertain = state.run ? sessionStorage.getItem(`ss-action-uncertain:${state.run.run_id}`) : null;
    sessionStorage.setItem('ss-selected-investigation', id); state.view = 'conversation';
    state.orch = null;
    const linked = state.ownerId ? sessionStorage.getItem(linkedOrchestrationKey(state.ownerId, id)) : null;
    if (linked && /^[A-Za-z0-9_-]{1,80}$/.test(linked)) void loadOrchestrationEvidence(linked, id, generation);
    if (state.run) await refresh(false);
  } catch (error) { if (generation === state.epoch) { state.error = describe(error); render(); } }
  finally { if (generation === state.epoch) { state.loading = false; render(); } }
}
async function refresh(showErrors = true) {
  if (!state.session) return;
  const generation = state.epoch;
  if (!state.run && state.selected) {
    const id = state.selected.investigation_id;
    try { const item = await api.investigation(id); if (generation === state.epoch && state.selected?.investigation_id === id) { state.selected = item; render(); } }
    catch (error) { if (generation === state.epoch && showErrors) setError(error); }
    return;
  }
  if (!state.run) return;
  const runId = state.run.run_id;
  try {
    // The status and the activity stream are separate read models. A temporary
    // event-log failure must not hide a confirmed terminal run transition.
    const [runResult, eventsResult] = await Promise.allSettled([api.run(runId), allEvents(runId)]);
    if (runResult.status === 'rejected') throw runResult.reason;
    if (eventsResult.status === 'rejected' && eventsResult.reason instanceof ApiError && eventsResult.reason.status === 401) throw eventsResult.reason;
    const run = runResult.value;
    if (generation !== state.epoch || !state.run || !acceptsRunRevision(state.run, run)) return;
    state.run = run;
    const eventsError = eventsResult.status === 'rejected' ? eventsResult.reason : null;
    if (eventsResult.status === 'fulfilled' && (eventsResult.value.at(-1)?.event_id ?? 0) >= (state.events.at(-1)?.event_id ?? 0)) state.events = eventsResult.value;
    state.pollError = eventsError ? 'Execution status was updated, but the activity log could not be refreshed. Check status again after the service recovers.' : '';
    if (state.executionError?.runId === runId && outcomeConfirmed(run.status)) {
      if (state.error === state.executionError.message) state.error = '';
      state.executionError = null;
    }
    if (run.cancel_requested || !['queued', 'running'].includes(run.status)) {
      sessionStorage.removeItem(`ss-action-uncertain:${runId}`); state.actionUncertain = null;
    }
    if (run.status === 'completed') {
      const verification = await api.verification(runId);
      if (generation !== state.epoch || state.run?.run_id !== runId || state.run.status !== 'completed') return;
      state.verification = verification;
      sessionStorage.removeItem(`ss-execution-uncertain:${runId}`); state.uncertain = false;
    } else if (run.status !== 'queued' && run.status !== 'running') {
      sessionStorage.removeItem(`ss-execution-uncertain:${runId}`); state.uncertain = false;
    }
    render();
    if (run.status === 'running' || state.executing || eventsError) {
      stopPolling();
      const retryDelay = eventsError ? pollRetryDelay(eventsError instanceof ApiError ? eventsError.status : undefined) : 10000;
      pollTimer = window.setTimeout(() => { void refresh(false); }, retryDelay);
    }
  } catch (error) {
    if (generation !== state.epoch || !state.session || state.run?.run_id !== runId) return;
    if (showErrors || error instanceof ApiError && error.status === 401) state.error = describe(error);
    else state.pollError = pollFailureMessage(error instanceof ApiError ? error.message : undefined);
    render();
    if (state.session && (state.executing || state.run?.status === 'running')) {
      stopPolling(); pollTimer = window.setTimeout(() => { void refresh(false); }, pollRetryDelay(error instanceof ApiError ? error.status : undefined));
    }
  }
}
function provenancePill(provenance: EvidenceProvenance) {
  const meta = PROVENANCE_META[provenance];
  return `<span class="prov-pill ${provenanceClass(provenance)}" data-provenance="${esc(provenance)}" title="${esc(meta.description)}">${esc(meta.label)}</span>`;
}
function capabilityPicker() {
  const groups = targetCapabilities().map(cap => {
    const enabled = capabilityEnabled(cap);
    const note = enabled ? cap.detail : cap.detail;
    return `<div class="capability-row"><div class="capability-head"><strong>${esc(cap.title)}</strong><span class="status-pill ${enabled ? '' : 'muted'}">${enabled ? 'Supported · bounded' : 'Unavailable'}</span></div><p class="component-note">${esc(note)}</p>${enabled ? '' : `<button class="pill-btn" type="button" disabled aria-disabled="true">Unavailable — adapter absent</button>`}</div>`;
  }).join('');
  const sources = SOURCE_OPTIONS.map(s => `<div class="capability-row"><div class="capability-head"><strong>${esc(s.label)}</strong><span class="status-pill ${s.available ? '' : 'muted'}">${s.available ? 'Available' : 'Unavailable'}</span></div><p class="component-note">${esc(s.modeLabel)} — ${esc(s.detail)}${s.available ? '' : ` ${esc(s.unavailableReason || '')}`}</p>${s.available ? '' : `<button class="pill-btn" type="button" disabled aria-disabled="true" title="${esc(s.unavailableReason || 'Unavailable')}">Unavailable</button>`}</div>`).join('');
  return `<div class="capability-list" role="group" aria-label="Target capabilities">${groups}</div><h3>Source options</h3><p class="component-note">Source-assisted means source or docs would be available; black-box means behavior only. Only service-backed options can be chosen — the rest stay disabled with their reason.</p><div class="capability-list" role="group" aria-label="Source options">${sources}</div>`;
}
function showCandidate() {
  const actual = state.orch?.workspace?.candidate;
  if (actual) {
    showDialog('Exact generated candidate', `<p><strong>NON_AI · SCOPE-DERIVED SPECIFICATION</strong></p>
      <p>This is the exact declarative JSON returned by the authorized orchestration engine. It contains route descriptions from the approved scope, not recovered application source, live model output or proof of behavioral equivalence.</p>
      <pre class="scope-json">${esc(JSON.stringify(actual, null, 2))}</pre>
      <p class="component-note">The legacy source_observations_sha256 field in this scope-only control fingerprints the authorized scope, not actual black-box observations.</p>
      <div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Close</button></div>`);
    return;
  }
  const rec = engineState.record;
  const repair = state.verification?.repair;
  if (rec?.compiled) {
    showDialog('Candidate preview', `<p><strong>${esc(rec.compiled.label || 'EVIDENCE_COMPILED')} (NON_AI)</strong> — compiled from recorded observations. Provenance: ${esc(rec.compiled.provenance)}.</p><h3>Compiled routes (source explorer)</h3><ul class="scope-list">${rec.compiled.routes.map(r => `<li><code>${esc(r)}</code> · frozen compiled fact</li>`).join('')}</ul><p class="component-note">Compiled template/method/path are frozen observed facts. Candidate-private files and sealed cases are not exposed. <a href="${engineCandidateUrl(rec.id)}" download>Download candidate spec</a></p><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Close</button></div>`);
    return;
  }
  if (repair) {
    showDialog('Candidate preview', `<p><strong>NON_AI fixture candidate</strong> — only the sanitized lineage the backend exposes is shown; candidate files stay private.</p><h3>Candidate lineage</h3><ol class="lineage">${repair.versions.map(v => `<li>Round ${v.round}: ${v.evaluation.passed}/${v.evaluation.total} passed · <code>${esc(v.candidate_digest.slice(0, 19))}…</code></li>`).join('')}</ol><p>Selected: ${esc(repair.selected_version)} · ${esc(repair.verdict.replaceAll('_', ' '))} · <code>${esc(repair.selected_digest.slice(0, 19))}…</code></p><p class="component-note">No candidate source is downloadable from this interface; use Reports &amp; exports for the integrity bundle.</p><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Close</button></div>`);
    return;
  }
  toast(state.run ? 'Candidate preview is unavailable until verification exposes a lineage for this run.' : 'Run an investigation first — there is no candidate to preview yet.');
}
function outcomeBanner() {
  const outcome = runOutcome(state.run?.status, state.verification?.evaluation ?? state.run?.result?.evaluation);
  if (!state.run) return '';
  const idx = stageIndex(state.run.stage);
  const stages = ['capture', 'organize', 'distill', 'execute'].map((s, i) => `<span class="status-pill ${state.run?.status === 'completed' || i < idx ? '' : i === idx ? 'warn' : 'muted'}">${esc(s)}</span>`).join(' ');
  return `<p class="component-note">Outcome: <strong>${esc(OUTCOME_LABEL[outcome])}</strong>${state.run.stage ? ` · stage ${esc(state.run.stage)}` : ''}</p><p>${stages}</p>`;
}
function compareView() {
  const v = state.verification; const rec = engineState.record;
  const orchCandidate = state.orch?.workspace?.candidate;
  const left = v?.evaluation
    ? `<div class="scoreline"><strong>${v.evaluation.passed} passed</strong><span>${v.evaluation.failed} failed</span><span>${v.evaluation.indeterminate} indeterminate</span><span>${v.evaluation.total} total</span></div>${orchCandidate ? `<p>Candidate <code>${esc(orchCandidate.candidate_id)}</code> \u00b7 ${orchCandidate.routes.length} generated routes. Open Candidate preview for the exact JSON the engine built.</p>` : ''}${v?.repair ? `<p>Selected candidate: ${esc(v.repair.selected_version)} \u00b7 ${esc(v.repair.verdict.replaceAll('_', ' '))}</p>` : ''}`
    : engineState.record?.status === 'completed'
      ? `<p>No hosted investigation selected — your local result is on the right.</p><button class="pill-btn primary" type="button" data-action="library">${icon('folder-open')} Open Your work</button>`
      : `<p>No completed investigation is selected yet.</p><p>Run one real job from the workspace first: choose a supported target, confirm its scope, start the run, then return here.</p><button class="pill-btn primary" type="button" data-action="library">${icon('folder-open')} Open Your work</button>`;
  let right: string;
  if (rec?.status === 'completed' && rec.public_conformance) {
    right = `<p>${esc(engineTargetLabel(rec.target))} rebuild finished. ${rec.verification ? `Held-out verification: <strong>${esc(rec.verification.score || `${rec.verification.passed ?? '—'}/${rec.verification.total ?? '—'}`)}</strong>` : `Public-ladder conformance: <strong>${rec.public_conformance.passed}/${rec.public_conformance.total}</strong>`}</p>${rec.public_conformance.divergences.length ? `<p>Divergences:</p><ul class="scope-list">${rec.public_conformance.divergences.map(d => `<li>${esc(d)}</li>`).join('')}</ul>` : '<p>No divergences on the measured cases.</p>'}${rec.hypotheses?.length ? `<p>Proven behavior:</p><ul class="scope-list">${rec.hypotheses.map(h => `<li>${esc(h)}</li>`).join('')}</ul>` : ''}${rec.unknowns?.length ? `<p>Unknowns (not proven):</p><ul class="scope-list">${rec.unknowns.map(u => `<li>${esc(u)}</li>`).join('')}</ul>` : ''}${rec.model?.mode === 'muse-public-repair' ? `<p><strong>Meta Muse stage:</strong> ${esc(rec.model.outcome || 'unverified')} · ${rec.model.called ? 'model called' : 'no call'} · ${rec.model.accepted ? 'public-gated change accepted' : 'compiler retained'}. No held-out tests used.${museReceiptHtml(rec)}</p>` : ''}<p>Compiled routes: ${rec.compiled ? rec.compiled.routes.map(esc).join(' \u00b7 ') : '-'}</p><div class="response-actions"><a class="pill-btn" href="${engineCandidateUrl(rec.id)}" download>${icon('download')} Download candidate spec</a><a class="pill-btn" href="${engineReportUrl(rec.id)}" download>${icon('file-text')} Download measured report</a><button class="pill-btn" type="button" data-action="${rerunAction(rec)}">${icon('play')} Run again</button></div>`;
  } else if (rec?.status === 'running') {
    right = `<p>${rec.stage === 'muse_public_repair' ? '<strong>Muse is working…</strong> ' : ''}Rebuilding ${esc(engineTargetLabel(rec.target))} now \u00b7 stage: <strong>${esc(rec.stage)}</strong>. This panel updates itself.</p>${(rec.verification || rec.base_url) ? labControlsHtml(rec) : ''}`;
  } else if (rec?.status === 'failed') {
    right = `<p>That rebuild failed: ${esc(rec.error || 'unknown error')}</p><button class="pill-btn primary" type="button" data-action="${rerunAction(rec)}">${icon('play')} Run again</button>`;
  } else if (engineState.status === 'hosted') {
    right = `<p>On this hosted page the rebuild engine runs on your own machine, so no run can start here and nothing is simulated.</p><p>Run <code>second-source serve</code> to rebuild a local API you own, or <code>python scripts/investigation_engine.py</code> for the pinned presets, then open this workspace locally: probe \u2192 compile \u2192 public conformance.</p>`;
  } else if (engineState.status === 'unavailable') {
    right = `<p>The local rebuild engine is not running yet.</p><p>Start <code>second-source serve</code> to rebuild your own local API, or <code>python scripts/investigation_engine.py</code> for the pinned presets, then check again.</p><button class="pill-btn" type="button" data-action="engine-check">${icon('refresh-cw')} Check again</button>`;
  } else if (engineState.status === 'unknown') {
    right = `<p>Checking for the local rebuild engine\u2026</p><button class="pill-btn" type="button" data-action="engine-check">${icon('refresh-cw')} Check again</button>`;
  } else {
    right = museOffered()
      ? `<p>Muse works on every rebuild here, paid from the app's server key (${esc(spendText())}). File Browser and Gitea run deterministic controls; Vikunja and PocketBase get one bounded Muse call each.</p><div class="ux-action-row"><button class="pill-btn primary" type="button" data-action="custom-target">${icon('play')} Rebuild my local API</button></div><div class="ux-action-row"><button class="pill-btn primary" type="button" data-action="engine-run">${icon('sparkles')} Rebuild Vikunja</button><button class="pill-btn" type="button" data-action="engine-run-pb">${icon('sparkles')} Rebuild PocketBase</button><button class="pill-btn" type="button" data-action="engine-run-fb">${icon('play')} Rebuild File Browser</button><button class="pill-btn" type="button" data-action="engine-run-gitea">${icon('play')} Rebuild Gitea</button></div><div class="ux-action-row"><button class="pill-btn" type="button" data-action="capture-link">${icon('link')} Observe a link</button></div>`
      : `<p>Choose a supported reference. The local engine probes, compiles, and evaluates it. Muse is not enabled on this engine, so these are real NON_AI controls; no model is called.</p><div class="ux-action-row"><button class="pill-btn primary" type="button" data-action="custom-target">${icon('play')} Rebuild my local API</button></div><div class="ux-action-row"><button class="pill-btn primary" type="button" data-action="engine-run">${icon('play')} Rebuild Vikunja</button><button class="pill-btn" type="button" data-action="engine-run-pb">${icon('play')} Rebuild PocketBase</button><button class="pill-btn" type="button" data-action="engine-run-fb">${icon('play')} Rebuild File Browser</button><button class="pill-btn" type="button" data-action="engine-run-gitea">${icon('play')} Rebuild Gitea</button></div><div class="ux-action-row"><button class="pill-btn" type="button" data-action="capture-link">${icon('link')} Observe a link</button></div>`;
  }
  return `<section class="single-page ux-page" aria-label="Experiments">
    <p class="ux-page-label">LIVE LOCAL CONTROLS</p><h1>Experiments</h1>
    <p class="ux-page-lead">Two independently executed software controls. Inspect the actual outcomes side by side; no hidden cases or model inference are shown as a live run.</p>
    <div class="ux-two-panels">
      <section><span class="ux-panels-meta">01 / OWNED HTTP TASK WORKFLOW</span><h2>Selected investigation</h2>${left}</section>
      <section><span class="ux-panels-meta">02 / ${esc(engineTargetLabel(rec?.target || "vikunja-v1")).toUpperCase()}</span><h2>Probe → compile → check</h2>${right}</section>
    </div>
    <div class="ux-section"><h2>Inspect what was built</h2><p>Candidate specifications and verification are available only when the real service has returned them.</p>
      <div class="ux-action-row"><button class="pill-btn" data-action="candidate" ${orchCandidate || v?.repair ? "" : "disabled"}>Candidate preview</button><button class="pill-btn" data-action="verification" ${v?.evaluation ? "" : "disabled"}>Verification details</button><button class="pill-btn" data-action="reports">Measured reports</button><a class="pill-btn" target="_blank" rel="noopener noreferrer" href="https://second-source-alpha.vercel.app/experiments/">Explore historical experiments ↗</a></div>
    </div>
  </section>`;
}

function scoreboardHtml() {
  return SCOREBOARD.map(g => `<section class="score-card"><h2>${esc(g.target)}</h2><div class="score-rows">${g.rows.map(r => `<div class="score-row"><span class="score-method">${esc(r.method)}</span><span class="prov-pill">${esc(r.provenance)}</span><span class="score-num">Frozen <strong>${esc(r.frozen)}</strong></span><span class="score-num">Extended <strong>${esc(r.extended)}</strong></span><span class="score-status">${esc(r.status)}</span></div>`).join('')}</div></section>`).join('');
}
function reportsView() {
  const ready = state.run?.status === "completed";
  return `<section class="single-page ux-page" aria-label="Reports">
    <p class="ux-page-label">RESEARCH & EVIDENCE</p><h1>Reports</h1>
    <p class="ux-page-lead">Read independently measured results, inspect their limitations, and export only verified data from your selected run.</p>
    <div class="ux-stat-grid">
      <div class="ux-stat primary"><span>REAL_MODEL · MUSE IN EXPERIMENTS</span><strong>4 targets</strong><small>Muse route reviews gated live: File Browser 7/7 · Gitea 6/6 · Vikunja ladder 19/19 \u00b7 PocketBase live in engine</small></div>
      <div class="ux-stat"><span>NON_AI · OWNED HTTP</span><strong>30 / 30</strong><small>Bounded local control · no model called</small></div>
      <div class="ux-stat"><span>NON_AI · VIKUNJA</span><strong>19 / 19</strong><small>Local public conformance · fresh-reference verified, zero divergences</small></div>
    </div>
    <section class="ux-section"><h2>Research record</h2><p>A detailed external report documents methodologies, actual failures, comparison tables and reproducibility. Scores from unrelated suites are never combined.</p>
      <div class="ux-action-row"><a class="pill-btn primary" target="_blank" rel="noopener noreferrer" href="https://second-source-alpha.vercel.app/reports/">Open detailed reports ↗</a><button class="pill-btn" type="button" data-action="research">Muse ledger evidence</button><button class="pill-btn" type="button" data-action="experiments">Experiments & comparison</button></div>
      <details class="ux-details ux-expand"><summary>Show the full benchmark register</summary>${scoreboardHtml()}</details>
    </section>
    <section class="ux-section"><h2>Selected investigation</h2><p>These exports are generated from your own sanitized service result. They become available only after the run completes.</p>${outcomeBanner()}
      ${ready ? `<div class="ux-action-row"><button class="pill-btn primary" data-action="export">${icon("download")} ZIP integrity bundle</button><button class="pill-btn" data-action="download-md">Report · MD</button><button class="pill-btn" data-action="download-html">Report · HTML</button><button class="pill-btn" data-action="download-json">Report · JSON</button><details class="ux-details ux-expand"><summary>More export formats</summary><div class="ux-action-row"><button class="pill-btn" data-action="download-manifest">Manifest · JSON</button><button class="pill-btn" data-action="download-readme">README · MD</button></div></details></div>` : `<p class="ux-setup">${state.run ? `The selected run is ${esc(state.run.status)}. Exports unlock on completion.` : "No completed investigation selected. Start a supported, authorized run to create exportable evidence."}</p><button class="pill-btn" disabled aria-disabled="true">Exports unavailable</button>`}
      <p class="component-note">ZIP is a backend hash-checked bundle; other formats are generated in this browser from the same sanitized report, with no invented records.</p>
    </section>
  </section>`;
}
function settingsView() {
  return `<section class="single-page"><h1>Settings</h1><dl class="report-meta"><dt>Service</dt><dd>${apiOrigin ? esc(apiOrigin) : 'Not configured for this deployment'}</dd><dt>Account</dt><dd>${state.session ? 'Signed in' : 'Not signed in'}</dd><dt>Connection</dt><dd>${!apiOrigin || !auth ? 'Service not configured' : state.session ? 'Signed in · NON_AI only' : 'Sign in to start'}</dd><dt>Motion</dt><dd>Reduced-motion preference is respected (animations disabled when your system requests it).</dd></dl><div class="response-actions"><button class="pill-btn" data-action="account">${icon('log-in')} Account</button><button class="pill-btn" data-action="clear-notes">${icon('x')} Clear tab notes</button></div><p class="component-note">Notes live only in this browser tab and are cleared on sign-out. No browser setting here can enable real-model or browser/motion execution.</p></section>`;
}
function saveBlob(blob: Blob, name: string) { const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = name; a.click(); window.setTimeout(() => URL.revokeObjectURL(url), 1000); }
async function downloadGenerated(kind: 'md' | 'html' | 'json' | 'manifest' | 'readme') {
  if (!state.run) return;
  const generation = state.epoch; const runId = state.run.run_id;
  try {
    const report = await api.report(runId);
    if (generation !== state.epoch || state.run?.run_id !== runId) return;
    if (report.origin !== 'mock' || report.real !== false) throw new Error('This report has an unsupported origin.');
    const meta = { runId, investigationTitle: state.selected?.title || 'Investigation', generatedFrom: 'GET /v1/runs/{id}/report' };
    const text = kind === 'md' ? buildReportMarkdown(report, meta) : kind === 'html' ? buildReportHtml(report, meta) : kind === 'manifest' ? buildManifest(report, meta) : kind === 'readme' ? buildReadme(report, meta) : JSON.stringify(report, null, 2);
    const type = kind === 'html' ? 'text/html' : kind === 'json' || kind === 'manifest' ? 'application/json' : 'text/markdown';
    const name = kind === 'md' ? 'report.md' : kind === 'html' ? 'report.html' : kind === 'manifest' ? 'manifest.json' : kind === 'readme' ? 'README.md' : 'report.json';
    saveBlob(new Blob([text], { type }), `second-source-${runId}-${name}`);
  } catch (error) { if (generation === state.epoch) setError(error); }
}
function chooseTarget() {
  if (!state.session) { account(); return; }
  if (state.selected) { toast('Start a new investigation to choose another target.'); return; }
  if (!state.targets.length) {
    showDialog('Choose what to investigate', `<p>No supported fixture target is available from this backend right now. Capability status is still shown honestly below; recorded evidence remains available from Research record.</p>${capabilityPicker()}<div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Close</button></div>`);
    return;
  }
  showDialog('Choose what to investigate', `<p>Pick a supported owned fixture. Browser / motion is listed only to state its boundary — it cannot be selected. These two hosted fixtures run without AI inference (NON_AI). For Muse-assisted runs, use the live local engine in Experiments.</p>${capabilityPicker()}<div class="target-options">${state.targets.map(target => `<button class="list-row" type="button" data-target-id="${esc(target.target_id)}">${icon('flask-conical')}<span class="row-main"><strong>${esc(target.label)}</strong><small>${target.target_id === 'owned-ledger-v1' ? 'CLI / fixtures · ledger · 25-case suite' : 'API / professional · loopback HTTP tasks · 30-case suite'} · NON_AI${target.execution_enabled ? '' : ' · execution unavailable'}</small></span></button>`).join('')}</div><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Cancel</button></div>`);
}
function reviewScope() {
  if (!state.session) { account(); return; }
  if (!state.target) { toast('No supported target is available from this backend.'); return; }
  const scope = state.target.scope;
  const http = state.target.target_id === 'owned-http-task-workflow-v1';
  showDialog('Review scope', `<p>Investigate the ${http ? 'owned HTTP task-workflow fixture on loopback' : 'owned ledger fixture'} using the NON_AI control. No external website will be visited and no model call or spending is authorized.</p><ul class="scope-list"><li>${http ? 'Observe scoped task creation, transitions and access rules on the owned local fixture.' : 'Observe the fixture’s add, list, total and remove behavior.'}</li><li>Evaluate a separate scripted candidate against the independent fixture suite.</li><li>Store the run and permitted evidence under your account.</li></ul><details><summary>View exact scope</summary><pre class="scope-json">${esc(JSON.stringify(scope, null, 2))}</pre><p>Scope digest: <code>${esc(state.target.scope_digest)}</code></p></details><label class="check-row"><input type="checkbox" id="scopeConsent"> I confirm this scope and understand the run is NON_AI.</label><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Cancel</button><button class="pill-btn primary" data-action="create">Create investigation</button></div>`);
}
function confirmAuthorization() {
  const item = state.selected; if (!item) return;
  if (!state.target || item.scope_digest !== state.target.scope_digest) { toast('The stored scope differs from the supported scope.'); return; }
  showDialog('Confirm authorization', `<p>Authorize this investigation’s exact scope. This does not start a run.</p><details><summary>View exact scope</summary><pre class="scope-json">${esc(JSON.stringify(item.scope, null, 2))}</pre></details><p class="component-note">Scope digest: <code>${esc(item.scope_digest)}</code></p><label class="check-row"><input type="checkbox" id="scopeConsent"> I authorize this NON_AI fixture scope.</label><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Cancel</button><button class="pill-btn primary" data-action="confirm-authorization">Authorize scope</button></div>`);
}
async function mutate(action: string) {
  if (state.busy) return;
  const generation = state.epoch;
  state.busy = true; state.error = ''; render();
  try {
    if (action === 'create') {
      const checkbox = document.getElementById('scopeConsent') as HTMLInputElement | null;
      if (!checkbox?.checked) { checkbox?.focus(); return; }
      if (!state.target) throw new Error('The supported target is unavailable.');
      // Reuse both key and immutable payload after a lost acknowledgement.
      const pending = JSON.parse(sessionStorage.getItem('ss-create-pending') || 'null') as { key: string; title: string; digest: string } | null;
      if (pending && pending.digest !== state.target.scope_digest) throw new Error('The available scope changed. Resolve the previous request before creating another.');
      const title = pending?.title || (state.messages[0]?.trim().slice(0, 120) || `${state.target.label} investigation`);
      const key = pending?.key || crypto.randomUUID();
      sessionStorage.setItem('ss-create-pending', JSON.stringify({ key, title, digest: state.target.scope_digest }));
      const created = await api.create(title, state.target.scope, key);
      if (generation !== state.epoch) return;
      state.selected = created; state.orch = null;
      try {
        const instruction = (state.messages.join('\n').trim() || title).slice(0, 4000);
        const orch = await api.orchCreate(title, instruction, state.target.target_id, state.target.scope, key);
        await api.orchAuthorize(orch.investigation_id, orch.revision, orch.scope_digest);
        const job = await api.orchEnqueue(orch.investigation_id, (key + '-job'));
        const done = await api.orchExecute(job.job_id);
        const ev = await api.orchEvents(orch.investigation_id);
        if (state.ownerId) sessionStorage.setItem(linkedOrchestrationKey(state.ownerId, created.investigation_id), orch.investigation_id);
        state.orch = { id: orch.investigation_id, workspace: null, events: ev.items };
        void loadOrchestrationEvidence(orch.investigation_id, created.investigation_id, generation);
        toast('Investigation created. Orchestration ' + done.status + ' (' + ev.items.length + ' genuine events). Confirm its scope to continue.');
      } catch (orchError) { toast('Investigation created. Orchestration unavailable: ' + (orchError instanceof Error ? orchError.message : 'unknown error') + '. Confirm its scope to continue.'); }
      if (state.ownerId && !saveNotes(sessionStorage, state.ownerId, created.investigation_id, state.messages)) toast('Notes could not be saved in this tab.');
      sessionStorage.removeItem('ss-create-pending'); sessionStorage.setItem('ss-selected-investigation', state.selected.investigation_id);
      state.view = 'conversation'; closeDialog();
      if (created.scope_digest !== state.target.scope_digest) throw new Error('The stored scope differs from the reviewed scope. Do not authorize it; contact an operator.');
      const items = await allPages(after => api.investigations(after));
      if (generation !== state.epoch) return;
      state.investigations = items.sort((a, b) => b.created_at.localeCompare(a.created_at)); toast('Investigation created. Confirm its scope to continue.');
    } else if (action === 'confirm-authorization') {
      const checkbox = document.getElementById('scopeConsent') as HTMLInputElement | null;
      if (!checkbox?.checked) { checkbox?.focus(); return; }
      if (!state.selected) return;
      const authorized = await api.authorize(state.selected); if (generation !== state.epoch) return;
      state.selected = authorized; closeDialog(); toast('Scope authorized.');
    } else if (action === 'queue') {
      if (!state.selected || state.executing) return;
      const storageKey = `ss-queue-key:${state.selected.investigation_id}`;
      const key = sessionStorage.getItem(storageKey) || crypto.randomUUID(); sessionStorage.setItem(storageKey, key);
      const queued = await api.queue(state.selected.investigation_id, key); if (generation !== state.epoch) return;
      if (state.run?.run_id !== queued.run_id) {
        state.events = []; state.verification = null; state.pollError = ''; state.executionError = null;
        state.uncertain = sessionStorage.getItem(`ss-execution-uncertain:${queued.run_id}`) === '1';
        state.actionUncertain = sessionStorage.getItem(`ss-action-uncertain:${queued.run_id}`);
      }
      state.run = queued; sessionStorage.removeItem(storageKey); toast('Run queued.');
    } else if (action === 'cancel') {
      if (!state.run) return;
      const actionKey = `ss-action-uncertain:${state.run.run_id}`; sessionStorage.setItem(actionKey, 'cancel'); state.actionUncertain = 'cancel';
      const cancelled = await api.cancel(state.run); if (generation !== state.epoch) return;
      sessionStorage.removeItem(actionKey); state.actionUncertain = null; if (state.run && acceptsRunRevision(state.run, cancelled)) state.run = cancelled; await refresh(false); if (generation === state.epoch) toast('Cancellation requested.');
    } else if (action === 'reconcile') {
      if (!state.run) return;
      const actionKey = `ss-action-uncertain:${state.run.run_id}`; sessionStorage.setItem(actionKey, 'reconcile'); state.actionUncertain = 'reconcile';
      const reconciled = await api.reconcile(state.run); if (generation !== state.epoch) return;
      sessionStorage.removeItem(actionKey); state.actionUncertain = null; if (state.run && acceptsRunRevision(state.run, reconciled)) state.run = reconciled; await refresh(false); if (generation === state.epoch) toast('Run status checked.');
    }
  } catch (error) { if (generation === state.epoch) { state.error = describe(error); render(); } }
  finally { if (generation === state.epoch) { state.busy = false; render(); } }
}
async function execute() {
  if (!state.run || !state.selected || !state.target?.execution_enabled || state.selected.scope_digest !== state.target.scope_digest || state.executing || state.uncertain) return;
  const run = state.run; const generation = state.epoch;
  state.executing = true; state.uncertain = true; sessionStorage.setItem(`ss-execution-uncertain:${run.run_id}`, '1'); render();
  pollTimer = window.setTimeout(() => { void refresh(false); }, 1000);
  try {
    const result = await api.execute(run);
    if (generation !== state.epoch || !state.run || state.run.run_id !== run.run_id) return;
    if (acceptsRunRevision(state.run, result)) state.run = result;
    if (state.run.status !== 'queued' && state.run.status !== 'running') { sessionStorage.removeItem(`ss-execution-uncertain:${run.run_id}`); state.uncertain = false; }
  } catch (error) {
    if (generation === state.epoch && state.run?.run_id === run.run_id) {
      if (error instanceof ApiError && executionDefinitelyRefused(error.status, error.code)) {
        sessionStorage.removeItem(`ss-execution-uncertain:${run.run_id}`); state.uncertain = false;
      }
      state.error = describe(error);
      if (error instanceof ApiError && error.uncertain) state.executionError = { runId: run.run_id, message: state.error };
      render();
    }
  } finally {
    if (generation === state.epoch && state.run?.run_id === run.run_id) {
      state.executing = false; await refresh(false);
      render();
    }
  }
}
function showVerification() {
  const v = state.verification;
  if (!v?.evaluation) { toast('Verification is not available for this run.'); return; }
  const e = v.evaluation;
  const repair = v.repair;
  showDialog('Independent verification', `<p><strong>NON_AI fixture comparison</strong> · not a genuine model score.</p><div class="scoreline"><strong>${e.passed} passed</strong><span>${e.failed} failed</span><span>${e.indeterminate} indeterminate</span><span>${e.total} total</span></div>${repair ? `<h3>Candidate lineage</h3><p>Selected: ${esc(repair.selected_version)} · ${esc(repair.verdict.replaceAll('_', ' '))}</p><ol class="lineage">${repair.versions.map(version => `<li>Round ${version.round}: ${version.evaluation.passed}/${version.evaluation.total} passed · ${esc(version.candidate_digest.slice(0, 19))}…</li>`).join('')}</ol>${state.target?.target_id === 'owned-http-task-workflow-v1' ? '<p class="component-note">This deterministic repair control uses previously collected active evidence; it does not show AI independently discovering a fix.</p>' : ''}` : '<p>Repair history is unavailable.</p>'}<p class="component-note">Candidate files, detailed observations and sealed evaluator cases are not available in this interface.</p><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Close</button></div>`);
}
function vikunjaSection() {
  const record = vikunjaRecord();
  if (!record) {
    return `<h3>Vikunja professional benchmark</h3><p role="status">Recorded Vikunja evidence is unavailable in this build. No score is shown rather than a fabricated one. The sanitized summary is missing or failed validation.</p>`;
  }
  const meta = record.metaArms;
  const metaBlock = meta
    ? `<h3>Vikunja professional benchmark - <span class="evidence-label">REAL_MODEL</span> ${provenancePill('model-authored')}</h3><p>${esc(record.benchmark)}. Model: <strong>${esc(meta.model)}</strong> (Meta Muse Spark), ${meta.callsTotal} recorded calls, packet digests matched. Provenance is shown per row: model-authored candidates and evidence-compiled (NON_AI) output are never merged.</p><table class="evidence-table"><caption class="sr-only">Muse Vikunja arms</caption><thead><tr><th scope="col">Arm</th><th scope="col">Condition</th><th scope="col">Provenance</th><th scope="col">Status</th><th scope="col">Held-out</th></tr></thead><tbody>${meta.arms.map(arm => `<tr><th scope="row">${esc(arm.arm)}</th><td>${esc(arm.condition)}</td><td>${provenancePill(arm.provenance)}</td><td><span class="status-pill">Scored</span></td><td>${esc(metaArmScoreText(arm))}</td></tr>`).join('')}</tbody></table><p class="component-note">Provider failures are unscored and are never reported as 0/6.</p>`
    : `<h3>Vikunja professional benchmark - <span class="evidence-label">REAL_MODEL</span></h3><p role="status">Recorded Muse arms are unavailable in this build; no model score is shown.</p>`;
  const compiled = record.compiled;
  const compiledBlock = compiled.status === 'available'
    ? `<p>Compiled deterministically from recorded observations. Artifact: <code>${esc(compiled.artifact)}</code></p><div class="scoreline"><strong>${compiled.passed} passed</strong><span>${compiled.total} total</span><span>${esc(compiledScoreText(compiled))}</span></div><dl class="report-meta"><dt>Compiled artifact SHA-256</dt><dd><code>${esc(compiled.artifactSha256)}</code></dd></dl>`
    : `<p role="status"><span class="status-pill muted">Pending</span> ${esc(compiled.reason)} State: ${esc(compiledScoreText(compiled))}.</p>`;
  return `${metaBlock}<h3>Oracle control - <span class="evidence-label">NON_AI</span> ${provenancePill(record.oracle.provenance)}</h3><p>${esc(record.oracle.description)}</p><div class="scoreline"><strong>${record.oracle.passed} passed</strong><span>${record.oracle.total} total</span><span>NON_AI control - never an AI result</span></div><dl class="report-meta"><dt>Interpreter SHA-256</dt><dd><code>${esc(record.interpreterSha256)}</code></dd><dt>Evaluator SHA-256</dt><dd><code>${esc(record.evaluatorSha256)}</code></dd><dt>Held-out suite SHA-256</dt><dd><code>${esc(record.heldOutSha256)}</code></dd></dl><h3>Compiled evidence - <span class="evidence-label">EVIDENCE_COMPILED</span> <span class="evidence-label">NON_AI</span> ${provenancePill(compiled.provenance)}</h3>${compiledBlock}<h3>Limitations</h3><ul class="scope-list"><li>Scores on this benchmark are not comparable to the 14/25 ledger score: different target, suite and denominator.</li><li>Contamination caveat: Vikunja is popular open source; a good score may reflect reconstruction plus possible recall.</li><li>Compiled 6/6 is deterministic transcription of public observations (NON_AI), not a model result.</li></ul>`;
}
function showResearch() {
  const ledger = HISTORICAL_LEDGER;
  showDialog('Genuine evidence records', `<p>This is a previously recorded research result, not an investigation run from this application. Starting genuine model inference is not available here. Labels are exact: <span class="evidence-label">REAL_MODEL</span> and <span class="evidence-label">NON_AI</span> are never interchangeable, and scores across targets are not comparable.</p><h3>Historical ledger — <span class="evidence-label">REAL_MODEL</span> ${provenancePill(ledger.provenance)}</h3><p>An admitted candidate generated by <strong>${esc(ledger.model)}</strong>, evaluated on the independent frozen ledger suite.</p><div class="scoreline"><strong>${ledger.passed} passed</strong><span>${ledger.failed} failed</span><span>${ledger.indeterminate} indeterminate</span><span>${ledger.total} total</span></div><p>${esc(ledger.note)}</p><dl class="report-meta"><dt>Candidate SHA-256</dt><dd><code>${esc(ledger.candidateSha256)}</code></dd><dt>Evaluation suite SHA-256</dt><dd><code>${esc(ledger.suiteSha256)}</code></dd></dl><p>No genuine repair was performed. This result does not establish general equivalence.</p><h3>Separate NON_AI ledger control</h3><p>A local deterministic mock test recorded 22 passed, 3 failed and 0 indeterminate out of 25. It is <span class="evidence-label">NON_AI</span>: not a Meta-generated candidate or a live result from this application. These figures are not a fair performance comparison.</p><p><a href="https://github.com/Ankit6149/second-source/issues/25#issuecomment-6547391799" target="_blank" rel="noopener noreferrer">Read the research review and limitations</a></p>${vikunjaSection()}<p><a href="https://github.com/Ankit6149/second-source/issues/25#issuecomment-6594846181" target="_blank" rel="noopener noreferrer">Read the product integration contract (issue #25)</a></p><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Close</button></div>`);
}
async function showReport() {
  if (!state.run) return;
  const generation = state.epoch; const runId = state.run.run_id;
  try {
    const report = await api.report(runId);
    if (generation !== state.epoch || state.run?.run_id !== runId) return;
    if (report.origin !== 'mock' || report.real !== false) throw new Error('This report has an unsupported origin.');
    const evaluation = report.evaluation;
    const counts = evaluation && typeof evaluation === 'object' ? evaluation as Record<string, unknown> : null;
    const validCounts = counts && ['passed', 'failed', 'indeterminate', 'total'].every(key => Number.isSafeInteger(counts[key]) && (counts[key] as number) >= 0)
      && (counts.passed as number) + (counts.failed as number) + (counts.indeterminate as number) === counts.total;
    const labels: Record<string, string> = { scope_digest: 'Authorized scope', suite_digest: 'Evaluation suite', spec_digest: 'Candidate specification', approved_context_digest: 'Approved context', plan_digest: 'Plan' };
    const digests = Object.entries(labels).flatMap(([key, label]) => {
      const value = report[key];
      return typeof value === 'string' && /^(?:sha256:)?[a-f0-9]{64}$/.test(value) ? [`<dt>${label}</dt><dd><code>${esc(value)}</code></dd>`] : [];
    }).join('');
    showDialog('Sanitized report', `<p><strong>NON_AI fixture result.</strong> This report is produced by the backend and does not represent a genuine model reconstruction.</p>${validCounts ? `<div class="scoreline"><strong>${counts.passed} passed</strong><span>${counts.failed} failed</span><span>${counts.indeterminate} indeterminate</span><span>${counts.total} total</span></div>` : '<p>Evaluation counts are unavailable.</p>'}${digests ? `<h3>Provenance</h3><dl class="report-meta">${digests}</dl>` : '<p>Provenance digests are unavailable.</p>'}<p class="component-note">These counts cover only the independent fixture suite. Detailed cases and mismatch explanations are not exposed by this API.</p><details><summary>View sanitized report data</summary><pre class="scope-json">${esc(JSON.stringify(report, null, 2))}</pre></details><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Close</button></div>`);
  }
  catch (error) { if (generation === state.epoch) setError(error); }
}
async function downloadOrchestrationArtifact(artifactId: string) {
  const evidence = state.orch;
  const artifact = evidence?.workspace?.artifacts.find(a => a.artifact_id === artifactId);
  if (!evidence || !artifact || !state.session) return;
  const generation = state.epoch;
  try {
    const blob = await api.orchArtifact(evidence.id, artifactId);
    if (generation !== state.epoch || state.orch?.id !== evidence.id) return;
    saveBlob(blob, artifact.name);
  } catch (error) {
    if (generation === state.epoch) setError(error);
  }
}

async function downloadExport() {
  if (!state.run) return;
  const generation = state.epoch; const runId = state.run.run_id;
  try { const blob = await api.export(runId); if (generation !== state.epoch || state.run?.run_id !== runId) return; const url = URL.createObjectURL(blob); const link = document.createElement('a'); link.href = url; link.download = `second-source-${runId}.zip`; link.click(); window.setTimeout(() => URL.revokeObjectURL(url), 1000); }
  catch (error) { if (generation === state.epoch) setError(error); }
}

document.addEventListener('click', event => {
  const target = event.target instanceof Element ? event.target.closest<HTMLElement>('[data-action],[data-investigation],[data-suggestion],[data-target-id]') : null;
  if (!target) return;
  // A mobile navigation choice should reveal its destination immediately,
  // without leaving the sidebar overlay covering the newly rendered view.
  if (sidebarMedia.matches && target.closest('.side-nav, #history')) {
    el('shell').classList.remove('mobile-open');
    syncSidebar();
    el('main').focus();
  }
  if (target.dataset.targetId) {
    const chosen = state.targets.find(item => item.target_id === target.dataset.targetId);
    if (chosen && !state.selected) { state.target = chosen; reviewScope(); }
    return;
  }
  if (target.dataset.investigation) { void openInvestigation(target.dataset.investigation); return; }
  if (target.dataset.suggestion) { state.draft = target.dataset.suggestion; sessionStorage.setItem('ss-product-draft', state.draft); render(); const input = el<HTMLTextAreaElement>('promptInput'); input?.dispatchEvent(new Event('input', { bubbles: true })); input?.focus(); return; }
  const action = target.dataset.action;
  if (action === 'download-orch-artifact' && target.dataset.artifactId) { void downloadOrchestrationArtifact(target.dataset.artifactId); return; }
  if (action === 'new') { ++state.epoch; stopPolling(); state.executing = false; state.busy = false; state.view = 'home'; state.selected = null; state.run = null; state.events = []; state.verification = null; state.orch = null; state.messages = []; state.pollError = ''; state.executionError = null; state.uncertain = false; state.actionUncertain = null; sessionStorage.removeItem('ss-selected-investigation'); render(); }
  else if (action === 'back') { state.view = viewTrail.pop() ?? 'home'; lastRenderedView = state.view; render(); }
  else if (action === 'home') { state.view = 'home'; render(); }
  else if (action === 'library') { state.view = 'library'; render(); }
  else if (action === 'account') account();
  else if (action === 'sign-in') { void signIn().catch(setError); }
  else if (action === 'sign-out') { const owner = state.ownerId; void signOut().then(() => { if (owner) clearOwnerNotes(sessionStorage, owner); sessionStorage.removeItem('ss-selected-investigation'); sessionStorage.removeItem('ss-create-pending'); sessionStorage.removeItem('ss-product-draft'); state.draft = ''; state.messages = []; closeDialog(); }).catch(setError); }
  else if (action === 'select-target' || action === 'review-scope') chooseTarget();
  else if (action === 'authorize') confirmAuthorization();
  else if (action === 'create' || action === 'confirm-authorization' || action === 'queue' || action === 'cancel' || action === 'reconcile') void mutate(action);
  else if (action === 'execute') void execute();
  else if (action === 'refresh') void refresh();
  else if (action === 'engine-check') void refreshEngine();
  else if (action === 'lab-pause') void labControl('pause');
  else if (action === 'lab-resume') void labControl('resume');
  else if (action === 'lab-cancel') void labControl('cancel');
  else if (action === 'lab-approve') void labControl('approve', target.dataset.step);
  else if (action === 'lab-approve-all') void labControl('approve_all');
  else if (action === 'engine-run') void runEngineInvestigation();
  else if (action === 'engine-run-muse') void runEngineInvestigation('vikunja-v1');
  else if (action === 'engine-confirm-muse') { closeDialog(); void runEngineInvestigation('vikunja-v1', 'muse-repair'); }
  else if (action === 'engine-run-pb-muse') void runEngineInvestigation('pocketbase-v1');
  else if (action === 'engine-confirm-pb-muse') { closeDialog(); void runEngineInvestigation('pocketbase-v1', 'muse-repair'); }
  else if (action === 'engine-run-fb') void runEngineInvestigation('filebrowser-v1');
  else if (action === 'engine-run-gitea') void runEngineInvestigation('gitea-v1');
  else if (action === 'engine-run-pb') void runEngineInvestigation('pocketbase-v1');
  else if (action === 'custom-target') customTargetDialog(findLoopbackBaseUrl(state.draft));
  else if (action === 'custom-confirm') void doCustomRun();
  else if (action === 'custom-rerun') { if (engineState.lastGeneric) void runGenericInvestigation(engineState.lastGeneric); else customTargetDialog(engineState.record?.base_url || ''); }
  else if (action === 'capture-link') captureDialog();
  else if (action === 'capture-confirm') void doCapture();
  else if (action === 'engine-always') { closeDialog(); try { localStorage.setItem('ss-muse-always', '1'); } catch { /* private mode */ } void runEngineInvestigation(engineState.pendingTarget || 'vikunja-v1', 'muse-repair', true); }
  else if (action === 'engine-once') { closeDialog(); void runEngineInvestigation(engineState.pendingTarget || 'vikunja-v1', 'muse-repair', true); }
  else if (action === 'engine-never') { closeDialog(); void runEngineInvestigation(engineState.pendingTarget || 'vikunja-v1', 'none', true); }
  else if (action === 'candidate') showCandidate();
  else if (action === 'compare' || action === 'experiments') { state.view = 'compare'; render(); }
  else if (action === 'reports') { state.view = 'reports'; render(); }
  else if (action === 'settings') { state.view = 'settings'; render(); }
  else if (action === 'clear-notes') { state.messages = []; state.draft = ''; sessionStorage.removeItem('ss-product-draft'); if (state.ownerId) clearOwnerNotes(sessionStorage, state.ownerId); toast('Tab notes cleared.'); render(); }
  else if (action === 'download-md') void downloadGenerated('md');
  else if (action === 'download-html') void downloadGenerated('html');
  else if (action === 'download-json') void downloadGenerated('json');
  else if (action === 'download-manifest') void downloadGenerated('manifest');
  else if (action === 'download-readme') void downloadGenerated('readme');
  else if (action === 'verification') showVerification();
  else if (action === 'research') showResearch();
  else if (action === 'report') void showReport();
  else if (action === 'export') void downloadExport();
  else if (action === 'close-dialog') closeDialog();
  else if (action === 'dismiss-error') { state.error = ''; render(); }
  else if (action === 'sample-toast') toast('Component example');
  else if (action === 'sample-dialog') showDialog('Dialog example', '<p>This is a component example.</p><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Close</button></div>');
});
function museContext(index: number): string {
  const parts: string[] = [];
  const t = engineState.record ? engineTargetLabel(engineState.record.target) : (state.target ? state.target.label : '');
  if (t) parts.push(`Local target in view: ${t}.`);
  if (index > 0) {
    const prev = state.messages[index - 1];
    const prevReply = state.muse.replies[index - 1];
    if (prev) parts.push(`Previous user note: ${prev.slice(0, 500)}`);
    if (prevReply) parts.push(`Previous Muse reply: ${prevReply.text.slice(0, 500)}`);
  }
  return parts.join('\n');
}
async function museAnswer(index: number, text: string) {
  if (!museOffered() || engineState.status !== 'available') return;
  state.muse.pending = true; render();
  try {
    const res = await requestAssist(text, museContext(index));
    state.muse.replies[index] = { text: res.reply, cost: res.receipt?.estimated_cost_usd ?? null };
  } catch (error) {
    state.muse.replies[index] = { text: `Muse could not answer (${error instanceof Error ? error.message : 'unknown error'}). Your note is still saved in this tab.`, cost: null };
  } finally {
    state.muse.pending = false; render();
  }
}
function museBlanketConsent(target: string) {
  engineState.pendingTarget = target;
  showDialog('Muse works on every rebuild', `<p>Rebuilds always use Muse when the engine offers it: one bounded call (max $0.50), kept only if fresh public conformance improves. Spend comes from the app's server key (${esc(spendText())}).</p><div class="dialog-actions"><button class="pill-btn" data-action="engine-never">${icon('play')} Just deterministic</button><button class="pill-btn" data-action="engine-once">${icon('sparkles')} Muse this once</button><button class="pill-btn primary" data-action="engine-always">${icon('check')} Always use Muse</button></div>`, 'muse-always');
}
function captureDialog() {
  showDialog('Observe a public link', `<p>Fetch one public page (GET only, 256KB cap, no logins) and inspect what it exposes. Rebuilds stay limited to the four local engine targets — a link is observed, never rebuilt.</p><p><input id="captureUrl" type="url" inputmode="url" placeholder="https://example.com" maxlength="2048" style="width:100%"></p><label class="check-row"><input type="checkbox" id="capturePermission"> I have permission to fetch this public link.</label><label class="check-row"><input type="checkbox" id="captureSummarize" checked> Ask Muse to summarize it (~$0.01, app key).</label><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Cancel</button><button class="pill-btn primary" data-action="capture-confirm">Capture</button></div>`, 'capture-link');
}
async function doCapture() {
  const url = (document.getElementById('captureUrl') as HTMLInputElement | null)?.value.trim() || '';
  const permission = (document.getElementById('capturePermission') as HTMLInputElement | null)?.checked === true;
  const summarize = (document.getElementById('captureSummarize') as HTMLInputElement | null)?.checked !== false;
  if (!url) { toast('Enter a link first.'); return; }
  if (!permission) { toast('Confirm you have permission to fetch that link.'); return; }
  if (engineState.status === 'hosted' || engineState.status === 'unknown') { toast('Start the local engine first.'); return; }
  showDialog('Observing link', `<p role="status">Contacting ${esc(url)}…</p>`, 'capture-link');
  try {
    const res: CaptureResult = await requestCapture(url, true, summarize);
    const s = res.surface;
    const surface = s.kind === 'json' ? `JSON surface: ${esc(((s.keys as string[] | undefined) || []).join(', ') || `${s.array_len ?? 0} items`)}` : s.kind === 'html' ? `Page “${esc(s.title || 'untitled')}”: ${esc(s.forms)} forms · ${esc(s.links)} links · ${esc(s.inputs)} inputs` : 'Non-HTML, non-JSON content.';
    showDialog('Link observed', `<p><strong>${esc(res.host)}</strong> · HTTP ${esc(res.status)} · ${esc(res.size_bytes)} bytes.</p><p>${surface}</p>${res.summary ? `<p><span class="prov-pill prov-model-authored">Muse</span> ${esc(res.summary)}</p>` : summarize ? '<p class="component-note">Muse summary unavailable (AI off, capped, or failed); the observed surface above still stands.</p>' : ''}<p class="component-note">${esc(res.note)}</p><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Close</button></div>`, 'capture-link');
  } catch (error) {
    showDialog('Link refused', `<p>${esc(error instanceof Error ? error.message : 'unknown error')}</p><div class="dialog-actions"><button class="pill-btn" data-action="close-dialog">Close</button></div>`, 'capture-link');
  }
}
document.addEventListener('submit', event => {
  if (!(event.target instanceof HTMLFormElement) || event.target.id !== 'composer') return;
  event.preventDefault(); const input = el<HTMLTextAreaElement>('promptInput'); const text = input.value.trim(); if (!text) { input.focus(); return; }
  if (text.length > 4000 || state.messages.length >= 100) {
    state.error = text.length > 4000 ? 'Keep each note within 4,000 characters.' : 'This tab can hold up to 100 notes. Start a new investigation to continue.';
    render(); input.focus(); return;
  }
  state.error = ''; const myIndex = state.messages.length; state.messages.push(text); state.draft = ''; sessionStorage.removeItem('ss-product-draft'); state.view = 'conversation';
  if (state.ownerId && state.selected && !saveNotes(sessionStorage, state.ownerId, state.selected.investigation_id, state.messages)) toast('Notes could not be saved in this tab.');
  void museAnswer(myIndex, text);
  render();
  el<HTMLTextAreaElement>('promptInput').focus(); el('scrollArea').scrollTop = el('scrollArea').scrollHeight;
});
document.addEventListener('input', event => {
  if (!(event.target instanceof HTMLTextAreaElement) || event.target.id !== 'promptInput') return;
  const input = event.target; state.draft = input.value; sessionStorage.setItem('ss-product-draft', state.draft);
  input.style.height = 'auto'; input.style.height = `${Math.min(input.scrollHeight, 180)}px`;
  const html = detectionHtml(input.value); const detection = el('detection'); detection.hidden = !html;
  detection.innerHTML = html; renderIcons();
});
document.addEventListener('keydown', event => {
  if (event.target instanceof HTMLTextAreaElement && event.target.id === 'promptInput' && event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault(); el<HTMLFormElement>('composer').requestSubmit();
  }
});
const sidebarMedia = matchMedia('(max-width: 760px)');
function syncSidebar() {
  const shell = el('shell');
  const expanded = sidebarMedia.matches ? shell.classList.contains('mobile-open') : !shell.classList.contains('sidebar-collapsed');
  el('sidebar').inert = !expanded;
  el('toggleSide').setAttribute('aria-expanded', String(expanded));
}
el('toggleSide').addEventListener('click', () => { const shell = el('shell'); shell.classList.toggle(sidebarMedia.matches ? 'mobile-open' : 'sidebar-collapsed'); syncSidebar(); });
for (const id of ['closeSide', 'mobileScrim']) el(id).addEventListener('click', () => { const focusedInside = el('sidebar').contains(document.activeElement); const shell = el('shell'); if (sidebarMedia.matches) shell.classList.remove('mobile-open'); else shell.classList.add('sidebar-collapsed'); syncSidebar(); if (focusedInside) el('toggleSide').focus(); });
sidebarMedia.addEventListener('change', syncSidebar); syncSidebar();
el<HTMLDialogElement>('dialog').addEventListener('close', () => { if (currentDialogReturn?.isConnected) currentDialogReturn.focus(); else el('main').focus(); });
state.view = 'home';
render(); observeSession(session => { void hydrate(session); }); void refreshEngine();

