#!/usr/bin/env node
// Daily-challenge history from Firebase into a Cloudflare Worker's boards (production only).
//
//   node scripts/import-firebase.js --file export.json                       check an export (dry run)
//   node scripts/import-firebase.js --firebase https://guess-song-f9971-default-rtdb.firebaseio.com [--from YYYYMMDD] [--to YYYYMMDD]
//                                                                             read Firebase directly (dry run)
//   IMPORT_TOKEN=... node scripts/import-firebase.js --file export.json --apply https://guess-song-production.xuzijun0201.workers.dev
//
// The first import should use the full JSON export from the Firebase console (Realtime Database → ⋮ →
// Export JSON): it has everything, in both formats. --firebase is for the final top-up at cutover; it reads
// daily/ and board/ day by day with the queries the rules allow, and stops on any error rather than
// importing half a day.
//
// Reads both formats the game has written: daily/YYYYMMDD/DEVICE = {n, s, c, g, k, ts} and the older
// board/YYYYMMDD_DEVICE = {n, s, c, g, ts}. Every entry is checked against the board's rules; a device
// with an entry in both keeps the daily/ one; an entry sent after its day closed (00:15 the next day,
// Taiwan time) is left out and counted as late. --apply posts each day in batches of 500 (three tries
// each); the Worker skips a device it already has, so running it again changes nothing. Afterwards it reads
// every day back and checks that the board grew by exactly what was inserted, that its top 10 is the same
// players in the same order, and the ranks of up to 20 different random entries.
// The boards keep a day for 7 days only, so only the last 7 days (and today) are imported; older days are
// counted and left out (the Worker would refuse them).
// The Worker only accepts this with the IMPORT_TOKEN secret set on it (remove the secret afterwards).
import { readFile } from 'node:fs/promises';

const DEVICE = /^d[a-z0-9]{8,20}$/;
const DAY = /^20\d{6}$/;
/* when a day's board stops taking scores: 00:15 the next day, Taiwan time (the Worker's rule) */
export const KEEP_DAYS = 7;
const twDay = (t) => new Date(t + 8 * 3600000).toISOString().slice(0, 10).replaceAll('-', '');
export const oldestKept = (now = Date.now()) => twDay(now - KEEP_DAYS * 86400000);
export const dayCloses = (d) => Date.UTC(+d.slice(0, 4), +d.slice(4, 6) - 1, +d.slice(6) + 1) - 8 * 3600000 + 15 * 60000;
const realDay = (d) => DAY.test(d) && new Date(Date.UTC(+d.slice(0, 4), +d.slice(4, 6) - 1, +d.slice(6))).toISOString().slice(0, 10).replaceAll('-', '') === d;

/* one entry as the board takes it, or the reason it can't be */
export function entry(id, e) {
  if (!DEVICE.test(id)) return [null, 'device id'];
  if (!e || typeof e !== 'object') return [null, 'not an object'];
  const n = String(e.n ?? '').trim();
  const s = e.s, c = e.c;
  if (!n || n.length > 30) return [null, 'name'];
  if (!Number.isInteger(s) || s < 0 || s > 20000) return [null, 'score'];
  if (!Number.isInteger(c) || c < 0 || c > 5) return [null, 'correct'];
  const k = e.k ?? s * 10 + c;
  if (k !== s * 10 + c) return [null, 'k'];
  if (!Number.isInteger(e.ts) || e.ts <= 0) return [null, 'time'];
  const g = e.g == null ? undefined : String(e.g);
  if (g !== undefined && g.length > 40) return [null, 'grid'];
  return [{ id, n, s, c, ...(g ? { g } : {}), k, ts: e.ts }, null];
}

