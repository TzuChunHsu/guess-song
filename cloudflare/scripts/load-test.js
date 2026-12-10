#!/usr/bin/env node
// A bounded load test of rooms on a LOCAL Worker (never point it at a live one without approval):
//   npx wrangler dev --local --port 8787 --persist-to /tmp/fresh --var MAX_ROOM_PLAYERS:30 --var MAX_ACTIVE_ROOMS:5
//   node scripts/load-test.js --rooms 5 --players 30 --songs 10
// Each room plays a game the way the page does: everyone joins over HTTP and follows the room on a WebSocket,
// pings every 8 s, the host writes each song (3 written ahead, as the game does) and its start time, every
// player answers, the host moves on. Measures how long a write takes to reach every player in the room.
const arg = (k, d) => { const i = process.argv.indexOf(k); return i >= 0 ? +process.argv[i + 1] : d; };
const base = process.env.BASE || 'http://127.0.0.1:8787';
if (!/^http:\/\/(127\.0\.0\.1|localhost):/.test(base) && !process.env.I_HAVE_APPROVAL) throw new Error('local Workers only');
const ROOMS = arg('--rooms', 1), PLAYERS = arg('--players', 12), SONGS = arg('--songs', 10);
const key = () => crypto.randomUUID().replaceAll('-', '');
const ALPHA = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
const stats = { http: 0, httpMs: [], errors: 0, wsIn: 0, wsOut: 0, bytesIn: 0, deliver: [], reconnects: 0 };
async function send(path, method, p, data) {
  const t = performance.now();
  const r = await fetch(base + path, { method, headers: p ? { 'X-Player': p.id, 'X-Session': p.token } : {}, body: data === undefined ? undefined : JSON.stringify(data) });
  stats.http++; stats.httpMs.push(performance.now() - t);
  if (!r.ok) { stats.errors++; throw new Error(method + ' ' + path + ' ' + r.status); }
  return r.json();
}
const pct = (a, p) => { const s = [...a].sort((x, y) => x - y); return s.length ? s[Math.min(s.length - 1, Math.floor(s.length * p))] : 0; };
const u = 'https://audio-ssl.itunes.apple.com/itunes-assets/AudioPreview221/v4/aa/bb/cc/x.plus.aac.p.m4a';
const q = (i) => ({ s: 1000 + i, u, st: 12.5, o: [...Array(6).keys()].map((k) => 1000 + i + k), op: [...Array(6).keys()].map((k) => [1000 + i + k, '歌名' + k, '歌手', 2001]), src: 'Apple Music', art: u, th: u, lk: 'https://music.apple.com/tw/album/x/1?i=2' });

async function room() {
  const code = Array.from(crypto.getRandomValues(new Uint8Array(4)), (n) => ALPHA[n % 32]).join('');
  const path = '/api/rooms/' + code;
  const ps = Array.from({ length: PLAYERS }, (_, i) => ({ id: 'uv3' + key().slice(0, 12), token: key(), n: 'P' + i }));
  const host = ps[0];
  await send(path, 'PUT', host, { host: host.id, st: 'lobby', cfg: { r: SONGS, n: 6, t: 15 }, v: 2, bv: 'load', ts: 0, p: { [host.id]: { n: 'Host', s: 0, c: 0, j: 0, hb: 0 } } });
  for (const p of ps.slice(1)) await send(path + '/p/' + p.id, 'PATCH', p, { n: p.n });
  const waiting = new Map(); // marker -> { t, left }
  const sockets = await Promise.all(ps.map((p) => new Promise((ok, fail) => {
    const ws = new WebSocket(base.replace('http', 'ws') + path + '/ws?presence=1', ['songla', p.id, p.token]);
    // a socket that never gets its first snapshot fails the run instead of hanging it
    const timer = setTimeout(() => { stats.errors++; ws.close(); fail(new Error(`socket for ${p.n} not ready in 10 s`)); }, 10000);
    ws.onerror = () => stats.errors++;
    ws.onmessage = (e) => {
      stats.wsIn++; stats.bytesIn += e.data.length;
      if (e.data === 'pong') return;
      const m = JSON.parse(e.data);
      if (m.room) return clearTimeout(timer), ok(ws);
      for (const k of Object.keys(m.patch || {})) {
        const w = waiting.get(k);
        if (w && --w.left === 0) { stats.deliver.push(performance.now() - w.t); waiting.delete(k); }
      }
    };
    ws.onclose = () => stats.reconnects++;
  })));
  const ping = setInterval(() => sockets.forEach((ws) => { if (ws.readyState === 1) { ws.send('ping'); stats.wsOut++; } }), 8000);
  const write = async (who, data) => { for (const k of Object.keys(data)) waiting.set(k, { t: performance.now(), left: PLAYERS }); await send(path, 'PATCH', who, data); };
  await write(host, { st: 'play', cur: 0, gk: 'g' + key().slice(0, 8), ts: 0, 'q/n0': q(0), 'q/n1': q(1), 'q/n2': q(2) });
  for (let i = 0; i < SONGS; i++) {
    await write(host, { at: Date.now() + 1000 });
    await Promise.all(ps.map((p, j) => new Promise((r) => setTimeout(r, 200 + j * 37 % 1500)).then(() =>
      write(p, { ['a/n' + i + '/' + p.id]: { k: 1000 + i, t: 2.5, p: 800 }, ['p/' + p.id + '/s']: 800 * (i + 1), ['p/' + p.id + '/c']: i + 1 }))));
    const next = { cur: i + 1, at: null };
    if (i + 3 < SONGS) next['q/n' + (i + 3)] = q(i + 3);
    await write(host, i + 1 < SONGS ? next : { st: 'end' });
  }
  clearInterval(ping);
  sockets.forEach((ws) => { ws.onclose = null; ws.close(); });
  // everyone leaves; the room closes itself when the last one goes
  for (const p of ps) await fetch(base + path + '/p/' + p.id, { method: 'DELETE', headers: { 'X-Player': p.id, 'X-Session': p.token } });
}

const t0 = performance.now();
await Promise.all(Array.from({ length: ROOMS }, room));
const secs = (performance.now() - t0) / 1000;
console.log(JSON.stringify({
  rooms: ROOMS, players: PLAYERS, songs: SONGS, seconds: +secs.toFixed(1),
  httpRequests: stats.http, httpErrors: stats.errors, httpP50ms: +pct(stats.httpMs, .5).toFixed(1), httpP95ms: +pct(stats.httpMs, .95).toFixed(1),
  wsMessagesToPlayers: stats.wsIn, wsMessagesFromPlayers: stats.wsOut, kbToPlayers: +(stats.bytesIn / 1024).toFixed(1),
  deliveredToAllP50ms: +pct(stats.deliver, .5).toFixed(1), deliveredToAllP95ms: +pct(stats.deliver, .95).toFixed(1), unexpectedCloses: stats.reconnects,
}));
