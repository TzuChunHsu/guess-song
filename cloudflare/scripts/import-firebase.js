#!/usr/bin/env node
// Daily-challenge history from Firebase into a Cloudflare Worker's boards (production only).
//
//   node scripts/import-firebase.js --file export.json                       check an export (dry run)
//   node scripts/import-firebase.js --firebase https://guess-song-f9971-default-rtdb.firebaseio.com --from 20261208 --to 20261210
//                                                                             read Firebase directly (dry run)
//   IMPORT_TOKEN=... node scripts/import-firebase.js --file export.json --apply https://guess-song-production.xuzijun0201.workers.dev
//
// Reads both formats the game has written: daily/YYYYMMDD/DEVICE = {n, s, c, g, k, ts} and the older
// board/YYYYMMDD_DEVICE = {n, s, c, g, ts}. Every entry is checked against the board's rules; a device
// with an entry in both keeps the daily/ one. --apply posts each day in batches of 500 (three tries each);
// the Worker skips a device it already has, so running it again changes nothing. Afterwards it reads every
// day back and compares the count, the top 10 and the ranks of up to 20 random entries.
// The Worker only accepts this with the IMPORT_TOKEN secret set on it (remove the secret afterwards).
import { readFile } from 'node:fs/promises';

const DEVICE = /^d[a-z0-9]{8,20}$/;
const DAY = /^20\d{6}$/;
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
export function fromExport(db) {
  const days = {}, report = { read: 0, invalid: {}, duplicates: 0, oldFormat: 0 };
  const add = (day, id, raw, old) => {
    report.read++;
    if (!realDay(day)) return void (report.invalid.day = (report.invalid.day || 0) + 1);
    const [e, why] = entry(id, raw);
    if (!e) return void (report.invalid[why] = (report.invalid[why] || 0) + 1);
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

/* the same, read from Firebase with the paged queries its rules allow (as tools/rank_snapshots.py does) */
async function fromFirebase(base, from, to) {
  const db = { daily: {} };
  for (let t = Date.UTC(+from.slice(0, 4), +from.slice(4, 6) - 1, +from.slice(6)); ; t += 86400000) {
    const day = new Date(t).toISOString().slice(0, 10).replaceAll('-', '');
    if (day > to) break;
    let cursor = null;
    for (;;) {
      const q = new URLSearchParams({ orderBy: '"k"', limitToFirst: '100' });
      if (cursor) q.set('startAfter', `${JSON.stringify(cursor[0])},${JSON.stringify(cursor[1])}`);
      const page = await (await fetch(`${base}/daily/${day}.json?${q}`)).json();
      if (!page || !Object.keys(page).length) break;
      const rows = Object.entries(page).sort(([a, x], [b, y]) => x.k - y.k || (a < b ? -1 : 1));
      for (const [id, e] of rows) (db.daily[day] ||= {})[id] = e;
      const last = rows[rows.length - 1];
      cursor = [last[1].k, last[0]];
      if (rows.length < 100) break;
    }
  }
  return db;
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

async function verify(worker, day, entries) {
  const all = [...entries.values()];
  const sample = all.length ? Array.from({ length: Math.min(20, all.length) }, () => all[Math.floor(Math.random() * all.length)]) : [];
  const problems = [];
  let board = null;
  for (const e of [all[0], ...sample].filter(Boolean)) {
    const b = await (await fetch(`${worker}/api/daily/${day}?id=${e.id}`)).json();
    board ||= b;
    const own = b.me || b.list.find((x) => x.id === e.id);
    if (!own) { problems.push(`${e.id} missing`); continue; }
    if (own.s !== e.s || own.c !== e.c || own.ts !== e.ts) problems.push(`${e.id} differs`);
    const rank = b.me ? b.above + 1 : 1 + b.list.filter((x) => x.k > own.k).length;
    if (rank !== rankOf(all, e)) problems.push(`${e.id} rank ${rank}, expected ${rankOf(all, e)}`);
  }
  if (board) {
    if (board.n < all.length) problems.push(`count ${board.n} < ${all.length}`);
    const top = [...all].sort((a, b) => b.k - a.k || a.ts - b.ts || (a.id < b.id ? -1 : 1)).slice(0, 10).map((x) => x.k);
    const got = board.list.map((x) => x.k);
    if (board.n === all.length && JSON.stringify(top) !== JSON.stringify(got)) problems.push(`top 10 ${got} ≠ ${top}`);
  }
  return problems;
}

export async function main(argv) {
  const arg = (k) => { const i = argv.indexOf(k); return i >= 0 ? argv[i + 1] : null; };
  const file = arg('--file'), fb = arg('--firebase'), apply = arg('--apply');
  let db;
  if (file) db = JSON.parse(await readFile(file, 'utf8'));
  else if (fb) db = await fromFirebase(fb.replace(/\/+$/, ''), arg('--from') || '20261208', arg('--to') || new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10).replaceAll('-', ''));
  else throw new Error('give --file export.json or --firebase URL');
  const { days, report } = fromExport(db);
  const total = Object.values(days).reduce((n, m) => n + m.size, 0);
  console.log(`read ${report.read} entries: ${total} to import over ${Object.keys(days).length} days, ${report.duplicates} duplicates, ${report.oldFormat} in the old board/ format, invalid: ${JSON.stringify(report.invalid)}`);
  for (const [day, m] of Object.entries(days).sort()) console.log(`  ${day}: ${m.size}`);
  if (!apply) return console.log('dry run: nothing written (add --apply WORKER_URL to import)'), { days, report };
  const token = process.env.IMPORT_TOKEN;
  if (!token) throw new Error('set IMPORT_TOKEN (the same value as the Worker secret)');
  const worker = apply.replace(/\/+$/, '');
  let bad = 0;
  for (const [day, m] of Object.entries(days).sort()) {
    const rows = [...m.values()];
    const sums = { inserted: 0, skipped: 0, invalid: 0 };
    for (let i = 0; i < rows.length; i += 500) {
      const r = await post(worker, token, day, rows.slice(i, i + 500));
      for (const k of Object.keys(sums)) sums[k] += r[k];
      sums.total = r.total;
    }
    const problems = await verify(worker, day, m);
    bad += problems.length;
    console.log(`  ${day}: ${sums.inserted} new, ${sums.skipped} already there, ${sums.invalid} refused, board now ${sums.total}${problems.length ? ' — ' + problems.join('; ') : ' — checked'}`);
  }
  if (bad) throw new Error(bad + ' checks failed');
  console.log('done');
  return { days, report };
}

if (import.meta.url === `file://${process.argv[1]}`) main(process.argv.slice(2)).catch((e) => { console.error(e.message); process.exit(1); });
