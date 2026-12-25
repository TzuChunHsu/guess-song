/* ================= 好友對戰 (online battle) =================
   Rooms live in a Firebase Realtime Database, used through its REST API: fetch for writes and a
   server-sent-events stream (EventSource) to follow the room live, so no SDK and no sign-in.
   The host's device picks and checks every song with the same pipeline as a solo game and writes
   each question to the room; every device plays the preview itself, starting together at a time
   given in server time. Room layout (rooms/CODE):
     v, bv (song bank version), host (player id), nm (room name, optional), ts, st ('lobby' | 'play' | 'end'), gk (game id),
     cfg { by, cats, themes, singers, y0, y1, diff, n, t, clip, r, m ('tv' | 'online'), ans ('choice' | 'type' | 'work' = 猜劇名), hp }, cur (question index), at (server ms the question starts),
     q/nI { s song id, u preview, st clip start, o option ids, op options as [id, title, artist, year] (room v2+),
            src, art, th, lk, alt, ch, ce },
     From v2 every question carries its own titles, so players on different versions of the song
     list (an older cached page, or the Netlify copy) can still play together.
     a/nI/PLAYER { k picked song id (-1 time up, -2 can't play), t seconds, p points },
     bad/nI/PLAYER  this question's preview won't load on that device: the host swaps the song before it starts,
     p/PLAYER { n name, j joined, hb heartbeat, s score, c correct, tt seconds spent on correct answers }
   Battle rules (modelled on Kahoot-style speed scoring and the fastest-answer bonus of music quizzes):
     correct = 500 + up to 500 for speed (× 0.6 / × 0.35 after listening longer), +100 per song in a row
     (up to +300), fastest correct answer of the song +200, the last song counts double,
     hard mode costs 200 for a wrong answer; ties go to more correct answers, then the faster total time. */
/* ---- Cloudflare (cloudflare/ in the repository) ----
   Each site talks to its own backend and never falls back to another one; an address not listed here
   gets no online backend at all (battles and the daily board are off, solo play works):
     songla-event.pages.dev and its deployments (*.songla-event.pages.dev)  → guess-song-event
     any branch or deployment of songla (*.songla.pages.dev)                → guess-song-cf-preview
     songla.codegi.org, songla.pages.dev            → guess-song-production once CF_PRODUCTION is true,
                                                      Firebase until then
     localhost / 127.0.0.1 / a file   → ?cf=http://127.0.0.1:8787 for a local Worker, else Firebase (tests)
   A new address for the event (a custom domain) has to be added here first.
   A room is followed over a WebSocket that carries the room once and then only its changes; the Worker
   answers its pings itself and keeps who is online, so there are no heartbeat writes. */
const CF_PRODUCTION = true;
const CF_WORKERS = {
  production: 'https://guess-song-production.xuzijun0201.workers.dev',
  event: 'https://guess-song-event.xuzijun0201.workers.dev',
  staging: 'https://guess-song-cf-preview.xuzijun0201.workers.dev'
};
const cfHost = location.hostname, cfOverride = new URLSearchParams(location.search).get('cf');
const cfLocal = ['localhost', '127.0.0.1', ''].includes(cfHost);
// one label in front of the Pages project, as the Workers' ALLOWED_ORIGINS (cloudflare/origins.js) allow it
const cfSub = project => new RegExp(`^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\\.${project.replace(/\./g, '\\.')}$`).test(cfHost);
const cfSite = location.protocol === 'https:' && !location.port && (cfHost === 'songla-event.pages.dev' || cfSub('songla-event.pages.dev')) ? 'event'
  : location.protocol === 'https:' && !location.port && cfSub('songla.pages.dev') ? 'staging'
  : cfHost === 'songla.codegi.org' || cfHost === 'songla.pages.dev' ? 'production'
  : cfLocal ? 'local' : 'none';
const cfParam = cfSite === 'event' ? CF_WORKERS.event
  : cfSite === 'staging' ? CF_WORKERS.staging
  : cfSite === 'production' ? (CF_PRODUCTION ? CF_WORKERS.production : null)
  : cfSite === 'local' && cfOverride !== null && /^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(cfOverride) ? cfOverride
  : null;
const cfEnabled = cfParam !== null;
const cfBase = cfEnabled ? cfParam + '/api' : '';
const CF_ROOM_MAX_DEFAULT = 20;                      // shown until the Worker says its own (its dashboard's MAX_ROOM_PLAYERS)
let cfRoomMax = CF_ROOM_MAX_DEFAULT;                  // players a room takes (with the host), as the Worker last said
/* the player this tab signs as: the id mpPid() last stored (calling mpPid() without a room could issue a
   new one in a tab that still holds an older-format id, and the Worker would see a different player) */
function cfPlayer(){
  try { const id = sessionStorage.getItem('erg_mp_pid'); if (/^u[a-z0-9]{6,16}$/.test(id || '')) return id; } catch(e){}
  return mp.pid || mpPid();
}
function cfToken(){
  const key = 'cf_session_' + cfBase + '_' + cfPlayer();
  let token = null;
  try { token = sessionStorage.getItem(key); } catch(e){}
  if (!token){
    token = crypto.randomUUID().replaceAll('-', '');
    try { sessionStorage.setItem(key, token); } catch(e){}
  }
  return token;
}
async function cfRequest(method, path, value, signal){
  const init = { method, cache: 'no-store', signal: signal || AbortSignal.timeout(10000) };
  if (method !== 'GET' && path.startsWith('rooms/')) init.headers = { 'X-Player': cfPlayer(), 'X-Session': cfToken() };
  if (value !== undefined) init.body = JSON.stringify(value);
  const start = Date.now();
  const r = await fetch(cfBase + '/' + path, init);
  if (!r.ok){
    const err = new Error('http ' + r.status);
    try { const b = await r.json(); err.code = b && b.error; if (b && +b.max) err.max = +b.max; } catch(e){}
    throw err;
  }
  const time = r.headers.get('X-Server-Time');
  if (time && path.startsWith('rooms/')) clockSample(start, Date.now(), Number(time));
  return r.json();
}
/* Phones pause a page's timers while it is in the background, so on coming back the last message can be long
   ago although the socket is fine. Then (and whenever the ping timer finds it was paused) a ping goes out
   first and the socket gets PING_ASK ms to answer before it counts as gone. */
const CF_PING_ASK = 5000;
function cfListen(path, onData, onState){
  let ws, tree, retry, timeout, pingTimer, askTimer, lastSeen, stopped = false, delay = 500, synced = false, askUntil = 0, ticked = 0;
  const ask = () => {                                // a ping now; judge the socket only after it had time to answer
    const sock = ws;
    if (stopped || !sock || !synced) return;
    if (sock.readyState !== WebSocket.OPEN) return sock.onclose();
    askUntil = Date.now() + CF_PING_ASK;
    try { sock.send('ping'); } catch(e){}
    clearTimeout(askTimer);
    askTimer = setTimeout(() => { if (!stopped && ws === sock && Date.now() - lastSeen >= CF_PING_ASK) sock.onclose(); }, CF_PING_ASK + 100);
  };
  const onVisible = () => { if (document.visibilityState === 'visible') ask(); };
  document.addEventListener('visibilitychange', onVisible);
  function connect(){
    if (stopped) return;
    const started = Date.now();
    const socket = ws = new WebSocket(cfBase.replace(/^http/, 'ws') + '/' + path + '/ws?presence=1', ['songla', cfPlayer(), cfToken()]);
    function reconnect(){
      if (stopped || ws !== socket) return;
      ws = null;
      clearTimeout(timeout);
      clearInterval(pingTimer);
      synced = false; onState('error');
      socket.close();
      retry = setTimeout(connect, delay + Math.random() * 250);
      delay = Math.min(delay * 2, 15000);
    }
    socket.onclose = socket.onerror = reconnect;
    timeout = setTimeout(reconnect, 9000);
    socket.onmessage = e => {
      if (stopped || ws !== socket) return;
      lastSeen = Date.now();
      if (e.data === 'pong') return;
      const event = JSON.parse(e.data);
      if ('room' in event){
        tree = event.room;
        clearTimeout(timeout);
        clearInterval(pingTimer);
        if (tree && +tree.max) cfRoomMax = +tree.max;
        clockSample(started, Date.now(), event.now);
        // the Worker answers 'ping' itself (no code runs, nothing is written or sent to the others)
        ticked = Date.now();
        pingTimer = setInterval(() => {
          const now = Date.now();
          if (now - ticked > 16000) askUntil = now + CF_PING_ASK;   // the timer was paused (page in the background)
          ticked = now;
          if (socket.readyState !== WebSocket.OPEN || (now - lastSeen > 24000 && now >= askUntil)) reconnect();
          else socket.send('ping');
        }, 8000);
        synced = true; delay = 500; onState('open');
      } else if (synced && tree){
        for (const [key, v] of Object.entries(event.patch || {})) tree = treeSet(tree, key, v);
        if (Array.isArray(event.online)) tree.online = event.online;
      } else return;
      onData(tree);
    };
  }
  connect();
  return {
    close(){ stopped = true; document.removeEventListener('visibilitychange', onVisible); clearTimeout(askTimer); clearTimeout(timeout); clearTimeout(retry); clearInterval(pingTimer); ws?.close(); },
    polling: () => false
  };
}
const FB_DEFAULT = 'https://guess-song-f9971-default-rtdb.firebaseio.com';   // the Firebase Realtime Database URL, e.g. https://xxx-default-rtdb.asia-southeast1.firebasedatabase.app
const FB = cfEnabled ? cfBase : cfSite !== 'production' && cfSite !== 'local' ? '' : (() => {
  const ok = u => /^https:\/\/[a-z0-9-]+(\.[a-z0-9-]+)*\.(firebaseio\.com|firebasedatabase\.app)$/i.test(u) || /^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(u);
  let q = ''; try { q = new URLSearchParams(location.search).get('fb') || ''; } catch(e){}
  return [q, FB_DEFAULT].map(u => String(u || '').trim().replace(/\/+$/, '')).find(ok) || '';
})();
const SV_TS = { '.sv': 'timestamp' };
const fb = {
  url: (p, q) => FB + '/' + p + '.json' + (q ? '?' + Object.entries(q).map(([k, v]) => k + '=' + encodeURIComponent(v)).join('&') : ''),
  async req(method, p, body, q, signal){
    if (cfEnabled) return cfRequest(method, p, body, signal);
    const init = { method, cache: 'no-store', signal };
    if (body !== undefined) init.body = JSON.stringify(body);
    const r = await fetch(fb.url(p, q), init);
    if (!r.ok) throw new Error('http ' + r.status);
    const t = await r.text();
    return t ? JSON.parse(t) : null;
  },
  get: (p, q) => fb.req('GET', p, undefined, q),
  put: (p, v) => fb.req('PUT', p, v),
  patch: (p, v, signal) => fb.req('PATCH', p, v, undefined, signal),
  putSilent: (p, v) => fb.req('PUT', p, v, { print: 'silent' }),
  patchSilent: (p, v) => fb.req('PATCH', p, v, { print: 'silent' }),
  del: p => fb.req('DELETE', p),
  async getVersion(p){
    const r = await fetch(fb.url(p), { cache: 'no-store', headers: { 'X-Firebase-ETag': 'true' } });
    const etag = r.headers.get('etag');
    if (!r.ok || !etag) throw new Error('version unavailable');
    return { data: await r.json(), etag };
  },
  async putVersion(p, data, etag){
    const r = await fetch(fb.url(p), { method: 'PUT', cache: 'no-store', headers: { 'If-Match': etag }, body: JSON.stringify(data) });
    if (r.status === 412) return;
    if (!r.ok) throw new Error('http ' + r.status);
    return r.json();
  }
};
/* Try a request again (up to n tries) only after a network failure, a timeout or a server error (5xx): a
   refusal (4xx: no access, a conflict, too large, too many requests) would only be refused again. */
function fbRetryable(e){
  const m = /^http (\d{3})$/.exec(String(e && e.message || ''));
  return !m || +m[1] >= 500;
}
async function fbTry(fn, n = 3){
  for (let i = 0; ; i++){
    try { return await fn(); } catch(e){ if (i >= n - 1 || !fbRetryable(e)) throw e; await sleep(700 * (i + 1)); }
  }
}
/* A write to a room ({ 'p/u…/s': 3200, cur: 4, … }, keys under rooms/CODE). When it has to be sent again,
   only the keys this page hasn't written since go out (a newer write to the same key, a part of it or a key
   that holds it wins), so a write that failed or timed out can't bring an older value back after a newer
   one went out: an older score, an earlier song, an answer from before a new game cleared them. */
const roomWrites = [];                               // this page's recent room writes, oldest first: { seq, code, keys, at }
let roomWriteSeq = 0;
const roomKeysMeet = (a, b) => a === b || a.startsWith(b + '/') || b.startsWith(a + '/');
function roomWrite(code, upd, send){
  const seq = ++roomWriteSeq, keys = Object.keys(upd), now = Date.now();
  while (roomWrites.length && now - roomWrites[0].at > 120000) roomWrites.shift();
  roomWrites.push({ seq, code, keys, at: now });
  return fbTry(() => {
    const left = {};
    for (const k of keys)
      if (!roomWrites.some(w => w.seq > seq && w.code === code && w.keys.some(o => roomKeysMeet(o, k)))) left[k] = upd[k];
    return Object.keys(left).length ? send(left) : null;
  });
}
/* set a value inside a JSON tree by a slash path ("/q/n0"); null removes it */
function treeSet(root, path, val){
  const parts = String(path).split('/').filter(Boolean);
  if (!parts.length) return val == null ? null : val;
  if (root == null || typeof root !== 'object') root = {};
  let o = root;
  for (let i = 0; i < parts.length - 1; i++){
    if (o[parts[i]] == null || typeof o[parts[i]] !== 'object') o[parts[i]] = {};
    o = o[parts[i]];
  }
  const k = parts[parts.length - 1];
  if (val == null) delete o[k]; else o[k] = val;
  return root;
}
/* follow a path live; onData gets the whole subtree after every change.
   Some networks (proxies, school or office Wi-Fi) break event streams, and a database at its connection
   limit turns new ones away: if no data comes through, ask for the subtree now and then instead.
   Polling costs far more than the stream, so it stays the exception: one poll at a time, every
   opts.pollMs() ms (2 s by default), slower after each failure, and every minute or so the stream is
   tried again, taking over the moment it delivers. opts.poll(path, last tree) can ask for only the parts
   that changed (a battle room does: mpPollRoom); without it each poll downloads the whole subtree. */
