// MAX_ROOM_PLAYERS, MAX_ACTIVE_ROOMS and EMPTY_ROOM_TTL_SECONDS, against a local Worker started with them:
//   npx wrangler dev --local --port 8787 --persist-to /tmp/fresh --var MAX_ROOM_PLAYERS:30 --var MAX_ACTIVE_ROOMS:5 --var EMPTY_ROOM_TTL_SECONDS:60
//   node --test test/limits.test.js            (REAP=1 also waits for an empty room to be cleaned up, about 100 s)
import { test } from 'node:test';
import assert from 'node:assert/strict';

const base = process.env.BASE || 'http://127.0.0.1:8787';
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
const health = await (await fetch(base + '/health')).json();
const MAX = health.maxRoomPlayers, ROOMS = health.maxActiveRooms, TTL = health.emptyRoomTtlSeconds;
console.log(`limits under test: ${MAX} players a room, ${ROOMS} rooms, empty rooms kept ${TTL} s`);
const opened = [];
async function openRoom(scope = 'api') {
  const host = player(), path = `/${scope}/rooms/` + code();
  const r = await send(path, 'PUT', host, lobby(host));
  if (r.status === 200) opened.push({ path, host });
  return { ...r, path, host };
}
const guests = new Map(); // room path -> players who joined it
async function join(path, p, n) {
  const r = await send(path + '/p/' + p.id, 'PATCH', p, { n });
  if (r.status === 200) guests.set(path, [...(guests.get(path) || []), p]);
  return r;
}
// everyone leaves (a room with other players online can't be deleted by its host), then the room closes
async function closeAll() {
  for (const { path, host } of opened.splice(0)) {
    for (const g of guests.get(path) || []) await send(path + '/p/' + g.id, 'DELETE', g);
    guests.delete(path);
    await send(path, 'DELETE', host);
  }
}

test(`a room takes ${MAX} players with its host, not one more; the full room says its limit`, async () => {
  const { path, status } = await openRoom();
  assert.equal(status, 200);
  for (let i = 2; i <= MAX; i++) {
    const p = player();
    assert.equal((await join(path, p, 'P' + i)).status, 200, `player ${i}`);
  }
  const extra = player();
  const r = await send(path + '/p/' + extra.id, 'PATCH', extra, { n: 'Extra' });
  assert.equal(r.status, 429);
  assert.deepEqual(r.body, { error: 'room_full', max: MAX });
  const room = (await send(path)).body;
  assert.equal(Object.keys(room.p).length, MAX);
  assert.equal(room.max, MAX);
  await closeAll();
});

test('the last place goes to exactly one of several players asking at once', async () => {
  const { path } = await openRoom();
  for (let i = 2; i < MAX; i++) { const p = player(); await join(path, p, 'P' + i); }
  const racers = Array.from({ length: 6 }, player);
  const res = await Promise.all(racers.map((p) => join(path, p, 'Racer')));
  assert.equal(res.filter((r) => r.status === 200).length, 1);
  assert.equal(res.filter((r) => r.status === 429).length, 5);
  assert.equal(Object.keys((await send(path)).body.p).length, MAX);
  await closeAll();
});

test('coming back (reload, reconnect) keeps one place, even in a full room', async () => {
  const { path } = await openRoom();
  const me = player();
  await join(path, me, 'Me');
  for (let i = 3; i <= MAX; i++) { const p = player(); await join(path, p, 'P' + i); }
  for (let i = 0; i < 3; i++) assert.equal((await send(path + '/p/' + me.id, 'PATCH', me, { n: 'Me' })).status, 200);
  const ws = new WebSocket(base.replace('http', 'ws') + path + '/ws?presence=1', ['songla', me.id, me.token]);
  await new Promise((ok) => ws.addEventListener('message', ok, { once: true }));
  ws.close();
  assert.equal(Object.keys((await send(path)).body.p).length, MAX);
  await closeAll();
});

