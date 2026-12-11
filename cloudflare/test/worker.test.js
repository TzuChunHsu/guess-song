import { test } from 'node:test';
import assert from 'node:assert/strict';
import { request } from 'node:http';

const base = 'http://127.0.0.1:8787';
const key = () => crypto.randomUUID().replaceAll('-', '');
const player = () => ({ id: 'u' + key().slice(0, 9), token: key() });
const code = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(4)), (n) => String.fromCharCode(65 + (n % 26))).join(
    '',
  );
async function send(path, method = 'GET', p, data, expected = 200) {
  const r = await fetch(base + path, {
    method,
    headers: p ? { 'X-Player': p.id, 'X-Session': p.token } : {},
    body: JSON.stringify(data),
  });
  const text = await r.text();
  assert.equal(r.status, expected, method + ' ' + path + ' ' + text.slice(0, 200));
  return JSON.parse(text);
}
const twDayAgo = (n) => new Date(Date.now() + 8 * 3600000 - n * 86400000).toISOString().slice(0, 10).replaceAll('-', '');
const twToday = () => new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10).replaceAll('-', '');
test('health identifies the deployed Worker version', async () => {
  const health = await send('/health');
  assert.equal(health.service, 'guess-song-cf-preview');
  assert.ok(typeof health.versionId === 'string' && health.versionId.length > 0);
});
function lobby(p) {
  return {
    host: p.id,
    st: 'lobby',
    cfg: { r: 5 },
    v: 2,
    bv: 'test',
    ts: 0,
    p: { [p.id]: { n: 'Owner', s: 0, c: 0, j: 0, hb: 0 } },
  };
}
test('origin, invalid room, date, payload bounds', async () => {
  assert.equal(
    (await fetch(base + '/health', { headers: { Origin: 'https://other.example' } })).status,
    403,
  );
  await send('/api/rooms/1234', 'GET', null, undefined, 400);
  await send('/api/daily/20260229?id=d00000000', 'GET', null, undefined, 400);
  await send('/api/rooms/' + code(), 'PUT', player(), { x: 'a'.repeat(35000) }, 400);
});
test('atomic room ownership, validation, lifecycle and namespace isolation', async () => {
  const a = player(),
    b = player(),
    path = '/api/rooms/' + code();
  const r = await send(path, 'PUT', a, lobby(a));
  assert.ok(r.ts > 0);
  await send(path, 'PUT', b, lobby(b), 409);
  assert.equal(await send(path.replace('/api/', '/probe/')), null);
  await send(path + '/p/' + b.id, 'PATCH', b, { n: 'B' });
  await send(path + '/p/' + a.id, 'PATCH', { ...a, token: key() }, { n: 'fake' }, 403);
  await send(path, 'PATCH', b, { ['p/' + b.id + '/s']: 30, st: 'end' }, 403);
  assert.equal((await send(path)).p[b.id].s, 0);
  await send(path, 'PATCH', b, { host: b.id }, 403);
  await send(path, 'PATCH', a, { '__proto__/polluted': 1 }, 403);
  await send(path, 'PATCH', a, { cfg: { bogus: 42 } }, 403);
  await send(path, 'PATCH', a, {
    st: 'play',
    cur: 0,
    at: null,
    q: null,
    a: null,
    bad: null,
    ext: null,
    gk: 'round',
    ts: { '.sv': 'timestamp' },
  });
  await send(path + '/q/n0', 'PUT', b, { s: 7, u: '' }, 403);
  await send(path + '/q/n0', 'PUT', a, { s: 7, u: '', o: [7, 8] });
  await send(path, 'PATCH', b, { ['a/n0/' + b.id]: { k: 7, t: 1, p: 100 }, ['p/' + b.id + '/s']: 100 });
  assert.equal((await send(path)).p[b.id].s, 100);
  await send(path, 'PATCH', a, { st: 'end' });
  await send(path, 'DELETE', a, undefined, 409);
  await send(path, 'PATCH', a, { host: b.id, ['p/' + a.id]: null });
  await send(path, 'PATCH', a, { st: 'play' }, 403);
  await send(path, 'DELETE', b);
  assert.equal(await send(path), null);
});

