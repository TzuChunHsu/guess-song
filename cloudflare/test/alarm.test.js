// A room whose alarm could not be saved tries again on its next schedule, instead of believing an alarm
// is set and never timing out its players or closing. Runs the Room class directly with a fake storage;
// no local Worker needed.
//   node --test test/alarm.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { register } from 'node:module';

// worker.js imports 'cloudflare:workers', which only exists inside Workers: hand it a bare base class.
const stub = 'export class DurableObject { constructor(ctx, env) { this.ctx = ctx; this.env = env; } }';
const hooks = `export async function resolve(s, c, next) {
  return s === 'cloudflare:workers' ? { url: 'data:text/javascript,' + encodeURIComponent(${JSON.stringify(stub)}), shortCircuit: true } : next(s, c);
}`;
register('data:text/javascript,' + encodeURIComponent(hooks));
globalThis.WebSocketRequestResponsePair ??= class { constructor(a, b) { this.a = a; this.b = b; } };
const { Room } = await import('../worker.js');

function fakeRoom({ failSet = 0, failDelete = 0 } = {}) {
  const calls = [], pending = [];
  let alarm = null;
  const storage = {
    kv: { get: () => undefined, put() {}, delete() {} },
    getAlarm: async () => alarm,
    setAlarm: async (t) => { calls.push(['set', t]); if (failSet-- > 0) throw new Error('storage busy'); alarm = t; },
    deleteAlarm: async () => { calls.push(['delete']); if (failDelete-- > 0) throw new Error('storage busy'); alarm = null; },
  };
  const ctx = {
    storage,
    setWebSocketAutoResponse() {},
    blockConcurrencyWhile: (fn) => pending.push(fn()),
    waitUntil: (p) => pending.push(p),
    getWebSockets: () => [],
    getWebSocketAutoResponseTimestamp: () => null,
  };
  const room = new Room(ctx, {});
  const settle = async () => { while (pending.length) await pending.shift(); };
  const host = 'uv3aaaaaaaaaaaa';
  room.state = { room: { host, p: { [host]: { hb: 1000, j: 1 } } }, tokens: {} };
  return { room, calls, settle, alarm: () => alarm };
}
const warn = console.warn;

test('a refused setAlarm is tried again on the next schedule', async () => {
  console.warn = () => {};
  try {
    const t = fakeRoom({ failSet: 1 });
    await t.settle();
    const online = new Map([['uv3aaaaaaaaaaaa', 50000]]);
    t.room.schedule(1000, online);
    await t.settle();
    assert.equal(t.alarm(), null, 'storage refused the first alarm');
    assert.equal(t.room.nextAlarm, null, 'so the room does not count it as set');
    t.room.schedule(2000, online);
    await t.settle();
    assert.equal(t.alarm(), 50000, 'the next schedule sets it');
    assert.deepEqual(t.calls, [['set', 50000], ['set', 50000]]);
  } finally { console.warn = warn; }
});

test('a later, earlier alarm is not undone by an older failure', async () => {
  console.warn = () => {};
  try {
    const t = fakeRoom({ failSet: 1 });
    await t.settle();
    t.room.schedule(1000, new Map([['uv3aaaaaaaaaaaa', 50000]]));   // will fail
    t.room.schedule(1000, new Map([['uv3aaaaaaaaaaaa', 30000]]));   // earlier deadline, succeeds
    await t.settle();
    assert.equal(t.alarm(), 30000);
    assert.equal(t.room.nextAlarm, 30000, 'the failed older alarm did not clear the newer one');
  } finally { console.warn = warn; }
});

test('a set alarm is not set again; a failed delete is only logged', async () => {
  const logged = [];
  console.warn = (x) => logged.push(x);
  try {
    const t = fakeRoom({ failDelete: 1 });
    await t.settle();
    const online = new Map([['uv3aaaaaaaaaaaa', 50000]]);
    t.room.schedule(1000, online);
    t.room.schedule(2000, online);
    await t.settle();
    assert.deepEqual(t.calls, [['set', 50000]]);
    t.room.clear();
    await t.settle();
    assert.equal(t.room.nextAlarm, null);
    assert.equal(logged[0]?.event, 'alarm_delete_failed');
  } finally { console.warn = warn; }
});