test(`at most ${ROOMS} rooms at once; closing one frees its place`, { skip: ROOMS > 50 && 'MAX_ACTIVE_ROOMS too high to fill here' }, async () => {
  const made = [];
  for (let i = 0; i < ROOMS; i++) made.push(await openRoom());
  assert.ok(made.every((r) => r.status === 200), JSON.stringify(made.map((r) => r.status)));
  const over = await openRoom();
  assert.equal(over.status, 503);
  assert.equal(over.body.error, 'too_many_rooms');
  // the connection-test page's rooms count too
  assert.equal((await openRoom('probe')).status, 503);
  // several at once at the limit: none gets through
  const burst = await Promise.all(Array.from({ length: 4 }, openRoom));
  assert.ok(burst.every((r) => r.status === 503));
  // the same room created twice by its host doesn't take two places
  const again = await send(made[0].path, 'PUT', made[0].host, lobby(made[0].host));
  assert.equal(again.status, 409);
  await send(made[0].path, 'DELETE', made[0].host);
  opened.splice(opened.findIndex((o) => o.path === made[0].path), 1);
  await new Promise((r) => setTimeout(r, 300));
  assert.equal((await openRoom()).status, 200);
  await closeAll();
});

test("players let go from a full lobby leave everyone's list too", { timeout: 60000 }, async () => {
  const { path, host } = await openRoom();
  // the host stays connected; the guests join and never connect, so after 15 s they count as gone
  const ws = new WebSocket(base.replace('http', 'ws') + path + '/ws?presence=1', ['songla', host.id, host.token]);
  const messages = [];
  ws.addEventListener('message', ({ data }) => data !== 'pong' && messages.push(JSON.parse(data)));
  await new Promise((ok) => ws.addEventListener('open', ok));
  const gone = [];
  for (let i = 2; i <= MAX; i++) {
    const p = player();
    gone.push(p.id);
    assert.equal((await join(path, p, 'P' + i)).status, 200);
  }
  for (let t = 0; t < 4; t++) { await new Promise((r) => setTimeout(r, 4500)); ws.send('ping'); }
  const late = player();
  messages.length = 0;
  assert.equal((await join(path, late, 'Late')).status, 200);
  const room = (await send(path)).body;
  assert.ok(room.p[late.id] && Object.keys(room.p).length <= MAX);
  const removed = gone.filter((id) => !room.p[id]);
  assert.ok(removed.length >= 1);
  await new Promise((r) => setTimeout(r, 500));
  const patch = Object.assign({}, ...messages.map((m) => m.patch || {}));
  for (const id of removed) assert.equal(patch['p/' + id], null, `the host heard ${id} leave`);
  assert.ok(patch['p/' + late.id]);
  ws.close();
  guests.set(path, [late]);
  await closeAll();
});

test('an empty room is cleaned up after EMPTY_ROOM_TTL_SECONDS and gives its place back', { skip: !process.env.REAP && 'set REAP=1 (waits about TTL + 40 s)', timeout: 400000 }, async () => {
  await closeAll();
  const made = [];
  for (let i = 0; i < ROOMS; i++) made.push(await openRoom());
  assert.equal((await openRoom()).status, 503);
  // nobody ever connects: the rooms empty out and are removed after the TTL
  await new Promise((r) => setTimeout(r, (TTL + 45) * 1000));
  for (const m of made) assert.equal((await send(m.path)).body, null, 'room removed');
  opened.length = 0;
  // a code used again (here by the same host) takes one place, and keeps it
  const again = await send(made[0].path, 'PUT', made[0].host, lobby(made[0].host));
  assert.equal(again.status, 200);
  opened.push(made[0]);
  for (let i = 1; i < ROOMS; i++) assert.equal((await openRoom()).status, 200);
  assert.equal((await openRoom()).status, 503, 'the reused room still holds its place');
  await closeAll();
});
