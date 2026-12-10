#!/usr/bin/env node
// Rollback help: daily scores that reached the Cloudflare boards after the cutover, written back to Firebase.
//
//   IMPORT_TOKEN=... node scripts/export-cloudflare.js --worker https://guess-song-production.xuzijun0201.workers.dev \
//       --firebase https://guess-song-f9971-default-rtdb.firebaseio.com --from 20261215 [--to 20261220]       (dry run)
//   ... add --apply to write
//
// For each day it takes the Worker's whole board (GET /api/export/daily/DAY, only with the IMPORT_TOKEN
// secret), reads that day of Firebase's daily/ with the paged queries its rules allow, and lists the
// players Firebase doesn't have. --apply writes each of them the way the game does: the entry under
// daily/DAY/DEVICE together with dailyN/DAY + 1, one at a time (the rules only let dailyN grow by one).
// A device Firebase already has is never touched, so running it again changes nothing.
// Firebase's daily/ has to be writable again (the cutover's freeze undone) before --apply.
import { dailyPages, dayRange } from './import-firebase.js';

const getJSON = async (url, init) => {
  const r = await fetch(url, init);
  if (!r.ok) throw new Error(`HTTP ${r.status} for ${url.split('?')[0]}: ${(await r.text()).slice(0, 100)}`);
  return r.json();
};

export async function main(argv) {
  const arg = (k) => { const i = argv.indexOf(k); return i >= 0 ? argv[i + 1] : null; };
  const worker = arg('--worker')?.replace(/\/+$/, ''), fb = arg('--firebase')?.replace(/\/+$/, ''), from = arg('--from');
  const to = arg('--to') || new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10).replaceAll('-', '');
  const apply = argv.includes('--apply'), token = process.env.IMPORT_TOKEN;
  if (!worker || !fb || !/^20\d{6}$/.test(from || '')) throw new Error('give --worker URL --firebase URL --from YYYYMMDD');
  if (!token) throw new Error('set IMPORT_TOKEN (the same value as the Worker secret)');
  const out = {};
  for (const day of dayRange(from, to)) {
    const rows = await getJSON(`${worker}/api/export/daily/${day}`, { headers: { Authorization: 'Bearer ' + token } });
    const have = await dailyPages(fb, day);
    const missing = rows.filter((r) => !have[r.id]);
    out[day] = { cloudflare: rows.length, firebase: Object.keys(have).length, missing: missing.length, written: 0 };
    if (apply)
      for (const r of missing) {
        const n = +(await getJSON(`${fb}/dailyN/${day}.json`)) || 0;
        const entry = { n: r.n, s: r.s, c: r.c, k: r.k, ts: r.ts, ...(r.g ? { g: r.g } : {}) };
        await getJSON(`${fb}/.json`, { method: 'PATCH', body: JSON.stringify({ [`daily/${day}/${r.id}`]: entry, [`dailyN/${day}`]: n + 1 }) });
        out[day].written++;
      }
    const o = out[day];
    console.log(`  ${day}: Cloudflare ${o.cloudflare}, Firebase ${o.firebase}, missing ${o.missing}${apply ? `, written ${o.written}` : ''}`);
  }
  if (!apply) console.log('dry run: nothing written (add --apply to write the missing entries to Firebase)');
  return out;
}

if (import.meta.url === `file://${process.argv[1]}`) main(process.argv.slice(2)).catch((e) => { console.error(e.message); process.exit(1); });