const FB_POLL_MAX = 30000;                         // slowest poll after failures in a row
const FB_PROBE = 60000, FB_PROBE_MAX = 300000;     // how soon a polling page tries the stream again (doubling up to 5 min)
function fbListen(path, onData, onState, opts = {}){
  if (cfEnabled) return cfListen(path, onData, onState);
  let tree = null, es = null, closed = false, got = false, fails = 0, watchdog = 0;
  const probeFirst = +opts.probeMs || FB_PROBE;
  let polling = false, pollTimer = 0, pollFails = 0, probeTimer = 0, probeWait = probeFirst;
  const pollGap = () => Math.min(FB_POLL_MAX, Math.max(1000, +(opts.pollMs && opts.pollMs()) || 2000) * 2 ** Math.min(pollFails, 4));
  const tick = async () => {
    pollTimer = 0;
    if (closed || !polling) return;
    try {
      const v = await (opts.poll ? opts.poll(path, tree) : fb.get(path));
      pollFails = 0;
      if (closed || !polling) return;
      tree = v; onState('open'); onData(tree);
    } catch(e){
      if (++pollFails >= 3) onState('error');
      if (/http 40[13]/.test(String(e.message))) onState('denied');
    }
    if (!closed && polling) pollTimer = setTimeout(tick, pollGap());
  };
  const startPolling = () => {
    if (closed || polling) return;
    if (es){ es.close(); es = null; }
    clearTimeout(watchdog);
    polling = true; pollFails = 0;
    onState('polling');
    tick();
    probeTimer = setTimeout(probe, probeWait);
  };
  const stopPolling = () => { polling = false; clearTimeout(pollTimer); pollTimer = 0; clearTimeout(probeTimer); probeTimer = 0; probeWait = probeFirst; };
  /* still polling: see whether a stream gets through now (polling carries on meanwhile) */
  const probe = () => { probeTimer = 0; if (!closed && polling && !es) open(); };
  const giveUp = s => {                            // this stream never delivered anything
    if (es !== s) return;
    if (s) s.close();
    es = null; clearTimeout(watchdog);
    if (!polling) return startPolling();
    probeWait = Math.min(FB_PROBE_MAX, probeWait * 2);
    if (!closed) probeTimer = setTimeout(probe, probeWait);
  };
  const open = () => {
    if (closed || es) return;
    let s;
    try { s = new EventSource(fb.url(path)); } catch(e){ return polling ? giveUp(null) : startPolling(); }
    es = s; got = false;                           // fails carries over: streams that keep breaking end in polling
    clearTimeout(watchdog);
    watchdog = setTimeout(() => { if (es === s && !got) giveUp(s); }, 7000);     // nothing arrived: the stream doesn't work here
    s.addEventListener('put', e => {
      if (es !== s) return;
      let m; try { m = JSON.parse(e.data); } catch(err){ return; }
      if (!got){ got = true; clearTimeout(watchdog); if (polling){ stopPolling(); onState('open'); } }   // the stream works (again): stop polling
      fails = 0;
      tree = m.path === '/' ? m.data : treeSet(tree, m.path, m.data);
      onData(tree);
    });
    s.addEventListener('patch', e => {
      if (es !== s) return;
      let m; try { m = JSON.parse(e.data); } catch(err){ return; }
      for (const k in m.data) tree = treeSet(tree, m.path.replace(/\/$/, '') + '/' + k, m.data[k]);
      onData(tree);
    });
    s.addEventListener('cancel', () => { if (es === s) onState('denied'); });
    s.onopen = () => { if (es === s && !polling) onState('open'); };
    s.onerror = () => {
      if (closed || es !== s) return;
      if (polling){ if (!got) giveUp(s); return; }               // a trial stream that doesn't get through yet
      onState('error');
      got = false;                                               // after a break the stream must deliver again before it counts
      if (++fails >= 4) return giveUp(s);
      if (s.readyState === 2){ s.close(); es = null; setTimeout(open, 2500); }   // the browser gave up: reconnect ourselves
    };
  };
  open();
  return { close(){ closed = true; clearTimeout(watchdog); stopPolling(); if (es){ es.close(); es = null; } }, polling: () => polling };
}

/* ---- server clock: every device counts down to the same server time ---- */
const mpClock = { off: 0, samples: [] };
function srvNow(){ return Date.now() + mpClock.off; }
function clockSample(t0, t1, ts){
  if (typeof ts !== 'number' || !isFinite(ts)) return;
  mpClock.samples.push({ rtt: t1 - t0, off: ts - (t0 + t1) / 2, at: t1 });
  mpClock.samples = mpClock.samples.filter(x => t1 - x.at < 180000).slice(-12);
  mpClock.off = mpClock.samples.reduce((a, b) => b.rtt < a.rtt ? b : a).off;   // the quickest round trip is the most exact
}

const MP_ALPHA = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';     // no I/O/0/1, easy to read out loud
const MP_LEAD = 3000;          // countdown before a song starts
const MP_GRACE = 7000;         // extra time on top of the time limit for slow loaders
const MP_HOLD = 5000;          // how long the answer and scores stay up before the next song
const MP_AHEAD = 3;            // questions the host keeps written ahead of the current one (incl. it)
const MP_NET_WAIT = 30000;     // everyone is waiting and the host can't load any song: keep trying this long, then the game ends and says why
const MP_ROOM_LIMIT = 12;                          // Firebase rooms; a Cloudflare Worker sets cfRoomMax from its dashboard
/* the room limit every screen shows: the Worker's own (set in its dashboard), or Firebase's fixed one */
const mpRoomMax = () => cfEnabled ? cfRoomMax : MP_ROOM_LIMIT;
const MP_ROOM_FULL = 'room full';
const mpFullText = () => `這個房間已滿（最多 ${mpRoomMax()} 人，包含房主）`;
const MP_HEARTBEAT = { modern: 10000, legacy: 4000, clock: 30000 };
const MP_PRESENCE = { modern: { player: 30000, host: 35000 }, legacy: { player: 15000, host: 20000 } };
// Old pages generate nine characters after "u" and still accept this longer ID.
// Keep the old cadence and timeouts in any room that still has a legacy player.
const mpModernId = id => /^uv3[a-z0-9]{12}$/.test(id || '');
const mpPresenceMode = room => room && mpModernId(room.host) && Object.keys(room.p || {}).every(mpModernId) ? 'modern' : 'legacy';
const BANK_VER = hashStr(BANK_RAW).toString(36);
/* difficulty presets for battles: everyone in the room plays the same settings */
const MP_DIFF = {
  easy:   { name: '輕鬆', n: 4, t: 20, wrong: 0,   desc: '片段 5 秒 · 4 選 1 · 限時 20 秒 · 有一首歌名相近 · 答錯不扣分' },
  normal: { name: '普通', n: 6, t: 15, wrong: 0,   desc: '片段 3 秒 · 6 選 1 · 限時 15 秒 · 約一半同歌手，其他歌名相近或同性別' },
  hard:   { name: '地獄', n: 9, t: 10, wrong: 200, desc: '片段 1.5 秒 · 9 選 1 · 限時 10 秒 · 大多同歌手，其他歌名相近或同性別、同年代 · 答錯倒扣 200' }
};
const MP_FAST = 200;          // bonus for the fastest correct answer of a song
/* A room can be found by its 4-letter code or by a name: the name is hashed into the code. */
function mpCodeFor(input){
  const raw = String(input || '').normalize('NFKC').trim().replace(/\s+/g, ' ');
  const up = raw.toUpperCase().replace(/\s/g, '');
  if (up.length === 4 && [...up].every(c => MP_ALPHA.includes(c))) return { code: up, name: '' };
  if ([...raw].length < 2) return null;
  let h = hashStr('erg-room|' + raw.toLowerCase()), code = '';
  for (let i = 0; i < 4; i++){ code += MP_ALPHA[h & 31]; h >>>= 5; }
  return { code, name: [...raw].slice(0, 16).join('') };
}
const mpSameName = (a, b) => String(a || '').normalize('NFKC').trim().replace(/\s+/g, ' ').toLowerCase() === String(b || '').normalize('NFKC').trim().replace(/\s+/g, ' ').toLowerCase();
/* someone is still in this room (any heartbeat in the last 5 minutes) */
function mpRoomBusy(room){ return !!room && mpPlayers(room).some(p => Date.now() - (+p.hb || 0) < 5 * 60000); }
const mp = { code: null, pid: null, room: null, sub: null, tick: 0, isHost: false, gameKey: null, roundIdx: -1,
  aud: {}, local: {}, overAt: {}, swaps: {}, preparing: false, noMore: false, producer: false, patching: 0, finalShown: false, busy: false };
const mpArr = x => Array.isArray(x) ? x : Object.values(x || {});     // the database may hand arrays back as objects

function mpPid(code, room){
  let id = null, priorRoom = null;
  try { id = sessionStorage.getItem('erg_mp_pid'); priorRoom = sessionStorage.getItem('erg_mp_room'); } catch(e){}
  if (!/^u[a-z0-9]{6,16}$/.test(id) || (!mpModernId(id) && priorRoom !== code && !room?.p?.[id])){
    id = 'uv3' + Array.from(crypto.getRandomValues(new Uint8Array(12)), b => (b % 36).toString(36)).join('');
    try { sessionStorage.setItem('erg_mp_pid', id); } catch(e){}
  }
  return id;
}
function mpName(input = $('#mp-name'), report = toast){
  const v = [...input.value.normalize('NFKC').trim().replace(/\s+/g, ' ')].slice(0, 12).join('');
  if (!v){ report('先輸入你的暱稱，朋友才認得你'); input.focus(); return ''; }
  input.value = v;
  store.set('mpName', v);
  return v;
}
function mpLink(code){
  const u = new URL(location.href);
  [...u.searchParams.keys()].filter(k => k !== 'fb' && k !== 'cf' && k !== 'debug').forEach(k => u.searchParams.delete(k));
  if (code) u.searchParams.set('room', code);
  u.hash = '';
  return u.toString();
}
/* A room uses the same settings as a solo game (categories, clip, difficulty, choices, time, years)
   plus the song count; "no time limit" isn't offered, a battle needs one. */
const MP_TIMES = [10, 15, 20, 30];
function mpCfgFromSettings(){
  const old = (mp.room && mp.room.cfg) || {};
  const r = +(old.r || store.get('mpRounds', 10)) || 10;
  const diff = DIFF[settings.diff] ? settings.diff : 'normal';
  const sel = selNow();
  return { by: sel.by, cats: sel.cats, themes: sel.themes, singers: sel.singers, y0: settings.y0, y1: settings.y1, diff, n: settings.nopt, t: MP_TIMES.includes(settings.tlimit) ? settings.tlimit : 20, clip: settings.clip, r,
    m: settings.mpm === 'tv' ? 'tv' : 'online', ans: ['type', 'work'].includes(settings.answer) ? settings.answer : 'choice', hp: settings.hostPlays === false ? 0 : 1 };
}
/* 主持模式: the host's screen goes on the TV and is the only one that plays music; everyone answers on a phone.
   The host may play along (choices only: a title typed on the TV would be seen by all). */
const mpTv = c => !!c && c.m === 'tv';
const mpTyping = c => !!c && c.ans === 'type';
function mpWatcher(room, id){ const c = (room && room.cfg) || {}; return mpTv(c) && !!room && id === room.host && (!+c.hp || mpTyping(c)); }
function mpWatching(){ return !!mp.code && !!mp.room && mpWatcher(mp.room, mp.pid); }
function mpTvGuest(){ return !!mp.code && !!mp.room && mpTv(mp.room.cfg) && !mp.isHost; }
function mpPlaying(room, list){ return list.filter(p => !mpWatcher(room, p.id)); }
function mpCfgN(c){ const d = MP_DIFF[c.diff] ? c.diff : 'normal'; return [4, 6, 9].includes(+c.n) ? +c.n : MP_DIFF[d].n; }
const mpRounds = c => Math.max(1, Math.min(30, +(c || {}).r || 10));
function mpCfgT(c){ const d = MP_DIFF[c.diff] ? c.diff : 'normal'; return MP_TIMES.includes(+c.t) ? +c.t : MP_DIFF[d].t; }
function mpCfgCats(c){ const a = mpArr(c.cats).filter(k => CATS.some(x => x[0] === k)); return a.length ? a : ['zh']; }
/* which songs the room plays: by language (rooms from older versions only have cats), theme or singer */
function mpCfgSel(c){ return cleanSel({ by: c.by, cats: mpCfgCats(c), themes: mpArr(c.themes), singers: mpArr(c.singers), ask: c.ans === 'work' ? 'work' : '' }); }   // ask: 猜劇名
function mpCfgText(c){
  const sel = mpCfgSel(c), d = MP_DIFF[c.diff] ? c.diff : 'normal';
  return `${mpTv(c) ? '📺 主持模式' : '📱 線上對戰'} · ${selLabel(sel)} · ${rangeLabel(+c.y0 || MINY, +c.y1 || MAXY)} · ${c.clip === 'chorus' ? '只出副歌' : '隨機片段'} · ${MP_DIFF[d].name}${MP_DIFF[d].wrong ? `（答錯倒扣 ${MP_DIFF[d].wrong}）` : ''} · ${mpTyping(c) ? '打字輸入' : mpCfgN(c) + ' 選 1'} · 限時 ${mpCfgT(c)} 秒 · ${+c.r || 10} 首 · 共 ${poolSel(sel, +c.y0 || MINY, +c.y1 || MAXY).length} 首可抽`;
}
/* the host's settings panel sits in the room; everyone else sees the summary */
function mpPlaceOpts(){
  const el = $('#opts-wrap');
  if (!el) return;
  const inRoom = $('#lobby').classList.contains('active') && mp.isHost && !!mp.room;
  const slot = inRoom ? $('#lb-opts-slot') : $('#opts-home-slot');
  if (el.parentNode === slot) return;
  if (inRoom) mpAdoptCfg();                       // show the room's settings, not this phone's last solo ones
  slot.appendChild(el);
  el.hidden = false;
}
function mpAdoptCfg(){
  const c = (mp.room && mp.room.cfg) || {};
  const { by, cats, themes, singers } = mpCfgSel(c);
  Object.assign(settings, { by, cats, themes, singers });
  settings.y0 = Math.max(MINY, Math.min(MAXY, +c.y0 || MINY));
  settings.y1 = Math.max(settings.y0, Math.min(MAXY, +c.y1 || MAXY));
  settings.diff = DIFF[c.diff] ? c.diff : 'normal';
  settings.nopt = mpCfgN(c);
  settings.tlimit = mpCfgT(c);
  settings.clip = c.clip === 'chorus' ? 'chorus' : 'random';
  settings.mpm = mpTv(c) ? 'tv' : 'online';
  settings.answer = c.ans === 'work' ? 'work' : mpTyping(c) ? 'type' : 'choice';
  settings.hostPlays = c.hp == null ? true : !!+c.hp;
  settings.mode = 'battle';
  store.set('settings', settings);
  renderHome();
}
let mpCfgTimer = 0;
function mpSettingsChanged(){
  if (!mp.code || !mp.isHost || !mp.room || mp.room.st !== 'lobby' || !$('#lobby').classList.contains('active')) return;
  clearTimeout(mpCfgTimer);
  mpCfgTimer = setTimeout(() => {
    if (!mp.code || !mp.isHost || !mp.room || mp.room.st !== 'lobby') return;
    mpPatchRoom({ cfg: mpCfgFromSettings() }); mpRender();
  }, 250);
}
function mpStartLabel(){
  if (!mp.code) return '建立房間';
  return mp.isHost && mp.room && mp.room.st === 'lobby' ? `用這些設定 · 回到房間 ${mp.code}` : `回到房間 ${mp.code}`;
}
function mpBusy(on){
  mp.busy = on;
  $('#mp-join').disabled = on || !FB;
  $('#btn-start').disabled = on || $('#btn-start').disabled;
  $('#invite-join').disabled = on || !mpInviteCode || !FB;
  $('#invite-home').disabled = on;
  $('#invite-join').textContent = on ? '加入中…' : '加入房間';
  if (!on) renderHome();
}
function mpPlayers(room){ return Object.entries((room && room.p) || {}).filter(([, p]) => p && typeof p === 'object').map(([id, p]) => Object.assign({ id }, p)); }
const mpPlayerStale = room => MP_PRESENCE[mpPresenceMode(room)].player;
/* who is in the room right now: a Cloudflare room says so itself (room.online), a Firebase room by heartbeats */
const mpPlayerActive = (room, p, now) => Array.isArray(room.online) ? room.online.includes(p.id) : now - (+p.hb || 0) < mpPlayerStale(room);
function mpActive(room, now){ return mpPlayers(room).filter(p => mpPlayerActive(room, p, now)); }
/* the TV host's screen stays on during a party */
let mpWake = null;
async function mpKeepAwake(on){
  try {
    if (on && !mpWake && navigator.wakeLock && document.visibilityState === 'visible'){ mpWake = await navigator.wakeLock.request('screen'); mpWake.addEventListener('release', () => { mpWake = null; }); }
    else if (!on && mpWake){ const w = mpWake; mpWake = null; await w.release(); }
  } catch(e){}
}
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && !mp.paused && document.body.classList.contains('tv-host')) mpKeepAwake(true); });
function mpBodyClass(room){
  const tv = !!room && mpTv(room.cfg);
  document.body.classList.toggle('tv-host', tv && mp.isHost);
  document.body.classList.toggle('tv-guest', tv && !mp.isHost);
  document.body.classList.toggle('tv-watch', tv && mpWatcher(room, mp.pid));
  if (!room) $('#game').classList.remove('mp-many');
  mpKeepAwake(tv && mp.isHost);
}
function mpT(room){ return mpCfgT((room && room.cfg) || {}); }

