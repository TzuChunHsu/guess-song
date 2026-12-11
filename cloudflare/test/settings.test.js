// The dashboard settings as each Worker reads them: defaults, ceilings, and values that are missing or
// malformed. Runs limits() directly; no local Worker needed.
//   node --test test/settings.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { register } from 'node:module';

const stub = 'export class DurableObject { constructor(ctx, env) { this.ctx = ctx; this.env = env; } }';
const hooks = `export async function resolve(s, c, next) {
  return s === 'cloudflare:workers' ? { url: 'data:text/javascript,' + encodeURIComponent(${JSON.stringify(stub)}), shortCircuit: true } : next(s, c);
}`;
register('data:text/javascript,' + encodeURIComponent(hooks));
const { limits } = await import('../worker.js');

const prod = (vars) => limits({ SERVICE_NAME: 'guess-song-production', ...vars });

test('production rooms take 20 players, and never more', () => {
  assert.equal(prod({ MAX_ROOM_PLAYERS: '20' }).players, 20);
  assert.equal(prod({}).players, 20, 'no value in the dashboard: 20');
  assert.equal(prod({ MAX_ROOM_PLAYERS: 'twenty' }).players, 20, 'a malformed value: 20');
  assert.equal(prod({ MAX_ROOM_PLAYERS: '30' }).players, 20, 'held at the ceiling');
  assert.equal(prod({ MAX_ROOM_PLAYERS: '12' }).players, 12, 'a lower value is kept');
  assert.equal(prod({ MAX_ROOM_PLAYERS: '1' }).players, 2, 'never fewer than 2');
});

test('the dashboard values in production now: 20 players, 1000 rooms, an empty room kept 10 minutes', () => {
  const l = prod({ MAX_ROOM_PLAYERS: '20', MAX_ACTIVE_ROOMS: '1000', EMPTY_ROOM_TTL_SECONDS: '600' });
  assert.deepEqual(l, { players: 20, rooms: 1000, ttl: 600000 });
});

test('the event and staging Workers keep their own limits', () => {
  assert.equal(limits({ SERVICE_NAME: 'guess-song-event' }).players, 30);
  assert.equal(limits({ SERVICE_NAME: 'guess-song-event', MAX_ROOM_PLAYERS: '40' }).players, 30);
  assert.equal(limits({ SERVICE_NAME: 'guess-song-cf-preview' }).players, 12);
  assert.equal(limits({}).players, 12);
});