/* { day: Map(id -> entry) } from a Firebase export (the whole database, or just its daily / board) */
export function fromExport(db, now = Date.now()) {
  const days = {}, report = { read: 0, invalid: {}, duplicates: 0, oldFormat: 0, late: 0, tooOld: 0 };
  const oldest = oldestKept(now);
  const add = (day, id, raw, old) => {
    report.read++;
    if (!realDay(day)) return void (report.invalid.day = (report.invalid.day || 0) + 1);
    if (day < oldest) return void report.tooOld++;
    const [e, why] = entry(id, raw);
    if (!e) return void (report.invalid[why] = (report.invalid[why] || 0) + 1);
    if (e.ts >= dayCloses(day)) return void report.late++;
    const m = (days[day] ||= new Map());
    if (m.has(id)) { report.duplicates++; if (old) return; }   // daily/ wins over the old board/
    if (old) report.oldFormat++;
    m.set(id, e);
  };
  for (const [key, raw] of Object.entries(db?.board || {})) {
    const m = /^(20\d{6})_(d[a-z0-9]{8,20})$/.exec(key);
    if (!m) { report.read++; report.invalid.key = (report.invalid.key || 0) + 1; continue; }
    add(m[1], m[2], raw, true);
  }
  for (const [day, rows] of Object.entries(db?.daily || {})) for (const [id, raw] of Object.entries(rows || {})) add(day, id, raw, false);
  return { days, report };
}

async function getJSON(url) {
  for (let attempt = 1; ; attempt++) {
    try {
      const r = await fetch(url);
      if (!r.ok) throw new Error(`HTTP ${r.status} for ${url.split('?')[0]}: ${(await r.text()).slice(0, 100)}`);
      return await r.json();
    } catch (e) {
      if (attempt >= 3) throw e;
      await new Promise((ok) => setTimeout(ok, 1000 * attempt));
    }
  }
}
export const dayRange = (from, to) => {
  const out = [];
  for (let t = Date.UTC(+from.slice(0, 4), +from.slice(4, 6) - 1, +from.slice(6)); ; t += 86400000) {
    const day = new Date(t).toISOString().slice(0, 10).replaceAll('-', '');
    if (day > to) return out;
    out.push(day);
  }
};
/* one day of daily/, in pages of 100 by k (the only reads its rules allow) */
export async function dailyPages(base, day) {
  const out = {};
  let cursor = null;
  for (;;) {
    const q = new URLSearchParams({ orderBy: '"k"', limitToFirst: '100' });
    if (cursor) q.set('startAfter', `${JSON.stringify(cursor[0])},${JSON.stringify(cursor[1])}`);
    const page = await getJSON(`${base}/daily/${day}.json?${q}`);
    if (!page || !Object.keys(page).length) return out;
    const rows = Object.entries(page).sort(([a, x], [b, y]) => x.k - y.k || (a < b ? -1 : 1));
    for (const [id, e] of rows) out[id] = e;
    const last = rows[rows.length - 1];
    cursor = [last[1].k, last[0]];
    if (rows.length < 100) return out;
  }
}
/* the same as an export, read from Firebase day by day: daily/ and the old board/, plus each day's dailyN */
async function fromFirebase(base, from, to) {
  const db = { daily: {}, board: {} }, counted = {};
  for (const day of dayRange(from, to)) {
    const daily = await dailyPages(base, day);
    if (Object.keys(daily).length) db.daily[day] = daily;
    const q = new URLSearchParams({ orderBy: '"$key"', startAt: `"${day}_"`, endAt: `"${day}_~"` });
    Object.assign(db.board, (await getJSON(`${base}/board.json?${q}`)) || {});
    counted[day] = +(await getJSON(`${base}/dailyN/${day}.json`)) || 0;
  }
  return { db, counted };
}

/* ranks as the game shows them: 1 + how many scored more (same score, same rank) */
const rankOf = (all, e) => 1 + all.filter((x) => x.k > e.k).length;

async function post(worker, token, day, rows) {
  for (let attempt = 1; ; attempt++) {
    try {
      const r = await fetch(`${worker}/api/import/daily/${day}`, { method: 'POST', headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: JSON.stringify(rows) });
      if (!r.ok) throw new Error('HTTP ' + r.status + ' ' + (await r.text()).slice(0, 100));
      return await r.json();
    } catch (e) {
      if (attempt >= 3) throw e;
      await new Promise((ok) => setTimeout(ok, 1000 * attempt));
    }
  }
}

const order = (a, b) => b.k - a.k || a.ts - b.ts || (a.id < b.id ? -1 : 1); // the board's order
const boardOf = (worker, day, id) => getJSON(`${worker}/api/daily/${day}?id=${id || 'd000000000'}`);