/* ---- create / join / leave ---- */
async function mpCreate(){
  if (!FB || mp.busy) return;
  const name = mpName();
  if (!name) return;
  const why = pickProblem(); if (why) return nudgePick(why);
  const rn = [...($('#mp-room').value || '').normalize('NFKC').trim().replace(/\s+/g, ' ')].slice(0, 16).join('');
  const named = rn ? mpCodeFor(rn) : null;      // a 4-letter name such as "test" simply becomes the room code TEST
  if (rn && !named) return toast('房間名稱至少要 2 個字');
  mpBusy(true);
  try {
    let code = null, pid;
    if (named){
      const ex = { p: await fb.get(`rooms/${named.code}/p`) };     // who is in it is all that matters here
      pid = mpPid(named.code, ex);
      if (ex && mpRoomBusy(ex) && !(ex.p && ex.p[pid])) return toast(`「${rn}」這個房間名稱正在使用中，換一個名稱`);
      code = named.code;
      store.set('mpRoomName', rn);
    } else {
      for (let i = 0; i < 6 && !code; i++){
        const c = Array.from(crypto.getRandomValues(new Uint8Array(4)), b => MP_ALPHA[b % MP_ALPHA.length]).join('');
        const ex = { p: await fb.get(`rooms/${c}/p`) };
        if (!mpRoomBusy(ex)) code = c;                                 // unused, or abandoned
      }
    }
    if (!code) throw new Error('no code');
    if (!pid) pid = mpPid(code);
    const t0 = Date.now();
    const room = await fb.put(`rooms/${code}`, Object.assign({ v: 2, bv: BANK_VER, host: pid, ts: SV_TS, st: 'lobby', cfg: mpCfgFromSettings(), p: { [pid]: { n: name, j: SV_TS, hb: SV_TS, s: 0, c: 0 } } }, named ? { nm: rn } : {}));
    clockSample(t0, Date.now(), room && room.ts);
    mpEnter(code, pid);
  } catch(e){ toast(e.code === 'too_many_rooms' ? '現在開著的房間太多了，請稍後再試，或加入朋友的房間' : '建立房間失敗，請確認網路後再試'); }
  finally { mpBusy(false); }
}
async function mpJoin(raw, input = $('#mp-name'), report = toast){
  if (!FB || mp.busy) return;
  const target = mpCodeFor(raw);
  if (!target) return report('輸入 4 碼房號，或房主取的房間名稱');
  const code = target.code;
  if (mp.code === code){
    if (mp.paused) return mpAgain();
    show(mp.room?.st === 'play' ? 'game' : 'lobby');
    return;
  }
  const name = mpName(input, report);
  if (!name) return;
  mpBusy(true);
  try {
    if (mp.code) await mpLeave();
    const room = await mpRoomLite(`rooms/${code}`, false);
    if (!room || !room.host || (target.name && !mpSameName(room.nm, target.name))) return report(target.name ? `找不到「${target.name}」這個房間，確認一下名稱或改用房號` : '找不到這個房間，請向房主確認');
    if (room.bv && room.bv !== BANK_VER && !(+room.v >= 2)) return showModal('房主的遊戲版本比較舊', '這個房間是用舊版遊戲開的，題目會對不上。請房主重新整理頁面（或按下面的連結打開最新版），再開一次房間。', [{ label: '知道了' }]);
    const { pid, player } = await mpAdmit(code, room, name);
    $('#mp-name').value = input.value = player.n;
    if (player.n !== name){
      store.set('mpName', player.n);
      toast(`房間裡已經有人叫這個名字，你改叫「${player.n}」`);
    }
    mpEnter(code, pid);
  } catch(e){ report(e.message === MP_ROOM_FULL ? mpFullText() : '加入失敗，請確認網路後再試'); }
  finally { mpBusy(false); }
}
/* Compare-and-set the small roster so simultaneous visitors cannot claim the same last place.
   Existing players keep their place and scores, even in a full room. */
async function mpAdmit(code, room, name, pid, session){
  if (cfEnabled) return cfAdmit(code, room, name, pid, session);
  const path = `rooms/${code}/p`;
  for (let attempt = 0; attempt <= MP_ROOM_LIMIT; attempt++){
    const { data: p, etag } = await fb.getVersion(path);
    if (!p || !Object.keys(p).length) throw new Error('room closed');
    if (session && mp.session !== session) return;
    pid ||= mpPid(code, { p });
    const me = p[pid];
    const now = srvNow();
    if (!me && Object.keys(p).length >= MP_ROOM_LIMIT && room.st === 'lobby'){
      const stale = mpPlayerStale({ host: room.host, p });
      for (const other of mpPlayers({ p })){
        if (other.id !== room.host && now - (+other.hb || 0) >= stale) delete p[other.id];
      }
    }
    if (!me && Object.keys(p).length >= MP_ROOM_LIMIT) throw new Error(MP_ROOM_FULL);
    let nick = session && me?.n ? me.n : name;
    const taken = new Set(mpPlayers({ p }).filter(other => other.id !== pid && now - (+other.hb || 0) < 60000).map(other => String(other.n || '').toLowerCase()));
    for (let suffix = 2; taken.has(nick.toLowerCase()); suffix++) nick = name + suffix;
    p[pid] = { j: SV_TS, s: 0, c: 0, ...me, n: nick, hb: SV_TS };
    const t0 = Date.now();
    const saved = await fb.putVersion(path, p, etag);
    if (saved === undefined){ await sleep(50 + cryptoRnd() * 100 * (attempt + 1)); continue; }
    const player = saved?.[pid];
    if (!player) throw new Error('player missing');
    clockSample(t0, Date.now(), player.hb);
    return { pid, player };
  }
  throw new Error('roster busy');
}
/* Cloudflare: the Worker admits a player (one write; it keeps the room under its player limit) */
async function cfAdmit(code, room, name, pid, session){
  pid ||= mpPid(code, room);
  const me = room.p && room.p[pid];
  let nick = session && me?.n ? me.n : name;
  const online = Array.isArray(room.online) ? room.online : mpPlayers(room).filter(p => +p.hb > 0).map(p => p.id);
  const taken = new Set(mpPlayers(room).filter(o => o.id !== pid && online.includes(o.id)).map(o => String(o.n || '').toLowerCase()));
  for (let suffix = 2; taken.has(nick.toLowerCase()); suffix++) nick = name + suffix;
  try {
    const player = await fb.patch(`rooms/${code}/p/${pid}`, { n: nick });
    if (+room.max) cfRoomMax = +room.max;
    return { pid, player };
  } catch(e){
    if (e.code === 'room_full'){ if (e.max) cfRoomMax = e.max; throw new Error(MP_ROOM_FULL); }
    if (e.message === 'http 404') throw new Error('room closed');
    throw e;
  }
}
function mpEnter(code, pid){
  mpStop(false);
  Object.assign(mp, { code, pid, room: null, isHost: false, gameKey: null, roundIdx: -1, aud: {}, local: {}, overAt: {}, preparing: false, noMore: false, producer: false, patching: 0, finalShown: false, boardHtml: '', lobbyHtml: '' });
  mp.session = {};
  try { sessionStorage.setItem('erg_mp_room', code); } catch(e){}
  if ($('#invite').classList.contains('active')){
    try { history.replaceState(history.state, '', mpLink(null)); } catch(e){}
  }
  $('#mp-code').value = code;
  mpSeen.input = Date.now();
  mpConnect();
  $('#lb-code').textContent = code;
  // until the room arrives nobody gets host buttons
  $('#lb-host').hidden = true; $('#lb-start').hidden = true; $('#lb-wait').hidden = false; $('#lb-wait').textContent = '連線中…';
  $('#lb-players').innerHTML = ''; $('#lb-name').hidden = true; $('#lb-cfg').textContent = '';
  show('lobby');
  try { history.replaceState(history.state, '', mpLink(code)); } catch(e){}
}
function mpConnect(){
  mp.ready = false;
  mp.hbAt = mp.clockAt = performance.now();
  mp.sub = fbListen(`rooms/${mp.code}`, mpOnRoom, mpOnNet, MP_LISTEN);
  mp.tick = setInterval(mpTick, 250);
}
function mpStop(clearUrl){
  if (mp.sub) mp.sub.close();
  mp.hbRequest?.abort();
  clearInterval(mp.tick); clearTimeout(mp.netTimer);
  mp.session = mp.resuming = mp.hbRequest = null;
  mp.ready = false;
  mp.paused = ''; $('#mp-pause').hidden = true;
  if (G && G.mode === 'battle'){ G.dead = true; G.queue.forEach(q => audioPool.release(q.audio)); G.queue = []; }
  Object.values(mp.aud).forEach(a => audioPool.release(a.audio));
  Object.values(mp.local).forEach(it => audioPool.release(it.audio));
  Object.assign(mp, { code: null, room: null, sub: null, isHost: false, gameKey: null, roundIdx: -1, aud: {}, local: {}, overAt: {} });
  mpBodyClass(null);
  $('#mp-net').hidden = true;
  if (clearUrl){
    try { sessionStorage.removeItem('erg_mp_room'); } catch(e){}
    try { history.replaceState(null, '', mpLink(null)); } catch(e){}
  }
}
async function mpLeave(){
  const code = mp.code, pid = mp.pid, paused = mp.paused;
  let room = mp.room;
  mpStop(true);
  if (!code || !room) return;
  if (cfEnabled){ try { await fb.del(`rooms/${code}/p/${pid}`); } catch(e){} return; }   // the Worker passes the host on, or closes the room
  try {
    if (paused){
      room = await mpRoomLite(`rooms/${code}`);
      if (!room?.p?.[pid]) return;
    }
    const others = mpActive(room, srvNow()).filter(p => p.id !== pid).sort((a, b) => (+a.j || 0) - (+b.j || 0));
    if (!others.length) await fb.del(`rooms/${code}`);
    else {
      const upd = { [`p/${pid}`]: null };
      if (room.host === pid) upd.host = others[0].id;
      await fb.patchSilent(`rooms/${code}`, upd);
    }
  } catch(e){}
}
function mpGone(msg){
  const wasIn = !!mp.code;
  mpStop(true);
  if (!wasIn) return;
  if (G && G.mode === 'battle') G.dead = true;
  stopPlayback(); stopTimer();
  showModal('房間已關閉', msg, [{ label: '回主選單', primary: true, fn: goHome }]);
}
async function mpHeartbeat(){
  if (!mp.sub || mp.hbRequest) return;
  const sub = mp.sub, t0 = Date.now(), request = new AbortController();
  mp.hbRequest = request;
  mp.hbAt = mp.clockAt = performance.now();
  const timeout = setTimeout(() => request.abort(), MP_HEARTBEAT.modern);
  try {
    const v = await fb.patch(`rooms/${mp.code}/p/${mp.pid}`, { hb: SV_TS }, request.signal);
    if (mp.sub === sub) clockSample(t0, Date.now(), v?.hb);
  } catch(e){} finally {
    clearTimeout(timeout);
    if (mp.hbRequest === request) mp.hbRequest = null;
  }
}
function mpOnNet(state){
  if (state === 'open'){ clearTimeout(mp.netTimer); mp.netTimer = 0; $('#mp-net').hidden = true; }
  else if (state === 'error'){ if (!mp.netTimer) mp.netTimer = setTimeout(() => { if (mp.code) $('#mp-net').hidden = false; }, 2500); }
  else if (state === 'denied') mpGone('線上資料庫拒絕讀取這個房間，可能是資料庫的規則沒有設定好。');
}
function mpOnRoom(room){
  if (!mp.code) return;
  if (!room || typeof room !== 'object' || !room.host){ mpGone('房主已經關閉了這個房間。'); return; }
  mp.room = room;
  mp.ready = true;
  mp.isHost = room.host === mp.pid;
  mpBodyClass(room);
  mpRender();
}
/* write to the room and apply it locally right away, so the next tick doesn't repeat it */
function mpPatchRoom(v){
  if (!mp.code) return Promise.resolve();
  const code = mp.code, session = mp.session;
  for (const k in v) treeSet(mp.room, k, v[k]);
  mp.isHost = !!mp.room && mp.room.host === mp.pid;
  mp.patching++;
  return roomWrite(code, v, w => fb.patchSilent(`rooms/${code}`, w)).catch(() => toast('房間連線不順，請確認網路')).finally(() => { if (mp.session === session) mp.patching--; });
}
function mpTick(){
  if (!mp.ready) return;
  const why = mpPauseDue(Date.now());
  if (why) return mpPause(why);
  const t = performance.now();
  if (!cfEnabled && (t - mp.hbAt >= MP_HEARTBEAT[mpPresenceMode(mp.room)] || t - mp.clockAt >= MP_HEARTBEAT.clock)) mpHeartbeat();
  const now = srvNow();
  mpMaybeTakeOver(now);
  mpRender();
}

/* ---- let go of the room while nobody is looking ----
   Every open room page holds one of the database's simultaneous connections (the free plan has 100),
   so a page left in the background, or left alone in the lobby or on the final scores, closes its
   stream and stops its heartbeat. On the final scores it waits for the return-to-room button.
   The TV host keeps its connection while hosting or waiting in the lobby. */
const MP_PAUSE = { hidden: 60000, hiddenPlay: 5 * 60000, idle: 15 * 60000, result: 5 * 60000 };
const MP_LISTEN = { pollMs: () => mp.room && mp.room.st === 'play' ? 2000 : 4000, poll: (path, last) => mpPollRoom(path, last) };   // when streams don't get through

/* ---- polling a room without downloading all of it ----
   Late in a game a room is 15–30 KB, nearly all of it the questions (about 1.2 KB each) and the answers to
   songs already over, none of which changes any more. Asking for the whole room every 2 s cost a polling
   player 25 MB or more an hour (pages before 12/8 asked every second, and that was most of the bill).
   A poll now asks for the parts that change: the room's own fields and the players, the answers to the song
   being played, which questions exist (keys only), and a question itself only when it is new to this page
   or becomes the one being played (the host may have swapped it meanwhile): a few KB at most.
   The small lobby is still read whole. Room keys sort as:  a | at bad bv cfg cur ext gk host nm p | q | st ts v */
