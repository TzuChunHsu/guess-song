// The Firebase history import with made-up data (never real players'), against a local Worker:
//   npx wrangler dev --local --port 8787 --persist-to /tmp/fresh --var IMPORT_TOKEN:test-token-0123456789abcdef
//   node --test test/import.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { fromExport, main } from '../scripts/import-firebase.js';
import { main as exportMain } from '../scripts/export-cloudflare.js';

const base = process.env.BASE || 'http://127.0.0.1:8787';
const TOKEN = 'test-token-0123456789abcdef';
const dev = (i) => 'd' + String(i).padStart(10, 'x');
// days relative to today (Taiwan time): the boards keep 7 days, so fixed dates would age out of the test
const dayOf = (t) => new Date(t + 8 * 3600000).toISOString().slice(0, 10).replaceAll('-', '');
const DAY = (offset) => dayOf(Date.now() + offset * 86400000);
const at = (day, minutes) => Date.UTC(+day.slice(0, 4), +day.slice(4, 6) - 1, +day.slice(6)) - 8 * 3600000 + minutes * 60000;
const A = DAY(-2), B = DAY(-1), F = DAY(21), OLD = DAY(-9), GONE = DAY(-8), X = DAY(-3), C = DAY(-6), D = DAY(-5), E = DAY(-4);
const e = (s, c, ts, n = '玩家') => ({ n, s, c, g: '🟩🟥', k: s * 10 + c, ts });
// three past days, the old board/ format, ties, a device in both formats, and broken entries
const fixture = {
  daily: {
    // dev(8) was sent at 00:20 the next day, Taiwan time: after A closed
    [A]: { [dev(1)]: e(7800, 5, at(A, 600)), [dev(2)]: e(7800, 5, at(A, 601)), [dev(3)]: e(500, 1, at(A, 602)), [dev(4)]: { ...e(100, 1, at(A, 603)), k: 9 }, [dev(8)]: e(9000, 5, at(A, 1460)) },
    [B]: Object.fromEntries(Array.from({ length: 30 }, (_, i) => [dev(100 + i), e(1000 + (i % 7) * 100, i % 6, at(B, 300) + i)])),
    [F]: { [dev(9)]: e(10000, 5, at(F, 400)) },
    [OLD]: { [dev(11)]: e(5000, 3, at(OLD, 400)) },          // older than 7 days: not imported
    20261332: { [dev(10)]: e(1, 1, 1) },
  },
  board: {
    [A + '_' + dev(1)]: { n: '舊', s: 10, c: 1, g: '', ts: at(A, 60) },
    [A + '_' + dev(5)]: { n: '舊格式', s: 6000, c: 4, g: '🟩', ts: at(A, 60) },
    [A + '_bogus']: { n: 'x', s: 1, c: 1, ts: 1 },
    [A + '_' + dev(6)]: { n: '', s: 1, c: 1, ts: 1 },
    [A + '_' + dev(7)]: { n: '太高', s: 99999, c: 5, ts: 1 },
  },
};

test('reading an export: old and new formats, duplicates, broken entries', () => {
  const { days, report } = fromExport(fixture);
  assert.deepEqual(Object.keys(days).sort(), [A, B, F]);
  assert.equal(report.tooOld, 1);
  assert.equal(days[A].size, 4);                       // 1, 2, 3 (daily) + 5 (board); 1 keeps its daily entry
  assert.equal(days[A].get(dev(1)).s, 7800);
  assert.equal(days[A].get(dev(5)).k, 60004);
  assert.equal(days[B].size, 30);
  assert.equal(report.duplicates, 1);
  assert.equal(report.late, 1);
  assert.ok(!days[A].has(dev(8)));
  assert.deepEqual(report.invalid, { k: 1, day: 1, key: 1, name: 1, score: 1 });
});

test('dry run writes nothing; --apply imports, checks, and a second run changes nothing', async () => {
  const file = '/tmp/import-fixture.json';
  await writeFile(file, JSON.stringify(fixture));
  await main(['--file', file]);
  const r0 = await (await fetch(`${base}/api/daily/${B}?id=${dev(100)}`)).json();
  assert.equal(r0.n, 0);
  process.env.IMPORT_TOKEN = TOKEN;
  await main(['--file', file, '--apply', base]);
  const r1 = await (await fetch(`${base}/api/daily/${B}?id=${dev(100)}`)).json();
  assert.equal(r1.n, 30);
  const tie = await (await fetch(`${base}/api/daily/${A}?id=${dev(2)}`)).json();
  assert.equal(tie.list[0].k, tie.list[1].k);                  // the two 7,800s share first place
  assert.deepEqual(tie.list.slice(0, 2).map((x) => x.id), [dev(1), dev(2)]);   // earlier first
  await main(['--file', file, '--apply', base]);               // again: all skipped, same board
  const r2 = await (await fetch(`${base}/api/daily/${B}?id=${dev(100)}`)).json();
  assert.equal(r2.n, 30);
});

