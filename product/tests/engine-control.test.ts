import assert from 'node:assert/strict';
import test from 'node:test';
import { buildGenericInvestigationBody, controlEngineInvestigation, getEngineEvents } from '../src/engine.ts';

test('generic investigation body carries approval requirement when set', () => {
  assert.deepEqual(
    buildGenericInvestigationBody({
      base_url: 'http://127.0.0.1:8000', require_approval_for_mutations: true,
    }),
    { base_url: 'http://127.0.0.1:8000', require_approval_for_mutations: true });
});

test('controlEngineInvestigation posts interactive commands', async () => {
  const original = globalThis.fetch;
  let seenUrl = '';
  let seenBody = '';
  globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    seenUrl = String(input);
    seenBody = String(init?.body || '');
    return new Response(JSON.stringify({
      id: 'inv-9', control: { command: 'run', approved: ['create_a'] },
    }), { status: 200 });
  };
  try {
    const result = await controlEngineInvestigation('inv-9', 'approve', 'create_a');
    assert.equal(seenUrl, 'http://127.0.0.1:8765/engine/v1/investigations/inv-9/control');
    assert.deepEqual(JSON.parse(seenBody), { command: 'approve', step: 'create_a' });
    assert.deepEqual(result.control.approved, ['create_a']);
  } finally {
    globalThis.fetch = original;
  }
});

test('getEngineEvents returns the timeline list', async () => {
  const original = globalThis.fetch;
  globalThis.fetch = async () => new Response(JSON.stringify({
    events: [{ ts: 't', kind: 'step_observed', name: 'create_a', status: 201 }],
  }), { status: 200 });
  try {
    const events = await getEngineEvents('inv-9');
    assert.equal(events.length, 1);
    assert.equal(events[0].kind, 'step_observed');
  } finally {
    globalThis.fetch = original;
  }
});