const ROOM_MID = { orderBy: '"$key"', startAt: '"at"', endAt: '"p"' };     // everything between the answers and the questions
const ROOM_END = { orderBy: '"$key"', startAt: '"r"' };                    // st, ts, v
async function mpRoomLite(path, includePlayers = true){
  if (cfEnabled) return fb.get(path);                   // the Worker leaves the questions and answers out itself
  const [mid, end] = await Promise.all([fb.get(path, includePlayers ? ROOM_MID : { ...ROOM_MID, endAt: '"o"' }), fb.get(path, ROOM_END)]);
  return mid || end ? Object.assign({}, mid, end) : null;
}
async function mpPollRoom(path, prev){
  if (!prev || typeof prev !== 'object' || !prev.host || prev.st === 'lobby') return fb.get(path);   // the first look, and the lobby: all of it
  const was = +prev.cur || 0, playing = prev.st === 'play';
  const rounds = r => Math.max(1, Math.min(30, +((r.cfg || {}).r) || 10));
  const win = (r, c) => [...Array(MP_AHEAD).keys()].map(d => c + d).filter(k => k < rounds(r));   // the questions written ahead
  const gaps = playing && win(prev, was).some(k => !(prev.q && prev.q['n' + k]));
  // a poll is usually three small reads: the room without its questions and answers (two key ranges), and
  // the answers to the song being played; which questions exist is asked only while one is still missing here
  const [lite, ans0, keys0] = await Promise.all([
    mpRoomLite(path),
    playing ? fb.get(`${path}/a/n${was}`) : null,
    gaps ? fb.get(`${path}/q`, { shallow: 'true' }) : null
  ]);
  if (!lite || !lite.host) return lite;                                     // the room was closed
  const room = Object.assign({}, lite);
  const fresh = lite.gk !== prev.gk || lite.st === 'lobby';                 // a new game, or back in the lobby: nothing carries over
  room.q = fresh ? {} : Object.assign({}, prev.q);
  room.a = fresh ? {} : Object.assign({}, prev.a);
  if (lite.st !== 'play') return room;                                      // the final scores need only the players
  const cur = +lite.cur || 0, setA = (k, v) => { if (v) room.a['n' + k] = v; else delete room.a['n' + k]; };
  let keys = gaps && !fresh ? keys0 : undefined;
  const more = [];
  if (playing && !fresh) setA(was, ans0);                                   // the song that was being played, as it stands now
  if (!playing || fresh || cur !== was) more.push(fb.get(`${path}/a/n${cur}`).then(v => setA(cur, v)));
  if (keys === undefined && win(lite, cur).some(k => !room.q['n' + k])) more.push(fb.get(`${path}/q`, { shallow: 'true' }).then(v => { keys = v; }));
  await Promise.all(more);
  if (keys !== undefined){
    const have = keys && typeof keys === 'object' ? keys : {};
    // swapped out (but not a question this host has just written and the database may not show yet)
    for (const n of Object.keys(room.q)) if (!have[n] && !(mp.isHost && mp.local[+n.slice(1)])) delete room.q[n];
    for (const k of win(lite, cur)) if (have['n' + k] && !room.q['n' + k]) room.q['n' + k] = null;   // there now: fetched below
  }
  const started = !!lite.at && srvNow() >= +lite.at;
  const get = [];
  for (const k of win(lite, cur)){
    const n = 'n' + k;
    if (!(n in room.q)) continue;
    const renew = k === cur && (fresh || cur !== was || lite.at !== prev.at);   // it is the song now (again): the host may have swapped it
    const failed = mp.aud[k] && mp.aud[k].ok === false && !(k === cur && started);   // won't play here: wait for the host's swap
    if (!room.q[n] || renew || failed) get.push(fb.get(`${path}/q/${n}`).then(v => { if (v) room.q[n] = v; else delete room.q[n]; }));
  }
  await Promise.all(get);
  return room;
}
const mpSeen = { hiddenAt: document.visibilityState === 'hidden' ? Date.now() : 0, input: Date.now() };
function mpPauseDue(now){
  const room = mp.room;
  if (!mp.code || mp.paused || !room) return '';
  if (room.st === 'end' && $('#result').classList.contains('active')){
    return now - mpSeen.input >= MP_PAUSE.result || (mpSeen.hiddenAt && now - mpSeen.hiddenAt >= MP_PAUSE.hidden) ? 'result' : '';
  }
  if (mpTv(room.cfg) && mp.isHost) return '';
  const play = room.st === 'play';
  if (mpSeen.hiddenAt && now - mpSeen.hiddenAt > (play ? MP_PAUSE.hiddenPlay : MP_PAUSE.hidden)) return 'hidden';
  if (!play && now - mpSeen.input > MP_PAUSE.idle) return 'idle';
  return '';
}
function mpPause(why){
  if (!mp.code || mp.paused) return;
  mp.paused = why;
  if (mp.sub){ mp.sub.close(); mp.sub = null; }
  mp.hbRequest?.abort(); mp.hbRequest = null;
  clearInterval(mp.tick); mp.tick = 0;
  if (why === 'result') mpKeepAwake(false);
  clearTimeout(mp.netTimer); mp.netTimer = 0; $('#mp-net').hidden = true;
  const note = $('#mp-pause');
  note.textContent = why === 'result' ? '已暫停連線 · 按下方的按鈕回房間' : '已暫停連線（節省線上名額）· 點一下就接回房間';
  note.hidden = false;
}
function mpResume(){
  if (!mp.code || !mp.paused) return;
  if (mp.resuming) return mp.resuming;
  const { code, pid, session } = mp;
  mp.resuming = (async () => {
    try {
      const room = await mpRoomLite(`rooms/${code}`, false);
      if (mp.session !== session) return;
      if (!room?.host) return mpGone('房主已經關閉了這個房間。');
      if (cfEnabled){                                   // take the place back (the Worker keeps it while the room lives)
        await cfAdmit(code, room, store.get('mpName', '') || '玩家', pid, session);
        if (mp.session !== session) return;
        mp.paused = '';
        mpSeen.input = Date.now();
        $('#mp-pause').hidden = true;
        mpConnect();
        return room;
      }
      // Update only the heartbeat if the player still has their place.
      const path = `rooms/${code}/p/${pid}/hb`;
      const { data, etag } = await fb.getVersion(path);
      if (mp.session !== session) return;
      const t0 = Date.now();
      const hb = typeof data === 'number' ? await fb.putVersion(path, SV_TS, etag) : undefined;
      if (mp.session !== session) return;
      if (hb === undefined) await mpAdmit(code, room, store.get('mpName', '') || '玩家', pid, session);
      else clockSample(t0, Date.now(), hb);
      if (mp.session !== session) return;
      mp.paused = '';
      mpSeen.input = Date.now();
      $('#mp-pause').hidden = true;
      mpConnect();
      return room;
    } catch(e){
      if (mp.session === session) toast(e.message === MP_ROOM_FULL ? mpFullText() : '房間連線不順，請確認網路後再試');
    } finally {
      if (mp.session === session) mp.resuming = null;
    }
  })();
  return mp.resuming;
}
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'hidden'){ mpSeen.hiddenAt = Date.now(); return; }
  mpSeen.hiddenAt = 0; mpSeen.input = Date.now();
  if (mp.paused && mp.paused !== 'result') mpResume();
});
['pointerdown', 'keydown', 'touchstart'].forEach(t => document.addEventListener(t, () => {
  mpSeen.input = Date.now();
  if (mp.paused && mp.paused !== 'result') mpResume();
}, { capture: true, passive: true }));
function mpMaybeTakeOver(now){
  const room = mp.room;
  if (Array.isArray(room.online) || mp.isHost || mp.patching) return;   // the Worker hands the room over itself
  const host = room.p && room.p[room.host];
  if (host && now - (+host.hb || 0) < MP_PRESENCE[mpPresenceMode(room)].host) return;
  const act = mpActive(room, now).sort((a, b) => (+a.j || 0) - (+b.j || 0) || (a.id < b.id ? -1 : 1));
  if (act.length && act[0].id === mp.pid){ mpPatchRoom({ host: mp.pid }); toast('房主斷線了，由你接手當房主'); }
}

/* ---- what each device shows ---- */
function mpRender(){
  const room = mp.room;
  if (!room || !mp.code) return;
  const now = srvNow();
  if (room.st === 'lobby'){
    if (mp.gameKey){ mp.gameKey = null; if (G && G.mode === 'battle') G.dead = true; stopPlayback(); stopTimer(); }
    if ($('#game').classList.contains('active') || $('#result').classList.contains('active')) show('lobby');
    if ($('#lobby').classList.contains('active')) mpRenderLobby(now);
    if ($('#home').classList.contains('active')) $('#btn-start').textContent = mpStartLabel();
    if (mp.isHost) mpPrewarm(room);
    return;
  }
  if (room.gk && mp.gameKey !== room.gk) mpStartLocal(room);
  if (room.st === 'play' && G && G.mode === 'battle') G.rounds = mpRounds(room.cfg);   // the room's count, whatever this page saw when the game began
  if (room.st === 'play') mpRenderPlay(now);
  else if (room.st === 'end'){ mpShowFinal(); if ($('#lobby').classList.contains('active')) mpRenderLobby(now); }
  if (mp.isHost && room.st === 'play') mpHostDuties(now);
}
function mpRenderLobby(now){
  const room = mp.room;
  const act = new Set(mpActive(room, now).map(p => p.id));
  const ps = mpPlayers(room).filter(p => act.has(p.id) || p.id === mp.pid).sort((a, b) => (+a.j || 0) - (+b.j || 0));
  const tv = mpTv(room.cfg);
  const html = ps.map(p => `<li class="pl${p.id === mp.pid ? ' me' : ''}"><span class="pl-rank">${p.id === room.host ? (tv ? '📺' : '👑') : '🎧'}</span><span class="pl-name">${esc(p.n || '玩家')}${p.id === mp.pid ? '<small>你</small>' : ''}</span>${p.id === room.host ? `<span class="pl-round">${tv ? (mpWatcher(room, p.id) ? '主持（不計分）' : '主持＋一起玩') : '房主'}</span>` : ''}</li>`).join('');
  if (html !== mp.lobbyHtml){ mp.lobbyHtml = html; $('#lb-players').innerHTML = html; }
  $('#lb-code').textContent = mp.code;
  $('#lb-name').hidden = !room.nm;
  $('#lb-name').textContent = room.nm ? `房間名稱「${room.nm}」· 朋友輸入名稱或房號都能加入` : '';
  $('#lb-count').textContent = `玩家 · ${mpPlaying(room, ps).length} 人${tv && mpWatcher(room, room.host) ? ' ＋ 主持人' : ''} · 上限 ${mpRoomMax()} 人`;
  // TV host: a big code and a QR code the others scan from the couch
  $('#lb-tv').hidden = !(tv && mp.isHost);
  if (tv && mp.isHost){
    const link = mpLink(mp.code);
    $('#lb-code2').textContent = mp.code;
    if (mp.qrFor !== link){ mp.qrFor = link; drawQr($('#lb-qr'), link); }
  }
  $$('#lb-mpm button').forEach(b => b.classList.toggle('on', b.dataset.m === (tv ? 'tv' : 'online')));
  $('#lb-hp-wrap').hidden = !tv;
  $('#lb-hp').checked = !!+(room.cfg || {}).hp && !mpTyping(room.cfg);
  $('#lb-hp').disabled = mpTyping(room.cfg);
  $('#lb-hp-note').textContent = mpTyping(room.cfg) ? '打字模式時房主只主持（在電視上打字大家都看得到）' : '在大螢幕上點選項，畫面不會標出你選哪個';
  const c = room.cfg || {};
  const d = MP_DIFF[c.diff] ? c.diff : 'normal';
  $('#lb-cfg').textContent = mpCfgText(c);
  $('#lb-rules-wrong').hidden = !MP_DIFF[d].wrong;
  mpPlaceOpts();
  $('#lb-host').hidden = !mp.isHost;
  $('#lb-start').hidden = !mp.isHost;
  $('#lb-wait').hidden = mp.isHost;
  $('#lb-wait').textContent = room.st === 'end' ? '這局結束了，等房主開下一局…' : '等房主按開始…';
  $$('#lb-rounds button').forEach(b => b.classList.toggle('on', +b.dataset.r === (+c.r || 10)));
  const why = pickProblem(mpCfgSel(c), +c.y0 || MINY, +c.y1 || MAXY);
  $('#lb-start').disabled = !!why;
  const np = mpPlaying(room, ps).length;
  $('#lb-start').textContent = why ? why.replace(/：.*$/, '') : tv && !np ? '等玩家用手機加入…' : np > 1 || (tv && np) ? `開始對戰 · ${np} 人` : '開始（朋友還沒進來，也可以先自己試玩）';
  if (tv && !np) $('#lb-start').disabled = true;
}
function mpRankText(){
  const room = mp.room;
  if (!room || !G) return '';
  const now = srvNow();
  const ps = mpPlaying(room, mpPlayers(room).filter(p => p.id === mp.pid || mpPlayerActive(room, p, now) || +p.s > 0));
  if (mpWatching()) return `${ps.length} 人作答中`;
  const rank = 1 + ps.filter(p => p.id !== mp.pid && (+p.s || 0) > G.score).length;
  return ps.length > 1 ? `第 ${rank} 名 · ${ps.length} 人` : '';
}
/* the settings that decide which songs can come up (the song count doesn't) */
function mpCfgKey(c){ return JSON.stringify([selKey(mpCfgSel(c)), +c.y0 || MINY, +c.y1 || MAXY, c.clip === 'chorus']); }   // what decides which songs can come up
function mpNewG(c){
  dropNext();                                                    // a battle: free the songs made ready for a solo game
  const sel = mpCfgSel(c), cats = sel.cats;
  const diff = MP_DIFF[c.diff] ? c.diff : 'normal';
  const y0 = +c.y0 || MINY, y1 = +c.y1 || MAXY;
  const poolArr = poolSel(sel, y0, y1);
  return {
    mode: 'battle', diff, nopt: mpCfgN(c), y0, y1, cats, sel, poolArr, daily: false, typing: mpTyping(c), tv: mpTv(c), tlimit: mpCfgT(c), mpWrong: MP_DIFF[diff].wrong, mpTime: 0, chorus: c.clip === 'chorus', blobs: [], dateKey: todayKey(), cfg: DIFF[diff],
    rounds: mpRounds(c), roundNo: 0, score: 0, combo: 0, maxCombo: 0, lives: 0, level: 0, correct: 0,
    items: { cut: 0, free: 0, skip: 0 },
    history: [], played: new Set(), failed: new Set(), retry: new Map(), optSeen: { ids: new Set(), artists: new Map() }, bag: [], poolIds: new Set(poolArr.map(s => s.id)),
    queue: [], waiters: [], filling: 0, inflight: 0, netFails: 0, audioFails: 0, skipped: 0, netError: false, audioError: false, dead: false
  };
}
/* While everyone is still in the lobby, the host already looks up and checks the first songs,
   so the game starts the moment the host presses start. */