test('the import is refused without the right token, and history is not open to normal posts', async () => {
  const post = (h) => fetch(`${base}/api/import/daily/${A}`, { method: 'POST', headers: h, body: '[]' });
  assert.equal((await post({})).status, 403);
  assert.equal((await post({ Authorization: 'Bearer wrong-token-0123456789abcdef' })).status, 403);
  const r = await fetch(`${base}/api/daily/${A}?id=${dev(50)}`, { method: 'PUT', body: JSON.stringify(e(100, 1, 0)) });
  assert.equal(r.status, 403);
});

test('a board\'s normal address never reaches the import or export, whatever is added to it', async () => {
  const before = (await (await fetch(`${base}/api/daily/${X}?id=${dev(76)}`)).json()).n;
  const forged = JSON.stringify([{ id: dev(77), n: 'forged', s: 20000, c: 5, k: 200005, ts: 1 }]);
  for (const path of [`/api/daily/${X}/import`, `/probe/daily/${X}/import`, `/api/daily/${X}/x/import`, `/api/daily/${X}/export`]) {
    for (const method of ['POST', 'PUT', 'GET']) {
      const r = await fetch(base + path, { method, body: method === 'GET' ? undefined : forged, headers: { Authorization: 'Bearer ' + TOKEN } });
      assert.ok(r.status === 404 || r.status === 400, `${method} ${path} → ${r.status}`);
    }
  }
  const r = await fetch(`${base}/api/daily/${X}?id=${dev(77)}`, { method: 'POST', body: forged });
  assert.ok(r.status >= 400, 'POST to the board itself → ' + r.status);
  const after = await (await fetch(`${base}/api/daily/${X}?id=${dev(77)}`)).json();
  assert.equal(after.n, before);
  assert.equal(after.me, null);
});

test('the export (for a rollback) needs the token and gives the whole day in board order', async () => {
  assert.equal((await fetch(`${base}/api/export/daily/${B}`)).status, 403);
  assert.equal((await fetch(`${base}/api/export/daily/${B}`, { headers: { Authorization: 'Bearer wrong-token-0123456789abcdef' } })).status, 403);
  const rows = await (await fetch(`${base}/api/export/daily/${B}`, { headers: { Authorization: 'Bearer ' + TOKEN } })).json();
  assert.equal(rows.length, 30);
  for (let i = 1; i < rows.length; i++) assert.ok(rows[i - 1].k > rows[i].k || (rows[i - 1].k === rows[i].k && rows[i - 1].ts <= rows[i].ts));
});

/* a small stand-in for Firebase's REST API: the queries the rules allow, multi-path PATCH, and the dailyN rule */
function fakeFirebase(db) {
  const at = (path) => path.split('/').filter(Boolean).reduce((o, k) => o?.[k], db);
  const set = (path, v) => { const ks = path.split('/'); const last = ks.pop(); let o = db; for (const k of ks) o = o[k] ||= {}; o[last] = v; };
  const log = [];
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://x'), path = decodeURIComponent(url.pathname).replace(/\.json$/, '');
    const q = Object.fromEntries([...url.searchParams].map(([k, v]) => [k, JSON.parse(k === 'startAfter' ? `[${v}]` : v)]));
    log.push(req.method + ' ' + path);
    const send = (code, v) => { res.writeHead(code, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(v)); };
    if (req.method === 'PATCH') {
      let body = ''; for await (const c of req) body += c;
      const upd = JSON.parse(body);
      for (const [k, v] of Object.entries(upd)) {
        if (k.startsWith('dailyN/') && v !== (at(k) || 0) + 1) return send(401, { error: 'Permission denied' });
        if (k.startsWith('daily/') && at(k)) return send(401, { error: 'Permission denied' });
      }
      for (const [k, v] of Object.entries(upd)) set(k, v);
      return send(200, upd);
    }
    if (path === `/fail/daily/${B}`) return send(503, { error: 'unavailable' });
    if (path.startsWith('/fail')) return send(200, null);
    const node = at(path.slice(1));
    if (q.orderBy === 'k') {
      if (!(q.limitToFirst <= 100)) return send(401, { error: 'Permission denied' });
      let rows = Object.entries(node || {}).sort(([a, x], [b, y]) => x.k - y.k || (a < b ? -1 : 1));
      if (q.startAfter) rows = rows.filter(([id, x]) => x.k > q.startAfter[0] || (x.k === q.startAfter[0] && id > q.startAfter[1]));
      return send(200, Object.fromEntries(rows.slice(0, q.limitToFirst)));
    }
    if (q.orderBy === '$key') {
      if (q.startAt.length !== 9 || q.endAt !== q.startAt + '~') return send(401, { error: 'Permission denied' });
      return send(200, Object.fromEntries(Object.entries(node || {}).filter(([k]) => k >= q.startAt && k <= q.endAt)));
    }
    if (path === '/daily' || path === '/board') return send(401, { error: 'Permission denied' });
    return send(200, node ?? null);
  });
  return new Promise((ok) => server.listen(0, '127.0.0.1', () => ok({ url: `http://127.0.0.1:${server.address().port}`, server, db, log })));
}