test('a room deleted and opened again at once under the same code keeps the new room', async () => {
  // closing a room empties its storage (deleteAll); the new room written right after must survive that
  const a = player(), b = player(), path = '/api/rooms/' + code();
  await send(path, 'PUT', a, lobby(a));
  await send(path, 'DELETE', a);
  const [made, got] = await Promise.all([send(path, 'PUT', b, lobby(b)), send(path)]);
  assert.equal(made.host, b.id);
  assert.ok(got === null || got.host === b.id);
  await send(path + '/p/' + a.id, 'PATCH', a, { n: 'A' });
  await new Promise((ok) => setTimeout(ok, 500));
  const room = await send(path);
  assert.equal(room.host, b.id);
  assert.deepEqual(Object.keys(room.p).sort(), [a.id, b.id].sort());
  // the last player leaving closes it the same way, and the code opens again
  await send(path + '/p/' + a.id, 'DELETE', a);
  await send(path + '/p/' + b.id, 'DELETE', b);
  assert.equal(await send(path), null);
  await send(path, 'PUT', a, lobby(a));
  assert.equal((await send(path)).host, a.id);
});
test('daily atomic duplicate suppression, top ten, ties, rank, score cap and day isolation', async () => {
  // only today's board takes scores (Taiwan time); run against a fresh local state (see README)
  const day = twToday();
  const ids = Array.from({ length: 15 }, () => 'd' + key().slice(0, 10));
  const url = (i) => '/api/daily/' + day + '?id=' + ids[i];
  const score = (s) => ({ n: 'Test', s, c: 1, k: s * 10 + 1, ts: 0 });
  const n = (await send(url(0))).n;
  await send(url(0), 'PUT', null, score(20001), 400);
  await send(url(0).replace(day, twDayAgo(2)), 'PUT', null, score(5), 403);   // a closed day
  await send(url(0).replace(day, twDayAgo(8)), 'PUT', null, score(5), 410);   // older than the 7 days kept
  await send(url(0).replace(day, new Date(Date.now() + 32 * 3600000).toISOString().slice(0, 10).replaceAll('-', '')), 'PUT', null, score(5), 403);   // tomorrow
  await send(url(0), 'PUT', null, { ...score(100), k: 0 }, 400);
  const results = await Promise.all(
    Array.from({ length: 10 }, () => send(url(0), 'PUT', null, score(1))),
  );
  assert.equal(results.filter((x) => x === 'ok').length, 1);
  await Promise.all(
    ids.slice(1).map((_, i) => send(url(i + 1), 'PUT', null, score(i === 0 ? 1 : 100 + i))),
  );
  const board = await send(url(0));
  assert.equal(board.n, n + 15);
  assert.equal(board.list.length, 10);
  assert.equal(board.me.s, 1);
  assert.ok(board.above >= 13);
  assert.equal(board.above, (await send(url(1))).above);
  assert.ok(board.list.every((e, i, a) => i === 0 || e.k <= a[i - 1].k));
  assert.equal((await send(url(0).replace(day, twDayAgo(2)))).me, null);
});

test('daily shared summary refreshes on new scores and keeps personal ranks separate', async () => {
  const day = twToday();
  const path = '/probe/daily/' + day;
  const mine = path + '?id=d' + key().slice(0, 12);
  const other = path + '?id=d' + key().slice(0, 12);
  const entry = (s) => ({ n: 'Summary test', s, c: 1, k: s * 10 + 1, ts: 0 });

  const before = await send(mine);
  assert.equal(before.me, null);
  assert.equal(await send(mine, 'PUT', null, entry(0)), 'ok');
  assert.equal((await send(other)).n, before.n + 1);
  assert.equal(await send(mine, 'PUT', null, entry(10000)), 'dup');

  for (let i = 0; i < 105; i++) {
    const player = path + '?id=d' + key().slice(0, 12);
    await send(player, 'PUT', null, entry(i + 1));
  }
  const view = await send(mine + '&rankLimit=100');
  assert.equal(view.n, before.n + 106);
  assert.equal(view.list.length, 10);
  assert.equal(view.me.s, 0);
  assert.equal(view.above, 100);
  assert.ok((await send(mine)).above >= 105);

  const anonymous = await send(other + '&rankLimit=100');
  assert.deepEqual(anonymous.list, view.list);
  assert.equal(anonymous.n, view.n);
  assert.equal(anonymous.me, null);
  assert.equal(anonymous.above, 0);
  assert.equal(await send(other, 'PUT', null, entry(10000)), 'ok');
  const after = await send(other);
  assert.equal(after.n, view.n + 1);
  assert.equal(after.list[0].id, new URLSearchParams(other.split('?')[1]).get('id'));
});

