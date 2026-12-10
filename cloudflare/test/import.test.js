// The Firebase history import with made-up data (never real players'), against a local Worker:
//   npx wrangler dev --local --port 8787 --persist-to /tmp/fresh --var IMPORT_TOKEN:test-token-0123456789abcdef
//   node --test test/import.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';
import { fromExport, main } from '../scripts/import-firebase.js';

const base = process.env.BASE || 'http://127.0.0.1:8787';
const TOKEN = 'test-token-0123456789abcdef';
const dev = (i) => 'd' + String(i).padStart(10, 'x');
const e = (s, c, ts, n = '玩家') => ({ n, s, c, g: '🟩🟥', k: s * 10 + c, ts });
// three past days, the old board/ format, ties, a device in both formats, and broken entries
const fixture = {
  daily: {
    20261208: { [dev(1)]: e(7800, 5, 1796700000000), [dev(2)]: e(7800, 5, 1796700000500), [dev(3)]: e(500, 1, 1796700001000), [dev(4)]: { ...e(100, 1, 1796700002000), k: 9 } },
    20261209: Object.fromEntries(Array.from({ length: 30 }, (_, i) => [dev(100 + i), e(1000 + (i % 7) * 100, i % 6, 1796790000000 + i)])),
    20261231: { [dev(9)]: e(10000, 5, 1798700000000) },
    20261332: { [dev(10)]: e(1, 1, 1) },
  },
  board: {
    ['20261208_' + dev(1)]: { n: '舊', s: 10, c: 1, g: '', ts: 1796600000000 },
    ['20261208_' + dev(5)]: { n: '舊格式', s: 6000, c: 4, g: '🟩', ts: 1796600000000 },
    '20261208_bogus': { n: 'x', s: 1, c: 1, ts: 1 },
    ['20261208_' + dev(6)]: { n: '', s: 1, c: 1, ts: 1 },
    ['20261208_' + dev(7)]: { n: '太高', s: 99999, c: 5, ts: 1 },
  },
};

test('reading an export: old and new formats, duplicates, broken entries', () => {
  const { days, report } = fromExport(fixture);
  assert.deepEqual(Object.keys(days).sort(), ['20261208', '20261209', '20261231']);
  assert.equal(days['20261208'].size, 4);                       // 1, 2, 3 (daily) + 5 (board); 1 keeps its daily entry
  assert.equal(days['20261208'].get(dev(1)).s, 7800);
  assert.equal(days['20261208'].get(dev(5)).k, 60004);
  assert.equal(days['20261209'].size, 30);
  assert.equal(report.duplicates, 1);
  assert.deepEqual(report.invalid, { k: 1, day: 1, key: 1, name: 1, score: 1 });
});

test('dry run writes nothing; --apply imports, checks, and a second run changes nothing', async () => {
  const file = '/tmp/import-fixture.json';
  await writeFile(file, JSON.stringify(fixture));
  await main(['--file', file]);
  const r0 = await (await fetch(`${base}/api/daily/20261209?id=${dev(100)}`)).json();
  assert.equal(r0.n, 0);
  process.env.IMPORT_TOKEN = TOKEN;
  await main(['--file', file, '--apply', base]);
  const r1 = await (await fetch(`${base}/api/daily/20261209?id=${dev(100)}`)).json();
  assert.equal(r1.n, 30);
  const tie = await (await fetch(`${base}/api/daily/20261208?id=${dev(2)}`)).json();
  assert.equal(tie.list[0].k, tie.list[1].k);                  // the two 7,800s share first place
  assert.deepEqual(tie.list.slice(0, 2).map((x) => x.id), [dev(1), dev(2)]);   // earlier first
  await main(['--file', file, '--apply', base]);               // again: all skipped, same board
  const r2 = await (await fetch(`${base}/api/daily/20261209?id=${dev(100)}`)).json();
  assert.equal(r2.n, 30);
});

test('the import is refused without the right token, and history is not open to normal posts', async () => {
  const post = (h) => fetch(`${base}/api/import/daily/20261208`, { method: 'POST', headers: h, body: '[]' });
  assert.equal((await post({})).status, 403);
  assert.equal((await post({ Authorization: 'Bearer wrong-token-0123456789abcdef' })).status, 403);
  const r = await fetch(`${base}/api/daily/20261208?id=${dev(50)}`, { method: 'PUT', body: JSON.stringify(e(100, 1, 0)) });
  assert.equal(r.status, 403);
});