test('reading Firebase directly: 250 entries over three pages, the old board/ format, and errors stop it', async () => {
  const big = Object.fromEntries(Array.from({ length: 250 }, (_, i) => [dev(1000 + i), e(100 * (i % 40), i % 6, at(C, 600) + i * 1000)]));
  const fb = await fakeFirebase({
    daily: { [C]: big },
    board: { [D + '_' + dev(2000)]: { n: '舊', s: 300, c: 2, g: '', ts: at(D, 600) }, [E + '_' + dev(2001)]: { n: '別天', s: 1, c: 1, ts: at(E, 600) } },
    dailyN: { [C]: 251 },
  });
  try {
    const { days } = await main(['--firebase', fb.url, '--from', C, '--to', D]);
    assert.equal(days[C].size, 250);
    assert.deepEqual([...days[D].keys()], [dev(2000)]);
    assert.ok(!days[E]);
    assert.ok(fb.log.filter((l) => l === `GET /daily/${C}`).length >= 3);   // paged
    process.env.IMPORT_TOKEN = TOKEN;
    await main(['--firebase', fb.url, '--from', C, '--to', D, '--apply', base]);
    const b = await (await fetch(`${base}/api/daily/${C}?id=${dev(1000)}`)).json();
    assert.equal(b.n, 250);
    // a failing read stops the run before anything is imported
    await assert.rejects(main(['--firebase', fb.url + '/fail', '--from', A, '--to', B, '--apply', base]), /HTTP 503/);
  } finally { fb.server.close(); }
});

test('rollback: scores only Cloudflare has go back to Firebase, once, the way the game writes them', async () => {
  const fb = await fakeFirebase({ daily: { [B]: { [dev(100)]: e(1000, 0, at(B, 300)) } }, dailyN: { [B]: 1 } });
  try {
    process.env.IMPORT_TOKEN = TOKEN;
    const dry = await exportMain(['--worker', base, '--firebase', fb.url, '--from', B, '--to', B]);
    assert.deepEqual(dry[B], { cloudflare: 30, firebase: 1, missing: 29, written: 0 });
    assert.ok(!fb.log.some((l) => l.startsWith('PATCH')));
    const real = await exportMain(['--worker', base, '--firebase', fb.url, '--from', B, '--to', B, '--apply']);
    assert.equal(real[B].written, 29);
    assert.equal(Object.keys(fb.db.daily[B]).length, 30);
    assert.equal(fb.db.dailyN[B], 30);
    assert.equal(fb.db.daily[B][dev(100)].s, 1000);                      // what Firebase had is untouched
    const again = await exportMain(['--worker', base, '--firebase', fb.url, '--from', B, '--to', B, '--apply']);
    assert.equal(again[B].written, 0);
    delete process.env.IMPORT_TOKEN;
    await assert.rejects(exportMain(['--worker', base, '--firebase', fb.url, '--from', B]), /IMPORT_TOKEN/);
  } finally { fb.server.close(); }
});

test('boards keep 7 days: an older day is gone for reading, posting, importing and exporting', async () => {
  const auth = { Authorization: 'Bearer ' + TOKEN };
  const r = await fetch(`${base}/api/daily/${GONE}?id=${dev(1)}`);
  assert.equal(r.status, 410);
  assert.deepEqual(await r.json(), { error: 'expired' });
  assert.equal((await fetch(`${base}/api/daily/${GONE}?id=${dev(1)}`, { method: 'PUT', body: JSON.stringify(e(100, 1, 0)) })).status, 410);
  assert.equal((await fetch(`${base}/api/import/daily/${GONE}`, { method: 'POST', headers: auth, body: '[]' })).status, 410);
  assert.equal((await fetch(`${base}/api/export/daily/${GONE}`, { headers: auth })).status, 410);
  assert.equal((await fetch(`${base}/api/daily/${DAY(-7)}?id=${dev(1)}`)).status, 200);   // the 7th day back is still kept
});