test(
  'auto pong, overlapping reconnect, and exactly one host transfer with scores intact',
  { timeout: 29000 },
  async () => {
    const a = player(),
      b = player();
    const path = '/api/rooms/' + code();
    const sockets = [];
    function open(player, modern = true) {
      const ws = new WebSocket(
        base.replace('http', 'ws') + path + '/ws' + (modern ? '?presence=1' : ''),
        ['songla', player.id, player.token],
      );
      sockets.push(ws);
      const messages = [];
      ws.addEventListener('message', ({ data }) =>
        messages.push(data === 'pong' ? data : JSON.parse(data)),
      );
      return { ws, messages };
    }
    async function expect(peer, matches, timeout = 4000) {
      const until = Date.now() + timeout;
      while (Date.now() < until) {
        const message = peer.messages.find(matches);
        if (message) return message;
        await new Promise((resolve) => setTimeout(resolve, 40));
      }
      assert.fail('Expected socket message was not received');
    }
    let timer;
    try {
      await send(path, 'PUT', a, lobby(a));
      await send(path + '/p/' + b.id, 'PATCH', b, { n: 'B' });
      await send(path, 'PATCH', b, { ['p/' + b.id + '/s']: 99 });
      const host = open(a),
        guest = open(b);
      await expect(host, (x) => x.room?.online?.includes(b.id));
      const bSnapshot = await expect(guest, (x) => x.room?.online?.includes(a.id));
      assert.equal(bSnapshot.room.p[b.id].s, 99);
      assert.equal(typeof bSnapshot.now, 'number');

      // A late close from an older socket must not mark its replacement offline.
      const replacement = open(a);
      await expect(replacement, (x) => x.room?.online?.includes(a.id));
      guest.messages.length = 0;
      host.ws.close();
      guest.ws.send('ping');
      await expect(guest, (x) => x === 'pong');
      assert.ok(!guest.messages.some((x) => x.online && !x.online.includes(a.id)));
      assert.ok(!guest.messages.some((x) => Object.keys(x.patch || {}).some((k) => k.endsWith('/hb'))));

      const legacy = open(b, false);
      await expect(legacy, (x) => x.room?.p[b.id]?.s === 99);
      legacy.ws.send('hb');
      const heartbeat = await expect(legacy, (x) => x.patch?.['p/' + a.id + '/hb']);
      assert.ok(heartbeat.patch['p/' + b.id + '/hb'] > 0);
      legacy.ws.close();

      replacement.ws.close();
      await expect(guest, (x) => Array.isArray(x.online) && !x.online.includes(a.id));
      timer = setInterval(() => guest.ws.send('ping'), 5000);
      await expect(guest, (x) => x.patch?.host === b.id, 22000);
      await expect(guest, (x) => x === 'pong');
      assert.equal(guest.messages.filter((x) => x.patch?.host === b.id).length, 1);
      assert.equal((await send(path)).p[b.id].s, 99);
      await send(path + '/p/' + b.id, 'DELETE', b);
      assert.equal(await send(path), null);
    } finally {
      clearInterval(timer);
      for (const socket of sockets) socket.close();
    }
  },
);

/* CORS on the real Worker (this local one runs the staging list, https://*.songla.pages.dev): normal
   requests and the WebSocket handshake. test/origins.test.js covers every environment's list. */
const upgrade = (path, origin, p) =>
  new Promise((ok, fail) => {
    const u = new URL(base + path);
    const req = request({
      host: u.hostname, port: u.port, path: u.pathname + u.search,
      headers: {
        Connection: 'Upgrade', Upgrade: 'websocket', 'Sec-WebSocket-Version': '13',
        'Sec-WebSocket-Key': Buffer.from(key().slice(0, 16)).toString('base64'),
        'Sec-WebSocket-Protocol': `songla, ${p.id}, ${p.token}`, Origin: origin,
      },
    });
    req.on('upgrade', (res, socket) => { socket.destroy(); ok(res.statusCode); });
    req.on('response', (res) => { res.resume(); ok(res.statusCode); });
    req.on('error', fail);
    req.end();
  });
test('CORS: every branch and deployment address of the project gets in, look-alikes do not', async () => {
  const day = '/api/daily/' + twToday() + '?id=d' + key().slice(0, 10);
  const a = player(), path = '/api/rooms/' + code();
  await send(path, 'PUT', a, lobby(a));
  for (const origin of ['https://cloudflare-migration.songla.pages.dev', 'https://3f2a9c1e.songla.pages.dev', 'https://other-branch.songla.pages.dev']) {
    const r = await fetch(base + day, { headers: { Origin: origin } });
    assert.equal(r.status, 200, origin);
    assert.equal(r.headers.get('Access-Control-Allow-Origin'), origin);
    const pre = await fetch(base + path, { method: 'OPTIONS', headers: { Origin: origin, 'Access-Control-Request-Method': 'PATCH' } });
    assert.ok(pre.status < 300, 'preflight ' + origin);
    assert.equal(await upgrade(path + '/ws?presence=1', origin, a), 101, 'socket ' + origin);
  }
  for (const origin of ['https://songla.pages.dev', 'https://songla-event.pages.dev', 'https://a.b.songla.pages.dev', 'http://abc.songla.pages.dev', 'https://abc.songla.pages.dev.evil.example', 'https://evil.example']) {
    assert.equal((await fetch(base + day, { headers: { Origin: origin } })).status, 403, origin);
    assert.equal(await upgrade(path + '/ws?presence=1', origin, a), 403, 'socket ' + origin);
  }
  await send(path, 'DELETE', a);
});