function mpPrewarm(room){
  const c = room.cfg || {}, key = mpCfgKey(c);
  if (G && G.mpPre === key && !G.dead) return;
  if (G && !G.dead && G.mode !== 'battle') return;                     // a solo game is on: leave it alone
  if (G && !G.dead){ G.dead = true; G.queue.forEach(q => audioPool.release(q.audio)); G.queue = []; }
  G = mpNewG(c);
  G.mpPre = key;
  G.bag = diverseOrder(G.poolArr.slice(), cryptoRnd, null, new Set(store.get('recent', [])));   // 猜劇名: the pool holds the works' views, one song per work
  fillQueue();
}
function mpStartLocal(room){
  const c = room.cfg || {};
  const reuse = mp.isHost && G && !G.dead && G.mode === 'battle' && G.mpPre === mpCfgKey(c);
  if (!reuse && G){ G.dead = true; G.queue.forEach(q => audioPool.release(q.audio)); }
  stopPlayback(); stopTimer();
  Object.values(mp.aud).forEach(a => audioPool.release(a.audio));
  Object.values(mp.local).forEach(it => audioPool.release(it.audio));
  if (reuse){                                      // keep the songs found in the lobby, take the latest difficulty, choices, time
    const f = mpNewG(c);
    Object.assign(G, { mpPre: null, rounds: f.rounds, diff: f.diff, nopt: f.nopt, tlimit: f.tlimit, mpWrong: f.mpWrong, cfg: f.cfg, typing: f.typing, tv: f.tv });
  }
  else G = mpNewG(c);
  const me = room.p && room.p[mp.pid];
  if (me){ G.score = +me.s || 0; G.correct = +me.c || 0; G.mpTime = +me.tt || 0; }       // back in after a reload
  Object.assign(mp, { gameKey: room.gk, roundIdx: -1, aud: {}, local: {}, overAt: {}, preparing: false, noMore: false, producer: reuse, finalShown: false, boardHtml: '', cd: 0, netRetry: 0, netSince: 0, waitSince: 0, swaps: {} });
  R = null;
  $('#game').classList.toggle('n9', G.nopt === 9 && !G.typing);
  $('#game').classList.toggle('typing', !!G.typing);
  $('#res-board-wrap').hidden = true;
  if (room.st === 'play'){
    resetClock();
    $('#event').hidden = true; $('#reveal').hidden = true; $('#status').hidden = false;
    $('#options').innerHTML = ''; $('#options').className = 'options locked';
    $('#items').hidden = true; $('#btn-next').hidden = true; $('#mp-board').hidden = true;
    $('#label').classList.remove('show', 'big'); $('#label-q').className = 'q load'; $('#label-q').textContent = '?';
    $('#status-text').textContent = mp.isHost ? '正在找第 1 首歌，確認試聽可以播放…' : G.tv ? '主持人正在準備第 1 首歌，看電視…' : '房主正在準備第 1 首歌…';
    renderHud();
    show('game');
  }
}
/* preload a question's preview on this device */
function mpLoadAudio(k, q){
  const qu = String(q.u || '');
  if (mp.aud[k] && mp.aud[k].qu !== qu){                 // the host swapped this question's song
    if (!mp.local[k] || mp.local[k].audio !== mp.aud[k].audio) audioPool.release(mp.aud[k].audio);
    delete mp.aud[k];
  }
  if (mp.aud[k]) return mp.aud[k];
  if (mp.local[k] && String(mp.local[k].srcUrl || '').replace(/^http:\/\//, 'https://') === qu.replace(/^http:\/\//, 'https://')){
    const it = mp.local[k]; return (mp.aud[k] = { audio: it.audio, url: it.url, ok: true, qu });
  }
  const audio = audioPool.take();
  const urls = [q.u, ...mpArr(q.alt)].filter(Boolean).map(u => String(u).replace(/^http:\/\//, 'https://'));
  const rec = mp.aud[k] = { audio, url: urls[0], ok: null, qu };
  (async () => {
    for (const u of urls){
      audio.src = u + '#t=' + (+q.st || 0); rec.url = u;
      const r = await verifyAudio(audio, 8000);
      if (mp.aud[k] !== rec) return;
      if (r !== 'error'){ rec.ok = true; return; }
    }
    rec.ok = false;
    // tell the host: before the song starts it is swapped for everyone
    if (mp.code && mp.room && !(R && R.mpIdx === k && R.mpStarted)){
      const upd = { [`bad/n${k}/${mp.pid}`]: String(q.s) }; treeSet(mp.room, `bad/n${k}/${mp.pid}`, String(q.s));
      fb.patchSilent(`rooms/${mp.code}`, upd).catch(() => {});
    }
    if (R && R.mpIdx === k && R.mpStarted) mpCantPlay();
  })();
  return rec;
}
function mpRenderPlay(now){
  const room = mp.room, i = +room.cur || 0;
  if (!$('#game').classList.contains('active') && $('#modal').hidden) show('game');
  const q = room.q && room.q['n' + i];
  const tvGuest = mpTv(room.cfg) && !mp.isHost;             // in 主持模式 only the TV plays music
  if (!tvGuest) for (let k = i; k < i + MP_AHEAD; k++){ const qq = room.q && room.q['n' + k]; if (qq && k < G.rounds) mpLoadAudio(k, qq); }
  if (!q && mp.roundIdx === i && R && R.mpIdx === i && !R.mpStarted){
    stopPlayback(); R = null; mp.roundIdx = -1; mp.cd = 0;
    $('#options').innerHTML = ''; $('#event').hidden = true; $('#label-q').className = 'q load'; $('#label-q').textContent = '?';
  }
  if (mp.roundIdx !== i || (q && R && R.mpIdx === i && R.mpQu !== String(q.u || '') && !R.mpStarted)){
    if (!q){
      if (!mp.waitSince) mp.waitSince = Date.now();
      const w = Math.round((Date.now() - mp.waitSince) / 1000), sec = w >= 3 ? `（${w} 秒）` : '';
      const skipped = mp.isHost && G && G.skipped ? `，已略過 ${G.skipped} 首不能用的` : '';
      const msg = mp.isHost ? `正在找第 ${i + 1} 首歌，確認試聽可以播放…${sec}${skipped}` : `房主正在準備第 ${i + 1} 首歌…${sec}`;
      if (!R) $('#status-text').textContent = msg;
      else if (R.answered){ mpRenderBoard(msg); mpKeepPlaying(); }
      return;
    }
    mp.waitSince = 0;
    mpSetupRound(i, q);
  }
  if (!R || R.mpIdx !== i) return;
  if (!room.at){ if (!R.answered) $('#status-text').textContent = '等大家準備好…'; return; }
  const left = room.at - now;
  if (left > 0){
    const n = Math.ceil(left / 1000);
    if (mp.cd !== n){ mp.cd = n; $('#label-q').textContent = n; $('#status-text').textContent = `第 ${i + 1} 首 · ${n} 秒後大家一起播放`; if (n <= 3) sfx.tick(); }
    return;
  }
  if (!R.mpStarted){
    R.mpStarted = true;
    R.mpDeadline = room.at + mpT(room) * 1000 + MP_GRACE;
    $('#label-q').textContent = '?';
    if (tvGuest){                         // the clock starts with the music on the TV
      R.played = true; R.limit = mpLimit(); startTimer(); unlockAnswers();
      $('#status-text').textContent = G.typing ? '看電視聽歌，在這裡打出歌名' : '看電視聽歌，選出歌名';
    } else {
      const rec = mp.aud[i];
      if (rec) R.url = rec.url;
      if (rec && rec.ok === false) mpCantPlay();
      else playClip();                    // may be refused without a tap: then the status asks for one
    }
  }
  if (tvGuest && !R.answered){            // the host let everyone hear more: answers from now on score less
    const ne = mpExtCount(room, i, now);
    if (ne !== (R.mpExtSeen || 0)){ R.mpExtSeen = ne; $('#status-text').textContent = `電視上聽長一點了 · 現在作答這首 ×${EXT_MULT[Math.min(ne, EXT_MULT.length - 1)]}`; }
  }
  if (!R.mpOver && mpRoundOver(room, i, now)){ R.mpOver = true; mpOnRoundOver(); }
  if (R.answered || (mpTv(room.cfg) && mp.isHost)) mpRenderBoard();       // the TV shows who has answered all along
}
function mpSetupRound(i, q){
  stopPlayback(); stopTimer();
  Object.keys(mp.aud).forEach(k => { if (+k < i){ audioPool.release(mp.aud[k].audio); delete mp.aud[k]; } });
  Object.keys(mp.local).forEach(k => { if (+k < i){ audioPool.release(mp.local[k].audio); delete mp.local[k]; } });
  mp.roundIdx = i; mp.cd = 0; mp.boardHtml = ''; mp.waitSince = 0;
  G.roundNo = i + 1;
  // the question's own titles (rooms v2+); older rooms only have ids into the host's song list
  const own = mpArr(q.op).map(o => mpArr(o)).filter(o => o.length >= 2).map(([id, title, artist, year]) => {
    const b = BANK[+id], local = G.sel.ask === 'work' && b?.work?.name === title ? asWork(b) : b;
    const artists = String(artist || '').split('、').filter(Boolean);
    return local && local.title === title && local.artist === artist ? local : { id: +id, title: String(title), artist: String(artist || ''), artists, year: +year || 0, keys: [norm(title)], cat: 'zh', v: 'x', tags: [], kids: false, foreign: true };
  });
  const options = own.length ? own : mpArr(q.o).map(id => BANK[id]).filter(Boolean);
  const song = options.find(o => o.id === +q.s) || BANK[q.s];
  if (!song || options.length < 2) return mpGone('題目對不上，可能是大家的遊戲版本不同。請所有人重新整理頁面後再開一局。');
  const a = mpTvGuest() ? { audio: null, url: String(q.u || ''), ok: true } : mpLoadAudio(i, q);
  R = {
    song, info: { u: q.u, art: q.art || '', thumb: q.th || '', link: q.lk || '', src: q.src || '' }, audio: a.audio, url: a.url, verified: a.ok === true,
    rng: cryptoRnd, clipIdx: 0, penalty: 0, usedFree: false, played: false, answered: false, t0: 0, limit: 0,
    event: null, start: 0, options, removed: new Set(),
    chorus: q.ch ? { cs: +q.st || 0, ce: +q.ce || (+q.st || 0) + 10, via: 'host' } : null, mpIdx: i, mpFinal: i + 1 >= G.rounds, mpQu: String(q.u || '')
  };
  const lens = clipLens(), maxLen = lens[lens.length - 1];
  if (R.chorus){ R.start = R.chorus.cs; R.lens = [...new Set(lens.map(l => Math.max(1, Math.min(l, Math.round((29.6 - R.start) * 10) / 10))))]; }
  else { R.lens = lens; R.start = Math.min(+q.st || 0, Math.max(0, 29.5 - maxLen)); }
  resetClock();
  const ev = $('#event');
  if (R.mpFinal && G.rounds > 1){ ev.dataset.kind = 'double'; ev.innerHTML = `🔥 最後一首 <small>分數加倍</small>`; ev.hidden = false; sfx.ev(); }
  else ev.hidden = true;
  $('#reveal').hidden = true; $('#status').hidden = false;
  $('#label').classList.remove('show', 'big'); $('#art').removeAttribute('src');
  $('#label-q').className = 'q'; $('#label-q').textContent = '?';
  if (G.typing) R.options = [song, GIVE_UP];
  renderAnswers();
  $('#controls').hidden = false; $('#items').hidden = true; $('#btn-next').hidden = true;
  $('#btn-replay').disabled = $('#btn-extend').disabled = true; $('#ext-sub').textContent = '';
  $('#mp-board').hidden = true; $('#mp-board').innerHTML = '';
  $('#status-text').textContent = '等大家準備好…';
  setRing(0); renderHud(); updateExtend();
  if (a.audio) a.audio.onerror = () => { if (R && R.audio === a.audio && R.mpStarted && !R.answered){ const rec = mp.aud[i]; if (rec && rec.ok !== null) mpCantPlay(); } };
}
/* while everyone waits for the next song, the last one keeps playing (to the end of the preview, then again) */
function mpKeepPlaying(){
  if (!R || !R.audio || !R.answered || R.mpSkip) return;
  if (player.audio === R.audio && !R.audio.paused) return;
  const r = R, again = from => playRange(r.audio, from, 30, { onProgress: setRing, onEnd: () => { if (R === r && mp.roundIdx === r.mpIdx) again(0); }, onError: () => {} });
  const t = +r.audio.currentTime || 0;
  again(t > 1 && t < 27 ? t : 0);
}
function mpLimit(){ return Math.max(3, Math.min(G.tlimit, (R.mpDeadline - srvNow()) / 1000 - 1)); }
/* 主持模式「聽長一點」: the TV writes when it happened; an answer after it gets that song's lower score */
function mpExtCount(room, i, now){ return Object.values((room.ext && room.ext['n' + i]) || {}).filter(t => +t <= now).length; }
function mpOnExtend(){
  if (!mp.code || !mp.isHost || !R || !mpTv(mp.room && mp.room.cfg)) return;
  const k = `ext/n${R.mpIdx}/e${R.clipIdx}`;
  treeSet(mp.room, k, srvNow());
  const code = mp.code;
  roomWrite(code, { [k]: SV_TS }, w => fb.patchSilent(`rooms/${code}`, w)).catch(() => {});
}
function mpPenalty(p){ return mpTvGuest() && R ? Math.min(mpExtCount(mp.room, R.mpIdx, srvNow()), EXT_MULT.length - 1) : p; }
function mpCantPlay(){
  if (!R || R.answered) return;
  R.answered = true; R.mpSkip = true;
  stopPlayback(); stopTimer();
  $('#options').classList.add('locked');
  $('#status-text').textContent = '這首試聽在你的裝置播不出來，這題跳過（不扣分）';
  G.history.push({ song: R.song, info: R.info, url: R.url, ok: false, pts: 0, emoji: '⬜', picked: null, chorus: R.chorus, time: 0 });
  mpSubmit({ k: -2, t: 0, p: 0 });
  mpRenderBoard();
}
/* points for a correct answer in a battle (see the rules at the top of this section) */
function mpScore(elapsed){
  const base = 500 + 500 * Math.max(0, 1 - elapsed / G.tlimit);
  const streak = Math.min(G.combo, 3) * 100;                              // G.combo = songs right in a row before this one
  return Math.round((base * EXT_MULT[R.penalty] + streak) * (R.mpFinal ? 2 : 1) / 10) * 10;
}
function mpSubmit(a){
  if (!mp.code || !R) return;
  const i = R.mpIdx, { code, pid, sub } = mp;
  if (+a.k === R.song.id) G.mpTime = (G.mpTime || 0) + (+a.t || 0);
  const upd = { [`a/n${i}/${mp.pid}`]: a, [`p/${mp.pid}/s`]: G.score, [`p/${mp.pid}/c`]: G.correct, [`p/${mp.pid}/tt`]: Math.round((G.mpTime || 0) * 100) / 100 };
  for (const k in upd) treeSet(mp.room, k, upd[k]);
  const wire = cfEnabled ? upd : { ...upd, [`p/${pid}/hb`]: SV_TS };   // a Cloudflare room needs no heartbeat
  roomWrite(code, wire, w => {
    const sent = performance.now();
    return fb.patchSilent(`rooms/${code}`, w).then(() => {
      if (mp.sub === sub) mp.hbAt = Math.max(mp.hbAt, sent);
    });
  }).catch(() => toast('答案送出失敗，網路不太穩'));
}
function mpRoundOver(room, i, now){
  if (+room.cur !== i || !room.at || now < room.at) return false;
  if (now >= room.at + mpT(room) * 1000 + MP_GRACE) return true;
  const ans = (room.a && room.a['n' + i]) || {};
  const need = mpPlaying(room, mpActive(room, now)).filter(p => !(+p.j > room.at));     // players who were here when the song started
  return need.length > 0 && need.every(p => ans[p.id]);
}
function mpFastest(room, i, song){
  const ans = (room.a && room.a['n' + i]) || {};
  const ok = Object.entries(ans).filter(([, a]) => a && +a.k === song.id).map(([id, a]) => ({ id, t: +a.t || 0 }));
  if (!ok.length) return new Set();
  const best = Math.min(...ok.map(x => x.t));
  return new Set(ok.filter(x => x.t === best).map(x => x.id));
}
/* the pick is in: keep it to yourself until the song ends for everyone */
function mpLockIn(idx, elapsed){
  const onTv = mpTv(mp.room && mp.room.cfg) && mp.isHost;          // the TV doesn't give the host's pick away
  if (onTv) $('#options').classList.add('locked');
  else { $$('#options .opt').forEach((b, i) => b.classList.add(i === idx ? 'picked' : 'dim')); $('#options').classList.add('done'); }
  if (G.typing) ['#type-in', '#type-go', '#type-skip'].forEach(q => { const x = $(q); if (x) x.disabled = true; });
  $('#controls').hidden = true; $('#items').hidden = true;
  $('#status').hidden = false;
  $('#status-text').textContent = onTv ? '房主已作答 · 等大家作答' : idx == null ? '時間到 · 等這首結束' : `已作答 · ${elapsed.toFixed(1)} 秒 · ${mpTvGuest() ? '看電視揭曉' : '等這首結束揭曉'}`;
  // the clip that is playing is not cut off: it plays to the end of its length, then stops as usual
  renderHud();
  mpRenderBoard();
}
/* 主持模式 when the host only runs the show: the TV reveals the answer, no score of its own */
function mpTvReveal(){
  R.answered = true; stopTimer();
  if (!R.mpLogged){ R.mpLogged = true; G.history.push({ song: R.song, info: R.info, url: R.url || (R.audio && R.audio.src) || '', ok: false, pts: 0, emoji: '⬜', picked: null, chorus: R.chorus, time: 0, watch: true }); }
  $$('#options .opt').forEach((b, k) => { b.classList.remove('picked', 'dim'); b.classList.add(R.options[k].id === R.song.id ? 'correct' : 'dim'); });
  $('#options').classList.add('done');
  if (G.typing){ const m = $('#type-msg'); if (m) m.textContent = '答案揭曉'; }
  $('#status').hidden = true; $('#controls').hidden = true;
  $('#rv-verdict').className = 'rv-verdict ok'; $('#rv-verdict').textContent = '答案揭曉';
  $('#rv-title').innerHTML = titleHtml(R.song);
  $('#rv-meta').innerHTML = `${esc(R.song.artist)} · ${yearText(R.song)}`;
  $('#rv-src').innerHTML = workHtml(R.song);
  $('#reveal').hidden = false; $('#btn-notchorus').hidden = true;
  if (R.info.art){ const img = $('#art'); img.onload = () => $('#label').classList.add('show'); img.src = R.info.art; }
  $('#label').classList.add('big'); $('#label-q').className = 'q'; $('#label-q').textContent = '♪';
  sfx.ok();
  if (R.audio && player.audio === R.audio && !R.audio.paused) playOn(R.audio, Math.min(R.start + 14, 30), { onProgress: setRing, onEnd: () => setRing(1), onError: () => {} });
  else if (R.audio) playRange(R.audio, R.start, Math.min(R.start + 14, 30), { onProgress: setRing, onEnd: () => setRing(1), onError: () => {} });
}
/* 主持模式: the host decides when the next song starts */
function mpNext(){
  const room = mp.room;
  if (!room || !mp.isHost || room.st !== 'play' || !G) return;
  const i = +room.cur || 0, now = srvNow();
  if (!mpRoundOver(room, i, now)) return;
  const hasQ = k => !!(room.q && room.q['n' + k]);
  $('#btn-next').hidden = true;
  if (i + 1 >= G.rounds || (!hasQ(i + 1) && mp.noMore && !mp.preparing)) mpPatchRoom({ st: 'end' });
  else mpPatchRoom({ cur: i + 1, at: hasQ(i + 1) ? now + MP_LEAD : null });
}
function mpOnRoundOver(){
  const i = R.mpIdx, room = mp.room;
  if (!mp.overAt[i]) mp.overAt[i] = srvNow();
  if (mpTv(room.cfg) && mp.isHost){
    const nb = $('#btn-next');
    nb.textContent = i + 1 >= G.rounds ? '看最後排名 →' : '下一首 →';
    nb.hidden = false;
  }
  if (mpWatching()){ mpTvReveal(); mpRenderBoard(); return; }
  if (R.mpPending){ const p = R.mpPending; R.mpPending = null; revealAnswer(p.idx, p.ok, p.pts, p.elapsed, false, null); }
  else if (!R.answered){
    if (!R.played){ R.played = true; R.t0 = performance.now(); }
    answer(null, false);                  // never answered: time is up
  } else if (R.mpSkip){
    $('#status').hidden = true;
    $('#rv-verdict').className = 'rv-verdict no'; $('#rv-verdict').textContent = '這首在你的裝置播不出來';
    $('#rv-title').innerHTML = titleHtml(R.song); $('#rv-meta').textContent = `${R.song.artist} · ${yearText(R.song)}`; $('#rv-src').innerHTML = workHtml(R.song);
    $('#reveal').hidden = false; $('#btn-notchorus').hidden = true;
    $$('#options .opt').forEach((b, k) => b.classList.add(R.options[k].id === R.song.id ? 'correct' : 'dim'));
  }
  // fastest correct answer of the song (only when there is someone to race)
  const many = Object.keys((room.a && room.a['n' + i]) || {}).length >= 2 || mpPlaying(room, mpActive(room, srvNow())).length >= 2;
  if (many && !R.mpBonus && mpFastest(room, i, R.song).has(mp.pid)){
    R.mpBonus = true;
    G.score += MP_FAST;
    const code = mp.code, upd = { [`p/${mp.pid}/s`]: G.score };
    treeSet(mp.room, `p/${mp.pid}/s`, G.score);
    roomWrite(code, upd, w => fb.patchSilent(`rooms/${code}`, w)).catch(() => {});
    setTimeout(() => {
      sfx.item(); toast(`🥇 最快答對！搶答獎勵 +${MP_FAST}`);
      const f = $('#float-pts'); f.textContent = '🥇 +' + MP_FAST; f.classList.remove('go'); void f.offsetWidth; f.classList.add('go');
      renderHud(true);
    }, 1100);
  }
  mpRenderBoard();
}
/* what a player answered instead (shown once the song is over): the choice they picked, or the last title they typed */
function mpWrongPick(a){
  if (a.g) return `「${[...String(a.g)].slice(0, 20).join('')}」`;
  if (+a.k === GIVE_UP.id) return '不知道';
  const q = mp.room.q && mp.room.q['n' + R.mpIdx];
  const hit = R.options.find(o => o.id === +a.k) || (o => o && { title: o[1] })(mpArr(q && q.op).map(o => mpArr(o)).find(o => +o[0] === +a.k));
  return hit && hit.title ? String(hit.title) : '答錯';
}
function mpRenderBoard(note){
  const room = mp.room;
  if (!room || !R) return;
  const i = R.mpIdx, now = srvNow();
  const ans = (room.a && room.a['n' + i]) || {};
  const act = new Set(mpActive(room, now).map(p => p.id));
  const over = !!R.mpOver;
  const ps = mpPlaying(room, mpPlayers(room).filter(p => act.has(p.id) || ans[p.id] || +p.s > 0 || p.id === mp.pid))
    .map(p => Object.assign(p, { s: p.id === mp.pid ? G.score - (R.mpPending ? R.mpPending.pts : 0) : (+p.s || 0) - (!over && ans[p.id] ? +ans[p.id].p || 0 : 0) }))
    .sort((a, b) => b.s - a.s);
  const need = mpPlaying(room, mpActive(room, now)).filter(p => !(+p.j > room.at));
  const done = need.filter(p => ans[p.id]).length;
  const last = i + 1 >= G.rounds;
  const tv = mpTv(room.cfg);
  const head = note || (R.mpOver ? (tv ? (mp.isHost ? (last ? '最後一首結束 · 按「看最後排名」' : '這首結束 · 按「下一首」繼續') : (last ? '最後一首結束 · 看電視公布名次' : '這首結束 · 等主持人按下一首')) : last ? '最後一首結束，馬上公布名次' : '這首結束 · 下一首馬上開始') : `${mpWatching() ? '大家作答中' : '等其他人作答'} · ${done} / ${need.length}`);
  const fast = R.mpOver && ps.length > 1 ? mpFastest(room, i, R.song) : new Set();
  const html = `<li class="mp-head">${esc(head)}</li>` + ps.map(p => {
    const a = ans[p.id];
    // every row has the same two lines: the name over how it went, the total over this song's points
    let how = over ? '沒作答' : '作答中…', tone = '', pts = over ? 0 : null;
    if (a && !over){ how = '已作答'; tone = ' ok'; }
    else if (a && +a.k === -2) how = '播不出來';
    else if (a && +a.k === R.song.id){ how = `${fast.has(p.id) ? '🥇' : '✓'} ${(+a.t || 0).toFixed(1)} 秒`; tone = ' ok'; pts = (+a.p || 0) + (fast.has(p.id) ? MP_FAST : 0); }
    else if (a){ how = +a.k === -1 ? '時間到' : `✗ ${mpWrongPick(a)}`; tone = ' no'; pts = Math.min(0, +a.p || 0); }
    const rank = 1 + ps.filter(x => x.s > p.s).length;
    return `<li class="pl${p.id === mp.pid ? ' me' : ''}${act.has(p.id) ? '' : ' off'}"><span class="pl-rank">${rank}</span><span class="pl-who"><span class="pl-name">${esc(p.n || '玩家')}${p.id === mp.pid ? '<small>你</small>' : ''}</span><span class="pl-how${tone}" title="${esc(how)}">${esc(how)}</span></span><span class="pl-sum"><b class="pl-total">${fmt(p.s)}</b>${pts === null ? '' : `<span class="pl-pts${pts > 0 ? ' ok' : pts < 0 ? ' no' : ''}">${pts < 0 ? '−' : '+'}${fmt(Math.abs(pts))}</span>`}</span></li>`;
  }).join('');
  if (html !== mp.boardHtml){
    mp.boardHtml = html;
    const el = $('#mp-board');
    el.innerHTML = html;
    // wide screens put a big room in two columns (three on a TV past 20 players), ranked down each column
    const cols = ps.length > 20 ? 3 : ps.length > 8 ? 2 : 1;
    el.dataset.cols = cols;
    el.style.setProperty('--r2', Math.ceil(ps.length / 2)); el.style.setProperty('--r3', Math.ceil(ps.length / 3));
    $('#game').classList.toggle('mp-many', cols > 1);
  }
  $('#mp-board').hidden = false;
  renderHud();
}

/* ---- the host keeps questions coming ---- */
function mpEnsureProducer(){
  if (mp.producer || !G || G.mode !== 'battle') return;
  mp.producer = true;
  // songs already asked in this game, matched by title and singer (the old host may run another version)
  const used = Object.values((mp.room && mp.room.q) || {}).filter(Boolean).map(q => { const hit = mpQSong(q); return hit ? hit.id : null; }).filter(x => x != null);
  G.played = new Set(used);
  const asked = new Set(G.poolArr.filter(s => s.asWork && G.played.has(s.id)).map(workId));         // 猜劇名: works already asked
  const left = G.poolArr.filter(s => !G.played.has(s.id) && !(s.asWork && asked.has(workId(s))));
  G.bag = diverseOrder(left, cryptoRnd, null, new Set(store.get('recent', [])));
}
function mpHostDuties(now){
  const room = mp.room;
  if (!G || G.dead || G.mode !== 'battle') return;
  mpEnsureProducer();
  const i = +room.cur || 0;
  const hasQ = k => !!(room.q && room.q['n' + k]);
  if (!mp.preparing && !mp.noMore && [...Array(MP_AHEAD).keys()].some(d => i + d < G.rounds && !hasQ(i + d))) mpPrepare();
  if (mp.patching) return;
  if (mpSwapBad(room, i, now)) return;
  if (hasQ(i) || !mp.netRetry) mp.netSince = 0;
  else {                                                                // everyone waits for a song this device can't load
    mp.netSince = mp.netSince || now;
    if (now - mp.netSince >= MP_NET_WAIT){ mpPatchRoom({ st: 'end' }); return; }
  }
  if (!hasQ(i)){
    if (mp.noMore && !mp.preparing) mpPatchRoom({ st: 'end' });          // ran out of songs that play
    return;
  }
  if (!room.at){ mpPatchRoom({ at: now + MP_LEAD }); return; }
  if (mpRoundOver(room, i, now)){
    const t = mp.overAt[i] || (mp.overAt[i] = now);
    if (mpTv(room.cfg)) return;                                         // 主持模式: the host presses 「下一首」
    if (now - t < MP_HOLD) return;
    if (i + 1 >= G.rounds || (!hasQ(i + 1) && mp.noMore && !mp.preparing)) mpPatchRoom({ st: 'end' });
    else mpPatchRoom({ cur: i + 1, at: hasQ(i + 1) ? now + MP_LEAD : null });
  }
}
/* the song a question asks, matched by title and singer: song ids differ between versions of the song list.
   A 猜劇名 question carries the work's name as its title. */
function mpQSong(q){
  const me = mpArr(q.op).map(o => mpArr(o)).find(o => +o[0] === +q.s);
  if (!me) return BANK[+q.s] || null;
  return BANK.find(x => x.artist === me[2] && (x.title === me[1] || (x.id === +q.s && x.work && x.work.name === me[1]))) || null;
}
/* are there more songs left than the questions still to be written? */
function mpSpare(room){
  const kinds = new Set(G.poolArr.filter(s => !G.played.has(s.id) && !G.failed.has(s.id)).map(s => s.asWork ? workId(s) : s.id));
  const written = Object.keys(room.q || {}).filter(n => room.q[n]).length;
  return kinds.size + G.queue.length > G.rounds - written;
}
function mpSwapBad(room, i, now){
  const bad = room.bad || {};
  for (const key of Object.keys(bad)){
    const k = +String(key).slice(1);
    if (!(k >= i) || !(room.q && room.q['n' + k])) { if (k < i) mpPatchRoom({ [`bad/${key}`]: null }); continue; }
    if (k === i && room.at && now >= room.at) continue;           // already playing: that player just sits this one out
    const q = room.q['n' + k], who = Object.keys(bad[key] || {}).filter(id => String(bad[key][id]) === String(q.s));
    // a report about a song that was already swapped, or a device that can't play anything (3 swaps is enough): it sits out
    if (!who.length || !who.some(id => (mp.swaps[id] || 0) < 3)){ mpPatchRoom({ [`bad/${key}`]: null }); continue; }
    // a full room can report songs faster than a small choice has them: never swap away the ones this game still needs
    // …nor a song that has already come back after being swapped
    const song = mpQSong(q);
    if (G && (!mpSpare(room) || (song && G.returned && G.returned.has(song.id)))){ mpPatchRoom({ [`bad/${key}`]: null }); continue; }
    who.forEach(id => { mp.swaps[id] = (mp.swaps[id] || 0) + 1; });
    if (song){ const s = G && G.sel && G.sel.ask === 'work' && song.work ? asWork(song) : song; markDead(song); if (G){ benchSong(G, s); failSong(G, s); } }   // 猜劇名: another song of the same work comes next
    if (mp.local[k]){ audioPool.release(mp.local[k].audio); delete mp.local[k]; }
    if (mp.aud[k]){ audioPool.release(mp.aud[k].audio); delete mp.aud[k]; }
    const upd = { [`q/n${k}`]: null, [`bad/${key}`]: null };
    if (k === i) upd.at = null;                                   // the countdown starts again with the new song
    mpPatchRoom(upd);
    toast('有人的手機播不出這首，換一首');
    return true;
  }
  return false;
}
async function mpPrepare(){
  if (mp.preparing) return;
  mp.preparing = true;
  const g = G, code = mp.code;
  try {
    for (let guard = 0; guard < 40; guard++){
      const room = mp.room;
      if (!room || room.st !== 'play' || !mp.isHost || g !== G || g.dead || code !== mp.code) break;
      const i = +room.cur || 0;
      const k = [...Array(MP_AHEAD).keys()].map(d => i + d).find(x => x < g.rounds && !(room.q && room.q['n' + x]));
      if (k == null) break;
      const it = await nextReady();
      if (g !== G || g.dead || code !== mp.code){ if (it) audioPool.release(it.audio); break; }
      if (!it){
        if (g.netError){                                                      // a shaky connection: keep trying (mpHostDuties gives up)
          mp.netRetry = (mp.netRetry || 0) + 1;
          if (mp.netRetry === 1 || mp.netRetry % 4 === 0) toast('找歌的網路不太順，繼續試…');
          Object.assign(g, { netError: false, audioError: false, netFails: 0, audioFails: 0 });
          await sleep(2000); continue;
        }
        mp.noMore = true; break;
      }
      const now = mp.room;
      if (!now || (now.q && now.q['n' + k])){ g.queue.unshift(it); continue; }   // filled meanwhile by another device
      const opts = buildOptions(it.song, g.nopt, g.diff, cryptoRnd, g.optSeen, g.poolArr, optionFallback(g));
      const info = it.info;
      mp.netRetry = 0;
      // the exact preview this device will play (for chorus questions it can be another album's or Deezer's)
      const q = { s: it.song.id, u: String(it.srcUrl || info.u).replace(/^http:\/\//, 'https://'), st: it.start, o: opts.map(s => s.id), op: opts.map(s => [s.id, s.title, s.artist, s.year]), src: info.src || '', art: info.art || '', th: info.thumb || '', lk: info.link || '' };
      if (!it.chorus && Array.isArray(info.alts) && info.alts.length) q.alt = info.alts.slice(0, 2);   // a chorus start only fits its own file
      if (it.chorus){ q.ch = 1; q.ce = it.chorus.ce; }
      mp.local[k] = it;
      treeSet(mp.room, `q/n${k}`, q);
      await roomWrite(code, { [`q/n${k}`]: q }, w => fb.putSilent(`rooms/${code}/q/n${k}`, w[`q/n${k}`]));
    }
  } catch(e){ toast('房間連線不順，重試中…'); }
  finally { mp.preparing = false; }
}

/* ---- lobby buttons ---- */
async function mpStartGame(){
  const room = mp.room;
  if (!room || !mp.isHost) return;
  const c = room.cfg || {};
  if (poolSel(mpCfgSel(c), +c.y0 || MINY, +c.y1 || MAXY).length < MIN_POOL) return toast('題目太少，多選幾個類別或放寬年代');
  const now = srvNow();
  const upd = { st: 'play', cur: 0, at: null, q: null, a: null, bad: null, ext: null, gk: Date.now().toString(36) + Math.floor(cryptoRnd() * 1e6).toString(36), ts: SV_TS };
  mpPlayers(room).forEach(p => {
    if (p.id !== mp.pid && !mpPlayerActive(room, p, now)) upd[`p/${p.id}`] = null;   // drop players who already left
    else { upd[`p/${p.id}/s`] = 0; upd[`p/${p.id}/c`] = 0; }
  });
  await mpPatchRoom(upd);
}
function mpStartButton(){
  if (!mp.code) return mpCreate();
  if (mp.paused) return mpAgain();
  const room = mp.room;
  if (mp.isHost && room && room.st === 'lobby'){
    const cfg = mpCfgFromSettings();
    mpPatchRoom({ cfg });
  }
  show(room && room.st === 'play' ? 'game' : 'lobby');
  mpRender();
}
async function mpAgain(){
  if (!mp.code) return goHome();
  if (mp.resuming) return;
  const fresh = mp.paused ? await mpResume() : mp.room;
  if (!fresh) return;
  const room = mp.ready ? mp.room : fresh;
  if (room.st === 'play') return; // the room stream will open the current game on return
  if (room.st === 'end' && room.host === mp.pid){
    mpPatchRoom({ st: 'lobby', cur: 0, at: null, q: null, a: null, bad: null, ext: null });
  }
  show('lobby');
  if (mp.ready) mpRender();
}
function mpShowFinal(){
  if (mp.finalShown) return;
  mp.finalShown = true;
  const room = mp.room, g = G;
  g.dead = true;
  stopPlayback(); stopTimer();
  g.queue.forEach(q => audioPool.release(q.audio)); g.queue = [];
  const now = srvNow();
  const act = new Set(mpActive(room, now).map(p => p.id));
  const watch = mpWatcher(room, mp.pid), tv = mpTv(room.cfg);
  const ps = mpPlaying(room, mpPlayers(room).filter(p => act.has(p.id) || +p.s > 0 || +p.c > 0 || (p.id === mp.pid && !watch)))
    .map(p => Object.assign(p, { s: p.id === mp.pid ? g.score : +p.s || 0, c: p.id === mp.pid ? g.correct : +p.c || 0, tt: p.id === mp.pid ? g.mpTime || 0 : +p.tt || 0 }));
  const better = (x, p) => x.s > p.s || (x.s === p.s && (x.c > p.c || (x.c === p.c && x.tt < p.tt)));   // tie: more right, then faster
  ps.sort((a, b) => better(a, b) ? -1 : better(b, a) ? 1 : 0);
  const rankOf = p => 1 + ps.filter(x => better(x, p)).length;
  const me = ps.find(p => p.id === mp.pid) || { s: g.score, c: g.correct };
  const myRank = rankOf(me), many = ps.length > 1;
  $('#res-kicker').textContent = `好友對戰 · ${tv ? '主持模式' : '線上對戰'} · ${room.nm ? room.nm + ' · ' : ''}房號 ${mp.code} · ${MP_DIFF[g.diff].name}${g.typing ? ' · 打字' : ''}${g.sel && g.sel.ask === 'work' ? ' · 猜劇名' : ''} · ${g.rounds} 首`;
  const okTimes = g.history.filter(h => h.ok).map(h => h.time);
  const avgT = okTimes.length ? okTimes.reduce((a, b) => a + b, 0) / okTimes.length : 0;
  const top = ps[0];
  const rank = watch ? [top ? `🏆 ${top.n || '玩家'}` : '這局結束', top ? `冠軍 ${fmt(top.s)} 分 · ${ps.length} 人參加` : '沒有人作答']
    : [!many ? '試玩完成' : myRank === 1 ? '冠軍！🏆' : `第 ${myRank} 名`, !many ? '找朋友進房間一起比吧。' : myRank === 1 ? '耳朵最靈的就是你。' : myRank === ps.length ? '下一局一定扳回來！' : '差一點點，再來一局！'];
  $('#res-rank').textContent = rank[0];
  $('#res-rank-sub').textContent = rank[1];
  $('#res-newrec').innerHTML = '';
  // ended before the last song (only when the host's device had none to play): say so on every screen
  const cur = +room.cur || 0, full = mpRounds(room.cfg), done = cur + (room.q && room.q['n' + cur] ? 1 : 0);
  $('#res-early').hidden = done >= full;
  $('#res-early').textContent = done >= full ? '' : `提早結束：玩了 ${done}／${full} 首。${mp.isHost ? '你的裝置' : '房主的裝置'}載不到歌，請${mp.isHost ? '' : '房主'}檢查網路後再開一局。`;
  $('#res-grid').textContent = watch ? '' : g.history.map(h => h.emoji).join('');
  $('#res-stats').innerHTML = (watch ? [[String(ps.length), '玩家'], [String(g.history.length || g.rounds), '首歌'], [top ? fmt(top.s) : '–', '冠軍分數']]
    : [[`${myRank}/${ps.length}`, '名次'], [`${g.correct}/${g.history.length || g.rounds}`, '答對'], [okTimes.length ? avgT.toFixed(1) + 's' : '–', '平均答對秒數']])
    .map(([b, s]) => `<div class="stat"><b>${b}</b><small>${s}</small></div>`).join('');
  g.mpFinal = { tv, watch, n: ps.length, place: myRank, rank, board: ps.map(p => ({ n: [...String(p.n || '玩家')].slice(0, 12).join(''), s: p.s, c: p.c })) };
  $('#btn-share').hidden = false;
  const medal = r => r === 1 ? '🥇' : r === 2 ? '🥈' : r === 3 ? '🥉' : r;
  $('#res-board').innerHTML = ps.map(p => `<li class="pl${p.id === mp.pid ? ' me' : ''}"><span class="pl-rank">${medal(rankOf(p))}</span><span class="pl-name">${esc(p.n || '玩家')}${p.id === mp.pid ? '<small>你</small>' : ''}</span><span class="pl-round">答對 ${p.c} 首</span><b class="pl-total">${fmt(p.s)}</b></li>`).join('');
  $('#res-board-wrap').hidden = false;
  $('#daily-board-wrap').hidden = true;
  $('#res-list').innerHTML = g.history.map((h, i) => `
    <li class="song">
      ${h.info.thumb ? `<img src="${esc(h.info.thumb)}" alt="" loading="lazy">` : '<span class="noart"></span>'}
      <div class="info"><b>${esc(h.song.title)}</b><small>${h.song.work ? esc(workText(h.song)) + ' · ' : ''}${esc(h.song.artist)} · ${yearText(h.song)}${h.info.link ? ` · <a href="${esc(h.info.link)}" target="_blank" rel="noopener">${esc(h.info.src)} ↗</a>` : ''}</small></div>
      <span class="mark">${h.emoji}</span>
      <button class="play" data-i="${i}" aria-label="重聽">▶</button>
    </li>`).join('');
  $('#btn-again').hidden = false; $('#btn-again').textContent = mp.isHost ? '再來一局（同一個房間）' : '回房間等下一局';
  $('#btn-home').textContent = '離開房間';
  if (room.bv === BANK_VER){                      // song ids only mean the same songs on the same version
    const recent = store.get('recent', []).filter(id => !g.history.some(h => h.song.id === id));
    store.set('recent', [...g.history.map(h => h.song.id), ...recent].slice(0, 150));
  }
  hideModal();
  mpSeen.input = Date.now();
  show('result');
  countUp($('#res-score'), watch ? (top ? top.s : 0) : g.score);
  if (many && myRank === 1 && !watch) sfx.up();
}

/* check once that the database answers and its rules let rooms through */
let mpChecked = null;
function mpCheckDb(){
  if (!FB || mpChecked) return;
  mpChecked = 'checking';
  fetch(cfEnabled ? cfParam + '/health' : fb.url('rooms/ZZZZ'), { cache: 'no-store' }).then(async r => {
    if (r.ok){
      mpChecked = 'ok';
      if (cfEnabled){ const h = await r.json().catch(() => null); if (h && +h.maxRoomPlayers) cfRoomMax = +h.maxRoomPlayers; }
      return;
    }
    const t = await r.text().catch(() => '');
    mpChecked = 'bad';
    $('#mp-off').hidden = false;
    $('#mp-off').textContent = cfEnabled ? `對戰伺服器回應錯誤（${r.status}），稍後再試。` : /permission/i.test(t) || r.status === 401 ? '線上資料庫拒絕存取：Firebase 的「規則」還沒貼上對戰用的規則，房主請照設定說明貼上後按「發布」。' : `線上資料庫回應錯誤（${r.status}），稍後再試。`;
  }).catch(() => { mpChecked = null; $('#mp-off').hidden = false; $('#mp-off').textContent = '連不上線上資料庫，請確認網路後再試。'; });
}
$('#mp-join').addEventListener('click', () => { sfx.init(); audioPool.unlock(); mpJoin($('#mp-code').value); });
$('#mp-code').addEventListener('keydown', e => { if (e.key === 'Enter'){ e.preventDefault(); $('#mp-join').click(); } });
$('#mp-room').addEventListener('change', () => store.set('mpRoomName', ($('#mp-room').value || '').trim()));
$('#mp-name').addEventListener('change', () => { const v = $('#mp-name').value.trim().slice(0, 12); if (v) store.set('mpName', v); });
$('#lb-start').addEventListener('click', () => { sfx.init(); audioPool.unlock(); mpStartGame(); });
$('#lb-leave').addEventListener('click', () => { mpLeave(); goHome(); });
$('#lb-mpm').addEventListener('click', e => { const b = e.target.closest('button'); if (!b || !mp.isHost) return; settings.mpm = b.dataset.m; saveSettings(); });
$('#lb-hp').addEventListener('change', () => { if (!mp.isHost) return; settings.hostPlays = $('#lb-hp').checked; saveSettings(); });
const openTvHelp = () => { pauseTimer(); $('#tvhelp-modal').hidden = false; $('#tvhelp-modal .help-body').scrollTop = 0; };
$('#lb-tv-help').addEventListener('click', openTvHelp);
$('#btn-tv-help').addEventListener('click', openTvHelp);
$('#tvhelp-close').addEventListener('click', () => { $('#tvhelp-modal').hidden = true; resumeTimer(); });
$('#tvhelp-modal').addEventListener('click', e => { if (e.target.id === 'tvhelp-modal'){ $('#tvhelp-modal').hidden = true; resumeTimer(); } });
$('#lb-rounds').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b || !mp.isHost || !mp.room) return;
  const r = +b.dataset.r; store.set('mpRounds', r);
  mpPatchRoom({ 'cfg/r': r }); mpRender();
});
$('#lb-share').addEventListener('click', async () => {
  const link = mpLink(mp.code);
  const nm = mp.room && mp.room.nm;
  const text = `來玩「耳熟能詳」猜歌對戰！${nm ? `房間「${nm}」，` : ''}房號 ${mp.code}\n${link}`;
  if (navigator.share){ try { await navigator.share({ title: '耳熟能詳 · 好友對戰', text, url: link }); return; } catch(e){ if (e && e.name === 'AbortError') return; } }
  let ok = false;
  try { await navigator.clipboard.writeText(text); ok = true; } catch(e){
    const ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0'; document.body.appendChild(ta); ta.select();
    try { ok = document.execCommand('copy'); } catch(e2){} ta.remove();
  }
  toast(ok ? '邀請連結已複製，貼給朋友！' : '複製失敗，直接把房號 ' + mp.code + ' 告訴朋友');
});
/* Invitations are their own entry screen. The standard home form still accepts room codes and names. */
const mpInviteParam = new URLSearchParams(location.search).get('room');
const mpInviteCode = (() => {
  const code = (mpInviteParam || '').trim().toUpperCase();
  return code.length === 4 && [...code].every(c => MP_ALPHA.includes(c)) ? code : '';
})();
function mpInviteError(message){
  const note = $('#invite-error');
  note.textContent = message;
  note.hidden = !message;
}
$('#invite-form').addEventListener('submit', e => {
  e.preventDefault();
  if (!mpInviteCode || mp.busy) return;
  mpInviteError('');
  sfx.init(); audioPool.unlock();
  mpJoin(mpInviteCode, $('#invite-name'), mpInviteError);
});
$('#invite-home').addEventListener('click', () => {
  try {
    if (mpInviteCode && sessionStorage.getItem('erg_mp_room') === mpInviteCode) sessionStorage.removeItem('erg_mp_room');
  } catch(e){}
  try { history.replaceState(history.state, '', mpLink(null)); } catch(e){}
  $('#mp-code').value = '';
  goHome();
});
{
  $('#mp-name').value = store.get('mpName', '');
  $('#mp-room').value = store.get('mpRoomName', '');
  if (mpInviteParam !== null){
    $('#invite-name').value = $('#mp-name').value;
    $('#invite-code').textContent = mpInviteCode;
    $('#invite-code-label').hidden = !mpInviteCode;
    $('#invite-join').disabled = !mpInviteCode || !FB;
    if (!mpInviteCode || !FB) mpInviteError(!mpInviteCode ? '邀請連結不完整，請向房主索取新的連結。' : '目前無法連線，請稍後再試。');
    show('invite');
    $('#invite-title').focus({ preventScroll: true });
  } else {
    let code = '';
    try { code = sessionStorage.getItem('erg_mp_room') || ''; } catch(e){}
    if (code && FB){ settings.mode = 'battle'; $('#mp-code').value = code; }
  }
}

/* ================= 每日挑戰排行榜 =================
   Everyone gets the same 5 songs each day, so the first try of the day can go on a shared board:
   daily/YYYYMMDD/DEVICE = { n name, s score, c correct, g emoji grid, k = s × 10 + c, ts }, written once.
   The database sorts by k and sends at most 10 scores. dailyN/YYYYMMDD counts the players
   (raised by one in the same write as each new entry).
   (Pages before this used board/YYYYMMDD_DEVICE and downloaded the whole day each time.) */
const DAILY_TOP = 10, DAILY_RANK_LIMIT = 100, DAILY_REFRESH_MS = 5000;
function devId(){
  let id = store.get('devId', '');
  if (!/^d[a-z0-9]{8,20}$/.test(id)){ id = 'd' + Array.from(crypto.getRandomValues(new Uint8Array(10)), b => (b % 36).toString(36)).join(''); store.set('devId', id); }
  return id;
}
const dayKey = dk => String(dk).replace(/-/g, '');
const dailyUpKey = dk => 'dailyUp_' + dk;                 // this device has posted that day's score
const dailyBoards = new Map();
let dailyRead = null, dailyRankCheck = null, dailyNextReadAt = 0;
function dailyEntry(id, e){
  if (!e || typeof e !== 'object') return null;
  const x = { id, n: [...String(e.n || '')].slice(0, 12).join(''), s: +e.s || 0, c: +e.c || 0, g: [...String(e.g || '')].slice(0, 10).join('') };
  return x.n && x.s >= 0 && x.s <= 20000 ? x : null;                // drop anything no real game can score
}
/* Cloudflare: one request answers the top 10, how many played, and this device's entry with how many
   scored higher (the day's own Durable Object counts them; no 100-row pages, no static snapshot needed) */
const cfDaily = dk => cfRequest('GET', `daily/${dayKey(dk)}?id=${devId()}`);
async function dailyFetch(dk){
  const k = dayKey(dk);
  if (cfEnabled){
    const b = await cfDaily(dk);
    const list = (b.list || []).map(e => dailyEntry(e.id, e)).filter(Boolean).sort((a, b) => b.s - a.s || b.c - a.c);
    return { list, n: Math.max(+b.n || 0, list.length), at: Date.now() };
  }
  const [top, count] = await Promise.allSettled([
    fb.get(`daily/${k}`, { orderBy: '"k"', limitToLast: DAILY_TOP }),
    fb.get(`dailyN/${k}`)
  ]);
  if (top.status === 'rejected') throw top.reason;
  const list = Object.entries(top.value || {}).map(([id, e]) => dailyEntry(id, e)).filter(Boolean)
    .sort((a, b) => b.s - a.s || b.c - a.c);
  return { list, n: count.status === 'fulfilled' ? Math.max(+count.value || 0, list.length) : null, at: Date.now() };
}
const dailyRankOf = (list, k) => 1 + list.filter(e => e.s * 10 + e.c > k).length;
function dailyRows(list, mine){
  const medal = r => r === 1 ? '🥇' : r === 2 ? '🥈' : r === 3 ? '🥉' : r;
  return list.map(e => `<li class="pl${e.id === mine ? ' me' : ''}"><span class="pl-rank">${medal(dailyRankOf(list, e.s * 10 + e.c))}</span><span class="pl-name">${esc(e.n)}${e.id === mine ? '<small>你</small>' : ''}</span><span class="pl-round">${esc(e.g)} ${e.c}/5</span><b class="pl-total">${fmt(e.s)}</b></li>`).join('');
}
function dailyShow(el, button, dk){
  const { data, failed } = dailyBoards.get(dk) || {};
  const loading = dailyRead?.dk === dk;
  button.disabled = !!dailyRead;
  button.textContent = loading ? '更新中…' : '刷新排行榜';
  el.setAttribute('aria-busy', String(loading));
  const status = loading ? '正在讀取排行榜…' : failed ? (data ? '更新失敗，已顯示上次的排行' : '排行榜暫時讀不到') : '';
  const heading = dk === todayKey() ? '今日排行榜' : `${dk} 排行榜`;
  let html = status ? `<li class="mp-head" role="status">${status}</li>` : '';
  if (data){
    const mine = devId();
    const summary = !data.list.length ? '還沒有人上榜' : data.n === null ? '前 10 名' : `${data.n} 人`;
    html += `<li class="mp-head">${heading} · ${summary}</li>` + dailyRows(data.list, mine);
    if (!dailyRead && !failed && store.get(dailyUpKey(dk), false) && !data.list.some(e => e.id === mine)){
      html += '<li class="mp-head">你的成績已提交，目前未列在前 10 筆</li>';
    }
  }
  el.innerHTML = html;
}
function dailyHome(){
  const wrap = $('#home-daily-wrap');
  wrap.hidden = settings.mode !== 'daily' || !FB;
  if (!wrap.hidden){
    const today = todayKey(), info = $('#home-daily-rank-info');
    if (info.dataset.date && info.dataset.date !== today){ info.hidden = true; info.dataset.date = ''; }   // a new day began
    dailyShow($('#home-daily-board'), $('#btn-home-daily-refresh'), today);
  }
}
function dailyRenderBoards(){
  dailyHome();
  if (G?.daily && !$('#daily-board-wrap').hidden) dailyShow($('#daily-board'), $('#btn-daily-refresh'), G.dateKey);
}
async function dailyRefresh(dk, { afterPost = false, manual = false } = {}){
  if (!FB) return;
  if (afterPost){
    // A read started before the write can still return the old board.
    while (dailyRead || dailyRankCheck) await (dailyRead?.promise || dailyRankCheck);
  } else {
    if (dailyRead || dailyRankCheck) return;
    const wait = dailyNextReadAt - performance.now();
    if (wait > 0){
      if (manual) toast(`請等 ${Math.ceil(wait / 1000)} 秒再刷新排行榜`);
      return;
    }
  }
  dailyNextReadAt = performance.now() + DAILY_REFRESH_MS;
  const promise = dailyFetch(dk).then(data => {
    dailyBoards.set(dk, { data });
  }).catch(() => {
    dailyBoards.set(dk, { data: dailyBoards.get(dk)?.data, failed: true });
  }).finally(() => {
    dailyRead = null;
    dailyRenderBoards();
  });
  dailyRead = { dk, promise };
  dailyRenderBoards();
  return promise;
}
function dailyResult(g){
  const wrap = $('#daily-board-wrap');
  if (!g.daily || !FB){ wrap.hidden = true; return; }
  wrap.hidden = false;
  const rec = store.get('daily_' + g.dateKey, null);
  const done = store.get(dailyUpKey(g.dateKey), false);
  $('#daily-name').value = store.get('mpName', '');
  $('#btn-daily-submit').disabled = false;
  $('#daily-submit').hidden = !rec || done;
  $('#daily-first').hidden = !rec || done || (rec.score === g.score && rec.correct === g.correct);
  $('#result-daily-rank').hidden = !done;
  $('#result-daily-rank-info').hidden = true;
  $('#result-daily-rank-info').dataset.date = '';
  dailyShow($('#daily-board'), $('#btn-daily-refresh'), g.dateKey);
}
$('#btn-home-daily-refresh').addEventListener('click', () => dailyRefresh(todayKey(), { manual: true }));
$('#btn-daily-refresh').addEventListener('click', () => dailyRefresh(G.dateKey, { manual: true }));

const dailyRankScores = new Map();
const dailyRankQueries = new Map();
const dailyRankTime = new Intl.DateTimeFormat('zh-TW', { timeZone: 'Asia/Taipei', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
function dailyTopRank(dk, mine){
  const { data, failed } = dailyBoards.get(dk) || {};
  if (!data || failed || Date.now() - data.at >= DAILY_REFRESH_MS) return null;
  const own = data.list.find(e => e.id === mine);
  return own ? { rank: dailyRankOf(data.list, own.s * 10 + own.c), score: own.s } : null;
}
function dailyLiveResult(dk, rank, score, fallbackTotal = 0){
  const n = dailyBoards.get(dk)?.data?.n || 0;
  const total = Math.max(n, fallbackTotal);
  return { score, rank, label: '即時排名', total: total >= rank ? total : null, approximatePercent: true };
}
async function dailyCheckRank(dk, k, mine){
  if (dailyRead) await dailyRead.promise;
  const top = dailyTopRank(dk, mine);
  if (top) return top.rank;
  const previous = dailyRankQueries.get(dk);
  if (previous?.k === k && performance.now() - previous.at < DAILY_REFRESH_MS) return previous.promise;
  if (dailyRead || dailyRankCheck) return null;
  if (cfEnabled){
    const promise = cfDaily(dk).then(b => b.me ? b.above + 1 : null).catch(() => null).finally(() => { dailyRankCheck = null; });
    dailyRankCheck = promise;
    dailyRankQueries.set(dk, { k, at: performance.now(), promise });
    return promise;
  }
  const promise = fb.get(`daily/${dayKey(dk)}`, { orderBy: '"k"', startAfter: k, limitToFirst: DAILY_RANK_LIMIT }).then(rows => {
    const count = Object.keys(rows || {}).length;
    return count < DAILY_RANK_LIMIT ? count + 1 : null;
  }).catch(() => null).finally(() => { dailyRankCheck = null; });
  dailyRankCheck = promise;
  dailyRankQueries.set(dk, { k, at: performance.now(), promise });
  return promise;
}
async function dailyRankMessage(dk, show){
  const mine = devId();
  const today = dk === todayKey() && dailyTopRank(dk, mine);
  if (today) return dailyLiveResult(dk, today.rank, today.score);
  if (cfEnabled){                                   // the Worker's board is exact, and closes at 00:15 the next day
    const b = await cfDaily(dk);
    const own = b.me || (b.list || []).find(e => e.id === mine);
    if (!own) return (dk === todayKey() ? '這台裝置今天還沒有上傳成績。' : '這台裝置沒有提交這一天的成績。');
    const rank = b.me ? b.above + 1 : 1 + b.list.filter(e => e.k > own.k).length;
    return { score: own.s, rank, total: Math.max(+b.n || 0, rank), label: b.closed ? '最終排名' : '即時排名' };
  }
  const open = Date.now() < Date.parse(`${dk}T00:15:00+08:00`) + 86400000;
  const response = await fetch(`rankings/${dayKey(dk)}.json`, { cache: 'no-cache' });
  if (response.status === 404 || (response.ok && response.headers.get('content-type')?.startsWith('text/html'))){
    const live = open && dailyTopRank(dk, mine);
    return live ? dailyLiveResult(dk, live.rank, live.score) : '這一天的排名還在準備中。';
  }
  if (!response.ok) throw new Error('http ' + response.status);
  const data = await response.json();
  if (data.date !== dk || data.source !== FB || !Number.isFinite(data.asOf) || !Array.isArray(data.ranks) ||
      !Number.isInteger(data.total) || data.total < 0 || !['final', 'provisional'].includes(data.status)){
    throw new Error('invalid rank snapshot');
  }

  const final = data.status === 'final';
  const live = open && !final && dailyTopRank(dk, mine);
  const path = `daily/${dayKey(dk)}/${mine}`;
  if (live){
    const score = dailyRankScores.get(path);
    return dailyLiveResult(dk, live.rank, live.score, data.total + (score && score.ts >= data.asOf ? 1 : 0));
  }
  let score = dailyRankScores.get(path);
  if (!score){
    score = await fb.get(path);
    if (!score) return (dk === todayKey() ? '這台裝置今天還沒有上傳成績。' : '這台裝置沒有提交這一天的成績。');
    dailyRankScores.set(path, score);
  }
  const submittedLater = score.ts >= data.asOf;
  if (final && submittedLater) return '這筆成績在結算截止後提交，未列入最終排名。';
  const time = `台灣時間 ${dailyRankTime.format(data.asOf)} 更新`;
  if (!submittedLater){
    const row = data.ranks.find(([key]) => key === score.k);
    if (!row) return '這筆成績未列入這一天的排名。';
    const rank = row[1];
    if (!Number.isInteger(rank) || rank < 1 || rank > data.total) throw new Error('invalid rank');
    return { score: score.s, rank, total: data.total, label: final ? '最終排名' : '當時排名', detail: final ? '' : time };
  }

  // The first group at or below this score already has the player's insertion rank.
  const estimated = data.ranks.find(([key]) => key <= score.k)?.[1] ?? data.total + 1;
  const estimate = { score: score.s, rank: estimated, total: data.total + 1, label: '預估排名', estimated: true,
    detail: `參考 ${fmt(data.total)} 人 · ${time}。下次更新後會重新確認名次。` };
  if (!open || estimated > DAILY_RANK_LIMIT) return estimate;
  show(estimate);
  const rank = await dailyCheckRank(dk, score.k, mine);
  return rank === null ? estimate : dailyLiveResult(dk, rank, score.s, estimate.total);
}
function renderDailyRank(output, dk, result){
  if (typeof result === 'string'){ output.textContent = result; return; }
  const { label, score, rank, total, estimated, approximatePercent, detail } = result;
  const percentage = total ? rank / total * 100 : null;
  const top = percentage === null ? '' : percentage < .01 ? '前 0.01% 以內' : `前 ${percentage.toFixed(2)}%`;
  output.innerHTML = `<div class="daily-rank-caption">${esc(dk)} · ${fmt(score)} 分</div>
    <div class="daily-rank-stats">
      <div><span>${esc(label)}</span><strong>${estimated ? '約' : ''}第 ${fmt(rank)} 名</strong></div>
      ${top ? `<div><span>排名百分比</span><strong>${approximatePercent ? '約' : ''}${top}</strong></div>` : ''}
    </div>
    ${total && !estimated ? `<div class="daily-rank-caption">${approximatePercent ? '約 ' : ''}${fmt(total)} 人上榜</div>` : ''}
    ${detail ? `<div class="daily-rank-caption">${esc(detail)}</div>` : ''}`;
}
async function showDailyRank(dk, button, output){
  if (button.disabled || !/^20\d{2}-\d{2}-\d{2}$/.test(dk)) return;
  button.dataset.label ||= button.textContent;
  button.disabled = true;
  button.textContent = '查詢中…';
  output.hidden = false;
  output.dataset.date = dk;
  output.textContent = '正在讀取排名…';
  const show = result => { if (output.dataset.date === dk) renderDailyRank(output, dk, result); };
  try { show(await dailyRankMessage(dk, show)); }
  catch(e){ show('排名暫時讀不到，請稍後重試。'); }
  finally { button.disabled = false; button.textContent = button.dataset.label || (button.dataset.label = '查看我的排名'); }
}
/* only today's rank: past days aren't kept for long (7 days on Cloudflare) and a private window or
   cleared browser has a new device anyway, so there is no looking back */
$('#home-daily-rank').addEventListener('submit', event => {
  event.preventDefault();
  showDailyRank(todayKey(), $('#home-daily-rank button'), $('#home-daily-rank-info'));
});
$('#btn-result-daily-rank').addEventListener('click', () => {
  if (G?.daily) showDailyRank(G.dateKey, $('#btn-result-daily-rank'), $('#result-daily-rank-info'));
});
/* post this device's score: the entry and the raised count go in one write, so the count can't be
   raised twice by one entry; when someone else posts at the same moment the count was stale and the
   write is refused, so read it again and retry */
async function dailyPost(dk, entry){
  const k = dayKey(dk), id = devId();
  if (cfEnabled) return cfRequest('PUT', `daily/${k}?id=${id}`, entry);   // 'ok' or 'dup' (one entry per device and day)
  for (let i = 0; i < 5; i++){
    const n = +(await fb.get(`dailyN/${k}`)) || 0;
    try { await fb.patch('', { [`daily/${k}/${id}`]: entry, [`dailyN/${k}`]: n + 1 }); return 'ok'; }
    catch(e){
      if (!/http 40[13]/.test(String(e.message))) throw e;
      if (await fb.get(`daily/${k}/${id}`)) return 'dup';             // already posted (another tab, or a reply that got lost)
      await sleep(200 + Math.random() * 600);
    }
  }
  throw new Error('busy');
}
$('#btn-daily-submit').addEventListener('click', async () => {
  const g = G, btn = $('#btn-daily-submit'); if (!g || !g.daily || btn.disabled) return;
  if (store.get(dailyUpKey(g.dateKey), false)) return;
  const rec = store.get('daily_' + g.dateKey, null); if (!rec) return;
  const n = [...($('#daily-name').value || '').normalize('NFKC').trim().replace(/\s+/g, ' ')].slice(0, 12).join('');
  if (!n){ toast('先輸入暱稱'); $('#daily-name').focus(); return; }
  store.set('mpName', n);
  btn.disabled = true;
  const s = Math.max(0, Math.round(+rec.score || 0)), c = Math.max(0, Math.min(5, Math.round(+rec.correct || 0)));
  try {
    const r = await dailyPost(g.dateKey, { n, s, c, g: [...String(rec.grid || '')].slice(0, 10).join(''), k: s * 10 + c, ts: SV_TS });
    store.set(dailyUpKey(g.dateKey), true);
    if (G === g){
      $('#daily-submit').hidden = true;
      $('#result-daily-rank').hidden = false;
    }
    toast(r === 'dup' ? '這台裝置今天已經上傳過了' : '上榜了！');
    dailyRefresh(g.dateKey, { afterPost: true });
  } catch(e){ toast(e.code === 'closed' ? '這一天的排行榜已經結算了，不能再上傳' : '上傳失敗，請確認網路後再試'); }
  if (G === g) btn.disabled = false;
});