/* after: the board grew by exactly what was inserted, its top 10 is right, and 20 different entries rank right */
async function verify(worker, day, entries, before, inserted) {
  const all = [...entries.values()];
  const pool = [...all];
  for (let i = pool.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [pool[i], pool[j]] = [pool[j], pool[i]]; }
  const sample = pool.slice(0, 20);
  const problems = [];
  const board = await boardOf(worker, day);
  if (board.n !== before + inserted) problems.push(`count ${board.n}, expected ${before} + ${inserted}`);
  if (before === 0) {
    // a board that was empty before now holds exactly these entries, so its top 10 is known in full
    const top = [...all].sort(order).slice(0, 10).map((x) => `${x.id}:${x.k}`);
    const got = board.list.map((x) => `${x.id}:${x.k}`);
    if (JSON.stringify(top) !== JSON.stringify(got)) problems.push(`top 10 ${got} ≠ ${top}`);
  }
  for (const e of sample) {
    const b = await boardOf(worker, day, e.id);
    const own = b.me || b.list.find((x) => x.id === e.id);
    if (!own) { problems.push(`${e.id} missing`); continue; }
    if (own.s !== e.s || own.c !== e.c || own.ts !== e.ts) problems.push(`${e.id} differs`);
    const rank = b.me ? b.above + 1 : 1 + b.list.filter((x) => x.k > own.k).length;
    if (before === 0 && rank !== rankOf(all, e)) problems.push(`${e.id} rank ${rank}, expected ${rankOf(all, e)}`);
  }
  return problems;
}

export async function main(argv) {
  const arg = (k) => { const i = argv.indexOf(k); return i >= 0 ? argv[i + 1] : null; };
  const file = arg('--file'), fb = arg('--firebase'), apply = arg('--apply');
  let db, counted = {};
  if (file) {
    db = JSON.parse(await readFile(file, 'utf8'));
    counted = Object.fromEntries(Object.entries(db?.dailyN || {}).map(([d, n]) => [d, +n || 0]));
  } else if (fb) {
    const from = [arg('--from') || '', oldestKept()].sort().pop(); // nothing older than the boards keep
    ({ db, counted } = await fromFirebase(fb.replace(/\/+$/, ''), from, arg('--to') || twDay(Date.now())));
  } else throw new Error('give --file export.json or --firebase URL');
  const { days, report } = fromExport(db);
  const total = Object.values(days).reduce((n, m) => n + m.size, 0);
  console.log(`read ${report.read} entries: ${total} to import over ${Object.keys(days).length} days, ${report.duplicates} duplicates, ${report.oldFormat} in the old board/ format, ${report.late} sent after their day closed (left out), ${report.tooOld} older than ${KEEP_DAYS} days (left out), invalid: ${JSON.stringify(report.invalid)}`);
  for (const [day, m] of Object.entries(days).sort())
    console.log(`  ${day}: ${m.size}${day in counted && counted[day] !== m.size ? ` (Firebase's dailyN says ${counted[day]})` : ''}`);
  if (!apply) return console.log('dry run: nothing written (add --apply WORKER_URL to import)'), { days, report };
  const token = process.env.IMPORT_TOKEN;
  if (!token) throw new Error('set IMPORT_TOKEN (the same value as the Worker secret)');
  const worker = apply.replace(/\/+$/, '');
  let bad = 0;
  for (const [day, m] of Object.entries(days).sort()) {
    const rows = [...m.values()];
    const before = (await boardOf(worker, day)).n;
    const sums = { inserted: 0, skipped: 0, invalid: 0 };
    for (let i = 0; i < rows.length; i += 500) {
      const r = await post(worker, token, day, rows.slice(i, i + 500));
      for (const k of Object.keys(sums)) sums[k] += r[k];
      sums.total = r.total;
    }
    const problems = await verify(worker, day, m, before, sums.inserted);
    if (sums.invalid) problems.push(`${sums.invalid} refused by the Worker`);
    bad += problems.length;
    console.log(`  ${day}: ${sums.inserted} new, ${sums.skipped} already there, ${sums.invalid} refused, board now ${sums.total}${problems.length ? ' — ' + problems.join('; ') : ' — checked'}`);
  }
  if (bad) throw new Error(bad + ' checks failed');
  console.log('done');
  return { days, report };
}

if (import.meta.url === `file://${process.argv[1]}`) main(process.argv.slice(2)).catch((e) => { console.error(e.message); process.exit(1); });
