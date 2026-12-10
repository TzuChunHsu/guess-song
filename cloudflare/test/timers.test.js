// The slow paths, with the Worker's test-only short timers (never read in production or the event):
// a room's registry place lapsing and being refused, a late release from an older room, a board deleted
// after it is kept, and a player limit lowered while a lobby is full. Starts its own local Workers.
//   node --test test/timers.test.js        (about a minute)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const PORT = 8791, base = `http://127.0.0.1:${PORT}`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function worker(dir, vars) {
  const args = ['wrangler', 'dev', '--local', '--port', String(PORT), '--persist-to', dir, '--ip', '127.0.0.1'];
  for (const [k, v] of Object.entries(vars)) args.push('--var', `${k}:${v}`);
  const proc = spawn('npx', args, { cwd: new URL('..', import.meta.url).pathname, detached: true, stdio: 'ignore' });
  for (let i = 0; i < 120; i++) {
    try { if ((await fetch(base + '/health')).ok) return () => { try { process.kill(-proc.pid); } catch {} return sleep(1500); }; } catch {}
    await sleep(500);
  }
  process.kill(-proc.pid);
  throw new Error('local Worker did not start');
}
const key = () => crypto.randomUUID().replaceAll('-', '');
const player = () => ({ id: 'uv3' + key().slice(0, 12), token: key() });
const ALPHA = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
const code = () => Array.from(crypto.getRandomValues(new Uint8Array(4)), (n) => ALPHA[n % 32]).join('');
async function send(path, method = 'GET', p, data) {
  const r = await fetch(base + path, { method, headers: p ? { 'X-Player': p.id, 'X-Session': p.token } : {}, body: data === undefined ? undefined : JSON.stringify(data) });
  const text = await r.text();
  return { status: r.status, body: text ? JSON.parse(text) : null };
}
const lobby = (p) => ({ host: p.id, st: 'lobby', cfg: { r: 5 }, v: 2, bv: 'test', ts: 0, p: { [p.id]: { n: 'Host', s: 0, c: 0, j: 0, hb: 0 } } });
const open = async (path = '/api/rooms/' + code(), host = player()) => ({ path, host, ...(await send(path, 'PUT', host, lobby(host))) });
function connect(path, p) {
  const ws = new WebSocket(base.replace('http', 'ws') + path + '/ws?presence=1', ['songla', p.id, p.token]);
  const ready = new Promise((ok) => ws.addEventListener('message', ({ data }) => data !== 'pong' && JSON.parse(data).room && ok()));
  const ping = setInterval(() => ws.readyState === 1 && ws.send('ping'), 4000);
  ws.addEventListener('close', () => clearInterval(ping));
  return { ws, ready, close: () => { clearInterval(ping); ws.close(); } };
}
const twToday = () => new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10).replaceAll('-', '');

test('room places: a lapsed place is refused when the limit is full, and an older room cannot release a newer one', { timeout: 120000 }, async () => {
  const stop = await worker(mkdtempSync(join(tmpdir(), 'timers-')), { MAX_ACTIVE_ROOMS: 2, TEST_CLAIM_LEASE_MS: 4000, TEST_RELEASE_DELAY_MS: 1500 });
  try {
    // A's place lapses (nothing renewed it), B and C take the two places
    const a = await open();
    assert.equal(a.status, 200);
    await sleep(4500);
    const b = await open(), c = await open();
    assert.deepEqual([b.status, c.status], [200, 200]);
    assert.equal((await open()).status, 503);
    // A can't take anyone new until it gets a place back; its own players carry on
    const late = player();
    const refused = await send(a.path + '/p/' + late.id, 'PATCH', late, { n: 'Late' });
    assert.equal(refused.status, 503);
    assert.equal(refused.body.error, 'too_many_rooms');
    assert.equal((await send(a.path, 'PATCH', a.host, { 'cfg/r': 6 })).status, 200);
    await send(b.path, 'DELETE', b.host);
    await sleep(1800);                                              // B's release (delayed for this test)
    assert.equal((await send(a.path + '/p/' + late.id, 'PATCH', late, { n: 'Late' })).status, 200);
    for (const r of [a, c]) { await send(r.path + '/p/' + late.id, 'DELETE', late); await send(r.path, 'DELETE', r.host); }
    await sleep(4500);                                              // every place gone (releases, leases)

    // X closes and opens again at once: X's old release arrives after the new place, and is ignored
    const x = await open();
    await send(x.path, 'DELETE', x.host);
    const again = await open(x.path, x.host);
    assert.equal(again.status, 200);
    await sleep(2000);                                              // the old release has arrived
    const y = await open();
    assert.equal(y.status, 200);
    assert.equal((await open()).status, 503, 'X and Y hold the two places');
  } finally { await stop(); }
});

test('a board is deleted when its time is up, and starts again empty', { timeout: 60000 }, async () => {
  const stop = await worker(mkdtempSync(join(tmpdir(), 'timers-')), { TEST_BOARD_KEEP_MS: 2000 });
  try {
    const day = twToday(), id = 'd' + key().slice(0, 10);
    const url = `/api/daily/${day}?id=${id}`;
    assert.equal((await send(url, 'PUT', null, { n: 'T', s: 100, c: 1, k: 1001, ts: 0 })).body, 'ok');
    assert.equal((await send(url)).body.n, 1);
    await sleep(3500);
    const after = (await send(url)).body;
    assert.equal(after.n, 0);
    assert.equal(after.me, null);
    assert.equal(after.list.length, 0);
    assert.equal((await send(url, 'PUT', null, { n: 'T', s: 100, c: 1, k: 1001, ts: 0 })).body, 'ok');
    assert.equal((await send(url)).body.n, 1);
  } finally { await stop(); }
});

test('a full lobby after the player limit was lowered stays exactly as it was', { timeout: 120000 }, async () => {
  const dir = mkdtempSync(join(tmpdir(), 'timers-'));
  let stop = await worker(dir, { MAX_ROOM_PLAYERS: 6 });
  const { path, host } = await open();
  const here = [host, player(), player()], away = [player(), player(), player()];
  for (const [i, p] of [...here.slice(1), ...away].entries()) assert.equal((await send(path + '/p/' + p.id, 'PATCH', p, { n: 'P' + i })).status, 200);
  let socks = here.map((p) => connect(path, p));
  await Promise.all(socks.map((s) => s.ready));
  await sleep(16000);                                               // the three who never connected count as gone
  socks.forEach((s) => s.close());
  await stop();
  stop = await worker(dir, { MAX_ROOM_PLAYERS: 3 });                // the limit lowered from 6 to 3
  try {
    socks = here.map((p) => connect(path, p));
    await Promise.all(socks.map((s) => s.ready));
    const newcomer = player();
    const r = await send(path + '/p/' + newcomer.id, 'PATCH', newcomer, { n: 'New' });
    assert.equal(r.status, 429);
    const room = (await send(path)).body;
    assert.equal(Object.keys(room.p).length, 6, 'nobody was let go for a place that never came');
    assert.equal((await send(path + '/p/' + away[0].id, 'PATCH', away[0], { n: 'Back' })).status, 200, 'their sessions still work');
    socks.forEach((s) => s.close());
  } finally { await stop(); }
});
