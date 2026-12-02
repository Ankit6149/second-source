import assert from 'node:assert/strict';
import test from 'node:test';
import { buildGenericInvestigationBody, checkEngine, controlEngineInvestigation, createGenericInvestigation, engineCandidateUrl, engineTargetLabel, findLoopbackBaseUrl, getEngineEvents, validatedLoopbackBaseUrl } from '../src/engine.ts';

test('engine candidate URL targets the local engine and encodes the id', () => {
  assert.equal(
    engineCandidateUrl('inv-abc 123'),
    'http://127.0.0.1:8765/engine/v1/investigations/inv-abc%20123/candidate');
});

test('checkEngine reports unavailable when the engine is offline', async () => {
  const original = globalThis.fetch;
  globalThis.fetch = async () => { throw new Error('offline'); };
  try {
    assert.equal(await checkEngine(), false);
  } finally {
    globalThis.fetch = original;
  }
});

test('generic investigation body carries only the fields the caller set', () => {
  assert.deepEqual(
    buildGenericInvestigationBody({ base_url: 'http://127.0.0.1:8000' }),
    { base_url: 'http://127.0.0.1:8000' });
  assert.deepEqual(
    buildGenericInvestigationBody({
      base_url: 'http://127.0.0.1:8000/api', name: 'notes',
      allowed_paths: ['/**'], reset_path: '/__reset__',
      model_patch: false, run_immediately: true,
    }),
    {
      base_url: 'http://127.0.0.1:8000/api', name: 'notes',
      allowed_paths: ['/**'], reset_path: '/__reset__',
      model_patch: false, run_immediately: true,
    });
  assert.deepEqual(
    buildGenericInvestigationBody({ base_url: 'http://127.0.0.1:8000', allowed_paths: [] }),
    { base_url: 'http://127.0.0.1:8000' });
});

test('createGenericInvestigation posts the generic body to the local engine', async () => {
  const original = globalThis.fetch;
  let seenUrl = '';
  let seenInit: RequestInit | undefined;
  globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    seenUrl = String(input);
    seenInit = init;
    return new Response(JSON.stringify({ id: 'inv-1', status: 'running' }), { status: 202 });
  };
  try {
    const record = await createGenericInvestigation({
      base_url: 'http://127.0.0.1:8000', allowed_paths: ['/**'], reset_path: '/__reset__',
    });
    assert.equal(record.id, 'inv-1');
    assert.equal(seenUrl, 'http://127.0.0.1:8765/engine/v1/investigations');
    assert.equal(seenInit?.method, 'POST');
    assert.deepEqual(JSON.parse(String(seenInit?.body)), {
      base_url: 'http://127.0.0.1:8000', allowed_paths: ['/**'], reset_path: '/__reset__',
    });
  } finally {
    globalThis.fetch = original;
  }
});

test('engineTargetLabel keeps pinned labels and never calls a custom target Vikunja', () => {
  assert.equal(engineTargetLabel('vikunja-v1'), 'Vikunja v2.4.0');
  assert.equal(engineTargetLabel('pocketbase-v1'), 'PocketBase v0.28.4');
  assert.equal(engineTargetLabel('filebrowser-v1'), 'File Browser v2.63.23');
  assert.equal(engineTargetLabel('gitea-v1'), 'Gitea 1.22.6');
  assert.equal(engineTargetLabel('my-notes-api', 'http://127.0.0.1:8000'), 'my-notes-api');
  assert.equal(engineTargetLabel('generic-http', 'http://127.0.0.1:8000'), 'http://127.0.0.1:8000');
  assert.equal(engineTargetLabel('custom-api', 'http://127.0.0.1:8000'), 'http://127.0.0.1:8000');
  assert.equal(engineTargetLabel('generic-http'), 'Custom local API');
  assert.equal(engineTargetLabel(''), 'Custom local API');
  assert.equal(engineTargetLabel(undefined, undefined), 'Custom local API');
});

test('validatedLoopbackBaseUrl allows a path but only on loopback', () => {
  assert.equal(validatedLoopbackBaseUrl('http://127.0.0.1:8000'), 'http://127.0.0.1:8000');
  assert.equal(validatedLoopbackBaseUrl(' http://localhost:5173/api/ '), 'http://localhost:5173/api');
  assert.equal(validatedLoopbackBaseUrl('http://[::1]:8000/v1'), 'http://[::1]:8000/v1');
  assert.equal(validatedLoopbackBaseUrl('https://example.com/api'), '');
  assert.equal(validatedLoopbackBaseUrl('http://192.168.1.5:8000'), '');
  assert.equal(validatedLoopbackBaseUrl('http://user:pass@127.0.0.1:8000'), '');
  assert.equal(validatedLoopbackBaseUrl('http://127.0.0.1:8000?x=1'), '');
  assert.equal(validatedLoopbackBaseUrl('not a url'), '');
});

test('findLoopbackBaseUrl extracts a loopback URL from free text only', () => {
  assert.equal(findLoopbackBaseUrl('rebuild http://127.0.0.1:8000/api please'), 'http://127.0.0.1:8000/api');
  assert.equal(findLoopbackBaseUrl('see https://example.com/docs'), '');
  assert.equal(findLoopbackBaseUrl('no link here'), '');
});

test('checkEngine reports available only on an ok health payload', async () => {
  const original = globalThis.fetch;
  globalThis.fetch = async () => new Response(JSON.stringify({ ok: true }), { status: 200 });
  try {
    assert.equal(await checkEngine(), true);
  } finally {
    globalThis.fetch = original;
  }
  globalThis.fetch = async () => new Response(JSON.stringify({ ok: false }), { status: 200 });
  try {
    assert.equal(await checkEngine(), false);
  } finally {
    globalThis.fetch = original;
  }
});
