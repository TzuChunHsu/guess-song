import { DurableObject } from 'cloudflare:workers';
import { z } from 'zod';
import { originAllowed, originList } from './origins.js';

const json = (data, status = 200) =>
  Response.json(data, { status, headers: { 'Cache-Control': 'no-store' } });
const fail = (status) => json({ error: status }, status);
const local = (origin) => /^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(origin);
const pid = /^u[a-z0-9]{6,16}$/;
const device = /^d[a-z0-9]{8,20}$/;

/* The three settings kept in each Worker's dashboard (Settings → Variables). Saving one there publishes a
   new version of the Worker by itself (no GitHub push); new rooms, new players and reconnects follow it,
   nobody already in a room is sent away, and a page already open shows the new player limit once it
   reconnects or reloads. A missing or malformed value falls back to the environment's default; a value
   out of range is held at the environment's ceiling. Production rooms never take more than 20 players;
   30 is the most this code has been load-tested with. */
const LIMITS = {
  // environment:            players (default, ceiling)   rooms (default, ceiling)   empty room kept (s)
  'guess-song-production': { MAX_ROOM_PLAYERS: [20, 20], MAX_ACTIVE_ROOMS: [1000, 10000], EMPTY_ROOM_TTL_SECONDS: [600, 86400] },
  'guess-song-event': { MAX_ROOM_PLAYERS: [30, 30], MAX_ACTIVE_ROOMS: [5, 10000], EMPTY_ROOM_TTL_SECONDS: [300, 86400] },
  'guess-song-cf-preview': { MAX_ROOM_PLAYERS: [12, 30], MAX_ACTIVE_ROOMS: [1000, 10000], EMPTY_ROOM_TTL_SECONDS: [300, 86400] },
};
const MIN = { MAX_ROOM_PLAYERS: 2, MAX_ACTIVE_ROOMS: 1, EMPTY_ROOM_TTL_SECONDS: 60 };
/* Short timers for local tests (wrangler dev --var TEST_CLAIM_LEASE_MS:3000 ...): a room's registry lease,
   a delay before a cleared room gives its place back, how long a board is kept. Read only outside
   production and the event, so a value left in a dashboard can't change them there. */
export function testMs(env, name) {
  if (['guess-song-production', 'guess-song-event'].includes(env?.SERVICE_NAME)) return null;
  const v = String(env?.[name] ?? '');
  return /^\d{1,9}$/.test(v) ? +v : null;
}
/* the daily boards keep a day for 7 days after it (Taiwan time), then delete it; older days are not served */
const KEEP_DAYS = 7;
export function limits(env) {
  const out = {};
  const table = LIMITS[env?.SERVICE_NAME] || LIMITS['guess-song-cf-preview'];
  for (const [k, [def, max]] of Object.entries(table)) {
    const min = MIN[k];
    const raw = String(env?.[k] ?? '').trim();
    const v = /^\d{1,9}$/.test(raw) ? Number(raw) : def;
    out[k] = Math.min(max, Math.max(min, v));
  }
  return { players: out.MAX_ROOM_PLAYERS, rooms: out.MAX_ACTIVE_ROOMS, ttl: out.EMPTY_ROOM_TTL_SECONDS * 1000 };
}
/* Taiwan's date, YYYYMMDD, and when a day's board closes (the next day 00:15, as the static snapshots did) */
const twDay = (t) => new Date(t + 8 * 3600000).toISOString().slice(0, 10).replaceAll('-', '');
const expired = (day, now) => day < twDay(now - KEEP_DAYS * 86400000);
const dayCloses = (day) => Date.UTC(+day.slice(0, 4), +day.slice(4, 6) - 1, +day.slice(6)) - 8 * 3600000 + 86400000 + 15 * 60000;

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const origin = req.headers.get('Origin');
    if (
      origin &&
      origin !== url.origin &&
      !originAllowed(origin, originList(env)) &&
      !(local(url.origin) && local(origin))
    )
      return fail(403);
    const headers = {
      'Access-Control-Allow-Origin': origin || url.origin,
      Vary: 'Origin',
      'Access-Control-Allow-Methods': 'GET, PUT, PATCH, POST, DELETE, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, X-Player, X-Session, Authorization',
      'Access-Control-Expose-Headers': 'X-Server-Time',
      'Access-Control-Max-Age': '86400',
    };
    if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers });
    const match = /^\/(api|probe)\/(rooms|daily)\/([^/]+)(\/.*)?$/.exec(url.pathname);
    let res;
    const imp = /^\/api\/(import|export)\/daily\/(20\d{6})$/.exec(url.pathname);
    if (url.pathname === '/health') {
      const l = limits(env);
      res = json({
        service: env.SERVICE_NAME || 'guess-song-cf-preview',
        versionId: env.CF_VERSION_METADATA.id,
        now: Date.now(),
        maxRoomPlayers: l.players,
        maxActiveRooms: l.rooms,
        emptyRoomTtlSeconds: l.ttl / 1000,
      });
    } else if (imp) {
      // Moving history (scripts/import-firebase.js in, scripts/export-cloudflare.js out for a rollback).
      // Off unless the IMPORT_TOKEN secret is set; the boards take it only as an RPC call from here,
      // never through a request a browser can send to /api/daily/...
      const token = env.IMPORT_TOKEN || '';
      const given = (req.headers.get('Authorization') || '').replace(/^Bearer /, '');
      const board = env.BOARDS.getByName('api:' + imp[2]);
      if (token.length < 24 || given !== token || !timingSafe(given, token)) res = fail(403);
      else if (expired(imp[2], Date.now())) res = json({ error: 'expired' }, 410);
      else if (imp[1] === 'import' && req.method === 'POST') {
        const rows = await body(req, 2_000_000);
        res = Array.isArray(rows) && rows.length <= 2000 ? json(await board.importRows(imp[2], rows)) : fail(400);
      } else if (imp[1] === 'export' && req.method === 'GET') res = json(await board.exportRows());
      else res = fail(405);
    } else if (
      match &&
      env.LIMIT && // (test/load.jsonc leaves the limiter out to load-test from one address)
      !(
        await env.LIMIT.limit({
          key: 'guess-song-preview:' + (req.headers.get('CF-Connecting-IP') || 'local'),
        })
      ).success
    )
      res = fail(429);
    else if (match) {
      const [, scope, kind, id, rest] = match;
      const room = kind === 'rooms';
      const valid = room
        ? /^[A-Z2-9]{4}$/.test(id)
        : /^20\d{6}$/.test(id) &&
          new Date(Date.UTC(+id.slice(0, 4), +id.slice(4, 6) - 1, +id.slice(6)))
            .toISOString()
            .slice(0, 10)
            .replaceAll('-', '') === id;
      if (!valid) res = fail(400);
      else if (!room && rest) res = fail(404); // a board answers its day's address only
      else if (!room && expired(id, Date.now())) res = json({ error: 'expired' }, 410); // deleted after KEEP_DAYS
      else {
        const ns = room ? env.ROOMS : env.BOARDS;
        res = await ns.getByName(scope + ':' + id).fetch(req);
      }
    } else res = fail(404);
    if (res.webSocket) return res;
    if (match && res.status >= 400) {
      console.warn({
        event: 'api_error',
        scope: match[1],
        resource: match[2],
        method: req.method,
        status: res.status,
      });
    }
    return new Response(res.body, {
      status: res.status,
      headers: { ...Object.fromEntries(res.headers), ...headers, 'X-Server-Time': String(Date.now()) },
    });
  },
};

const timingSafe = (a, b) => {
  let d = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) d |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return d === 0;
};
async function body(req, max = 32768) {
  if (+req.headers.get('Content-Length') > max || !req.body) return null;
  const decoder = new TextDecoder();
  let data = '',
    size = 0;
  for await (const chunk of req.body) {
    if ((size += chunk.length) > max) return null;
    data += decoder.decode(chunk, { stream: true });
  }
  try {
    return JSON.parse(data + decoder.decode());
  } catch {
    return null;
  }
}
const num = z.number();
const str = (n) => z.string().max(n);
const name = str(30).trim().min(1);
const config = z
  .strictObject({
    cats: z.array(str(8)).max(100),
    themes: z.array(str(32)).max(100),
    singers: z.array(str(60)).max(100),
    by: str(16),
    diff: str(16),
    m: z.enum(['tv', 'online']),
    ans: z.enum(['choice', 'type', 'work']),
    y0: num,
    y1: num,
    n: num,
    t: num,
    clip: z.union([num, str(16)]),
    r: num.int().min(1).max(100),
    hp: z.union([num, z.boolean()]),
  })
  .partial();
const question = z.strictObject({
  s: num,
  u: str(800),
  st: num.optional(),
  o: z.array(num).max(10).optional(),
  op: z
    .array(z.tuple([num, str(200), str(200), z.union([num, str(200)])]))
    .max(10)
    .optional(),
  src: str(40).optional(),
  art: str(800).optional(),
  th: str(800).optional(),
  lk: str(800).optional(),
  alt: z.array(str(800)).max(10).optional(),
  ch: num.optional(),
  ce: num.optional(),
});
const answer = z.strictObject({ k: num, t: num.optional(), p: num.optional(), g: str(40).optional() });
const create = z.strictObject({
  host: z.string().regex(pid),
  nm: str(40).optional(),
  v: num,
  bv: str(16),
  st: z.literal('lobby'),
  cfg: config,
  ts: z.unknown(),
  p: z.record(
    z.string().regex(pid),
    z.strictObject({
      n: name,
      j: z.unknown(),
      hb: z.unknown(),
      s: z.literal(0),
      c: z.literal(0),
    }),
  ),
});
const hostFields = new Map([
  ['cfg', config],
  ['cfg/r', config.shape.r.unwrap()],
  ['st', z.enum(['lobby', 'play', 'end'])],
  ['gk', str(32)],
  ['cur', num.int().min(0).max(99)],
  ['at', num.nullable()],
]);
const CONNECT_GRACE = 15000;
const HOST_GRACE = 15000;
const PING_LEASE = 32000;
const CLAIM_LEASE = 30 * 60000; // a room's place under MAX_ACTIVE_ROOMS, renewed while it lives
const leaseFor = (env, ttl) => testMs(env, 'TEST_CLAIM_LEASE_MS') ?? Math.max(CLAIM_LEASE, ttl + 10 * 60000); // outlives an empty room's wait

// Normalize each allowed path before applying any of a multi-location write.
function patchValue(room, id, path, value, now, online, successor) {
  const host = room.host === id;
  if (path === 'host') {
    if (typeof value !== 'string' || !pid.test(value) || !room.p[value]) return;
    if (host || (value === id && successor === id)) return value;
    return;
  }
  const [kind, key, field] = path.split('/');
  if (/^p\/u[a-z0-9]{6,16}$/.test(path) && value === null && (key === id || (host && !online.has(key))))
    return null;
  if (
    /^p\/u[a-z0-9]{6,16}\/(s|c|tt)$/.test(path) &&
    room.p[key] &&
    (key === id || (host && value === 0))
  )
    return num.safeParse(value).data;
  if (/^(a|bad)\/n\d{1,2}\/u[a-z0-9]{6,16}$/.test(path) && field === id)
    return (kind === 'a' ? answer : str(12)).safeParse(value).data;
  if (!host) return;
  if (path === 'ts' || /^ext\/n\d{1,2}\/e\d{1,2}$/.test(path)) return now;
  if (/^(q|a|bad|ext|bad\/n\d{1,2})$/.test(path) && value === null) return null;
  if (/^q\/n\d{1,2}$/.test(path)) return question.nullable().safeParse(value).data;
  return hostFields.get(path)?.safeParse(value).data;
}
function apply(room, path, value) {
  const parts = path.split('/'),
    last = parts.pop();
  let node = room;
  for (const key of parts) node = node[key] ??= {};
  if (value === null) delete node[last];
  else node[last] = value;
}

export class Room extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.kv = ctx.storage.kv;
    this.state = this.kv.get('state') || { room: null, tokens: {} };
    this.limits = limits(env);
    // Legacy heartbeat timestamps are only needed while an old page keeps the object active.
    this.legacySeen = new WeakMap();
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair('ping', 'pong'));
    ctx.blockConcurrencyWhile(async () => {
      this.nextAlarm = await ctx.storage.getAlarm();
    });
  }
  save() {
    this.kv.put('state', this.state);
  }
  sockets() {
    return this.ctx.getWebSockets().filter((ws) => {
      const peer = ws.deserializeAttachment();
      return peer && this.state.tokens[peer.id] === peer.token && ws.readyState === WebSocket.OPEN;
    });
  }
  lastSeen(ws) {
    const peer = ws.deserializeAttachment();
    return Math.max(
      peer.connectedAt || 0,
      this.ctx.getWebSocketAutoResponseTimestamp(ws)?.getTime() || 0,
      this.legacySeen.get(ws) || 0,
      // Sockets accepted by the previous version have no connectedAt in their attachment.
      peer.connectedAt ? 0 : this.state.room.p[peer.id].hb,
    );
  }
  presence(now, except) {
    const online = new Map();
    for (const [id, player] of Object.entries(this.state.room.p)) {
      if (!player.offlineAt && now < player.hb + CONNECT_GRACE)
        online.set(id, player.hb + CONNECT_GRACE);
    }
    for (const ws of this.sockets()) {
      if (ws === except) continue;
      const { id } = ws.deserializeAttachment();
      const until = this.lastSeen(ws) + PING_LEASE;
      if (until > now) online.set(id, Math.max(until, online.get(id) || 0));
    }
    return online;
  }
  firstOnline(online, exclude) {
    const { p } = this.state.room;
    return [...online.keys()]
      .filter((id) => id !== exclude)
      .sort((a, b) => p[a].j - p[b].j || a.localeCompare(b))[0];
  }
  successor(now, online) {
    const { host, p } = this.state.room;
    const player = p[host];
    const after = player.offlineAt ? player.offlineAt + HOST_GRACE : player.hb + CONNECT_GRACE;
    if (online.has(host) || now < after) return undefined;
    const connected = this.sockets().filter((ws) => this.lastSeen(ws) + PING_LEASE > now);
    const candidates = new Map(connected.map((ws) => [ws.deserializeAttachment().id, true]));
    return this.firstOnline(candidates, host);
  }
  schedule(now, online) {
    const { host, p } = this.state.room;
    const player = p[host];
    const deadlines = [...online.values()];
    if (!online.has(host) && player.offlineAt && online.size && now < player.offlineAt + HOST_GRACE)
      deadlines.push(player.offlineAt + HOST_GRACE);
    if (!online.size)
      deadlines.push(
        Math.max(now + 1, ...Object.values(p).map((p) => (p.offlineAt || p.hb) + this.limits.ttl)),
      );
    const next = Math.min(...deadlines);
    if (Number.isFinite(next) && (this.nextAlarm === null || next < this.nextAlarm)) {
      this.nextAlarm = next;
      // If storage refuses the alarm, forget it, so the next schedule() tries again instead of
      // believing an alarm is already set (the room would never time out players or close).
      this.ctx.waitUntil(
        this.ctx.storage.setAlarm(next).catch((e) => {
          if (this.nextAlarm === next) this.nextAlarm = null;
          console.warn({ event: 'alarm_set_failed', error: String(e) });
        }),
      );
    }
  }
  wireRoom(room, now, online, modern) {
    if (modern) return { ...room, online: [...online.keys()], max: this.limits.players };
    // Older tabs still derive presence from hb. Send fresh timestamps without saving them.
    const players = Object.fromEntries(
      Object.entries(room.p).map(([id, p]) => [id, { ...p, hb: online.has(id) ? now : 0 }]),
    );
    return { ...room, p: players };
  }
  broadcast(patch, now, online) {
    for (const ws of this.ctx.getWebSockets()) {
      const peer = ws.deserializeAttachment();
      if (!peer || ws.readyState !== WebSocket.OPEN) continue;
      try {
        if (this.state.tokens[peer.id] !== peer.token) {
          ws.send('{"room":null}');
          ws.close(1000, 'left');
        } else if (peer.modern) {
          ws.send(JSON.stringify({ patch, online: [...online.keys()] }));
        } else {
          ws.send(JSON.stringify({ patch: this.legacyPatch(patch, now, online) }));
        }
      } catch {
        /* The close handler will update presence for this socket. */
      }
    }
  }
  legacyPatch(patch, now, online) {
    const result = { ...patch };
    for (const id of Object.keys(this.state.room.p))
      result['p/' + id + '/hb'] = online.has(id) ? now : 0;
    return result;
  }
  /* MAX_ACTIVE_ROOMS: one small registry per Worker counts the live rooms (never touched by heartbeats) */
  // the test page's /probe rooms count toward the same limit as players' rooms
  registry() {
    return this.env.REGISTRY.getByName('rooms');
  }
  lease() {
    return leaseFor(this.env, this.limits.ttl);
  }
  placeDue(now) {
    return !!(this.state.room && this.state.code && (this.state.overLimit || now - (this.state.claimedAt || 0) > this.lease() / 3));
  }
  /* renew this room's place. Only a renewal that succeeded counts (a failed one is tried again at the next
     alarm or join); one refused because the place lapsed and the limit is now full marks the room over the
     limit: its players carry on, nobody new joins until a renewal succeeds. Resolves false when refused. */
  renewPlace() {
    if (this.renewing) return this.renewing;
    const { code, gen } = this.state;
    this.renewing = this.registry()
      .claim(code, this.limits.rooms, this.lease(), gen)
      .then((r) => {
        if (!this.state.room || this.state.gen !== gen) return true; // the room changed meanwhile
        if (r.ok) Object.assign(this.state, { claimedAt: Date.now(), overLimit: false });
        else {
          this.state.overLimit = true;
          console.warn({ event: 'room_limit_renewal_refused', active: r.active, max: this.limits.rooms });
        }
        this.save();
        return r.ok;
      })
      .catch(() => !this.state.overLimit) // the registry didn't answer: try again later
      .finally(() => (this.renewing = null));
    return this.renewing;
  }
  clear(keepPlace = false) {
    // only this room's own registration goes: a newer room under the same code has another gen
    if (this.state.code && !keepPlace) {
      const { code, gen } = this.state, delay = testMs(this.env, 'TEST_RELEASE_DELAY_MS') || 0;
      const release = () => this.registry().release(code, gen);
      this.ctx.waitUntil((delay ? new Promise((ok) => setTimeout(ok, delay)).then(release) : release()).catch(() => {}));
    }
    for (const id of Object.keys(this.state.tokens)) this.kv.delete('hb:' + id);
    this.state = { room: null, tokens: {} };
    this.kv.delete('state');
    this.broadcast({}, Date.now(), new Map());
    if (!keepPlace) {
      // The room is over and its callers write nothing after this: empty the storage completely, so the object
      // stops taking (billed) space. Deleting keys leaves SQLite's own metadata behind; deleteAll() removes it,
      // and with a compatibility date of 2026-02-24 or later the alarm too. Other events wait until it is done,
      // so a room created right after under the same code can't be wiped by it. If it fails, the room is still
      // gone (its keys were deleted above); only the leftovers stay, and a leftover alarm finds no room and stops.
      // (clear(true) replaces a room with a new one at once, so it keeps to deleting keys.)
      this.nextAlarm = null;
      this.ctx.blockConcurrencyWhile(() =>
        this.ctx.storage.deleteAll().catch((e) => console.warn({ event: 'storage_delete_failed', error: String(e) })),
      );
    } else if (this.nextAlarm !== null) {
      this.nextAlarm = null;
      // A leftover alarm only finds an empty room and stops, so a failed delete just gets logged.
      this.ctx.waitUntil(
        this.ctx.storage.deleteAlarm().catch((e) => console.warn({ event: 'alarm_delete_failed', error: String(e) })),
      );
    }
  }
  markOffline(id, now, online) {
    const player = this.state.room.p[id];
    if (!player || online.has(id) || player.offlineAt) return false;
    player.offlineAt = now;
    return true;
  }
  alarm() {
    this.nextAlarm = null;
    const { room } = this.state;
    if (!room) return;
    const now = Date.now();
    const online = this.presence(now);
    let changed = false;
    for (const ws of this.sockets()) {
      if (this.lastSeen(ws) + PING_LEASE > now) continue;
      const { id } = ws.deserializeAttachment();
      changed = this.markOffline(id, now, online) || changed;
      ws.close(4000, 'presence timeout');
    }
    for (const [id, p] of Object.entries(room.p)) {
      if (!online.has(id) && !p.offlineAt && now >= p.hb + CONNECT_GRACE) {
        // HTTP join was abandoned, so use its original timestamp for room retention.
        p.offlineAt = p.hb;
        changed = true;
      }
    }
    if (!online.size && Object.values(room.p).every((p) => now - (p.offlineAt || p.hb) >= this.limits.ttl)) {
      console.info({ event: 'room_reaped' });
      this.clear();
      return;
    }
    const successor = this.successor(now, online);
    if (successor) {
      room.host = successor;
      changed = true;
      console.info({ event: 'host_transferred', reason: 'disconnect' });
    }
    if (changed) this.save();
    if (changed) this.broadcast(successor ? { host: successor } : {}, now, online);
    if (this.placeDue(now)) this.ctx.waitUntil(this.renewPlace());
    this.schedule(now, online);
  }
  webSocketMessage(ws, msg) {
    const peer = ws.deserializeAttachment();
    if (msg !== 'hb' || !peer || peer.modern || this.state.tokens[peer.id] !== peer.token) {
      ws.close(1008, 'invalid');
      return;
    }
    const now = Date.now();
    this.legacySeen.set(ws, now);
    ws.send(JSON.stringify({ patch: this.legacyPatch({}, now, this.presence(now)) }));
  }
  webSocketClose(ws) {
    ws.close(1000);
    const peer = ws.deserializeAttachment();
    if (!peer || this.state.tokens[peer.id] !== peer.token) return;
    const now = Date.now();
    const online = this.presence(now, ws);
    const player = this.state.room.p[peer.id];
    if (
      this.sockets().some(
        (other) =>
          other !== ws &&
          other.deserializeAttachment().id === peer.id &&
          this.lastSeen(other) + PING_LEASE > now,
      )
    )
      return;
    online.delete(peer.id);
    if (this.markOffline(peer.id, now, online)) {
      this.save();
      this.broadcast({}, now, online);
    }
    this.schedule(now, online);
  }
  async fetch(req) {
    const url = new URL(req.url),
      path = url.pathname.split('/').slice(4).join('/');
    const method = req.method;
    this.limits = limits(this.env);
    this.scope = url.pathname.split('/')[1];
    const data = ['PUT', 'PATCH'].includes(method) ? await body(req) : null;
    // All mutations below are synchronous, including SQLite-backed storage.
    const { room, tokens } = this.state,
      now = Date.now();
    const online = room ? this.presence(now) : new Map();
    if (method === 'GET' && path === 'ws') {
      const [proto, id, token] = (req.headers.get('Sec-WebSocket-Protocol') || '').split(/,\s*/);
      if (
        req.headers.get('Upgrade') !== 'websocket' ||
        proto !== 'songla' ||
        !pid.test(id) ||
        !token ||
        tokens[id] !== token
      )
        return fail(403);
      if (this.ctx.getWebSockets().length >= 128) return fail(429);
      const [client, server] = Object.values(new WebSocketPair());
      const modern = url.searchParams.get('presence') === '1';
      this.ctx.acceptWebSocket(server);
      server.serializeAttachment({ id, token, modern, connectedAt: now });
      online.set(id, now + PING_LEASE);
      if (room.p[id].offlineAt) {
        delete room.p[id].offlineAt;
        room.p[id].hb = now;
        this.save();
      }
      server.send(JSON.stringify({ room: this.wireRoom(room, now, online, modern), now }));
      this.broadcast({}, now, online);
      this.schedule(now, online);
      return new Response(null, {
        status: 101,
        webSocket: client,
        headers: { 'Sec-WebSocket-Protocol': 'songla' },
      });
    }
    if (method === 'GET') {
      if (!room) return json(null);
      const visible = this.wireRoom(room, now, online, false);
      if (path === 'p') return json(visible.p);
      if (path === 'host') return json(room.host);
      if (/^p\/u[a-z0-9]{6,16}$/.test(path)) return json(room.p[path.slice(2)] || null);
      if (path) return fail(404);
      const { q, a, ...lite } = visible;
      return json({ ...lite, max: this.limits.players });
    }
    const id = req.headers.get('X-Player'),
      token = req.headers.get('X-Session');
    if (!pid.test(id) || !/^[a-f0-9]{32}$/.test(token)) return fail(403);
    if (method === 'PUT' && !path) {
      const parsed = create.safeParse(data);
      if (!parsed.success || data.host !== id || !data.p[id] || Object.keys(data.p).length !== 1)
        return fail(400);
      if (
        room &&
        (online.size || Object.values(room.p).some((p) => now - (p.offlineAt || p.hb) < this.limits.ttl))
      )
        return fail(409);
      const code = this.scope + ':' + url.pathname.split('/')[3]; // its place in the shared registry
      // take a place under MAX_ACTIVE_ROOMS first (a room being reused already has one)
      const gen = crypto.randomUUID(); // this room's registration; an older room's late release can't remove it
      const claim = await this.registry().claim(code, this.limits.rooms, this.lease(), gen);
      if (!claim.ok) {
        console.warn({ event: 'room_limit', active: claim.active, max: this.limits.rooms });
        return json({ error: 'too_many_rooms', max: this.limits.rooms }, 503);
      }
      if (this.state.room && this.state.room !== room) return fail(409); // another create got in meanwhile
      if (room) this.clear(true); // the old room's place is the one just claimed: keep it
      const next = parsed.data;
      next.ts = next.p[id].j = next.p[id].hb = now;
      this.state = { room: next, tokens: { [id]: token }, code, gen, claimedAt: now };
      this.save();
      this.schedule(now, this.presence(now));
      return json(next);
    }
    if (!room) return fail(404);
    if (method === 'PATCH' && path === 'p/' + id) {
      if (tokens[id] && tokens[id] !== token) return fail(403);
      if (!name.safeParse(data?.n).success) return fail(400);
      if (!room.p[id] && this.placeDue(now)) {
        // a newcomer waits for the room's place to be confirmed (about every 10 minutes, or after a refusal)
        const ok = await this.renewPlace();
        if (this.state.room !== room) return fail(409);
        if (!ok) return json({ error: 'too_many_rooms', max: this.limits.rooms }, 503);
        for (const [k, v] of this.presence(Date.now())) online.set(k, v);
      }
      // a full lobby first lets go of players who have left (never the host), as the Firebase version did,
      // but only when that makes room: otherwise nothing changes (after the limit was lowered, say)
      const count = Object.keys(room.p).length;
      let dropped = [];
      if (!room.p[id] && count >= this.limits.players && room.st === 'lobby') {
        const gone = Object.keys(room.p).filter((o) => o !== room.host && !online.has(o));
        const need = count - this.limits.players + 1;
        if (gone.length >= need) dropped = gone.slice(0, need);
      }
      for (const other of dropped) {
        delete room.p[other];
        delete tokens[other];
      }
      if (!room.p[id] && Object.keys(room.p).length >= this.limits.players) {
        console.info({ event: 'room_full', max: this.limits.players });
        return json({ error: 'room_full', max: this.limits.players }, 429);
      }
      tokens[id] = token;
      const p = (room.p[id] ??= { j: now, s: 0, c: 0 });
      p.n = data.n.trim();
      p.hb = now;
      delete p.offlineAt;
      online.set(id, Math.max(online.get(id) || 0, now + CONNECT_GRACE));
      const successor = this.successor(now, online);
      if (successor) room.host = successor;
      this.save();
      const patch = { [path]: p };
      for (const other of dropped) patch['p/' + other] = null; // everyone's list loses them too
      if (successor) patch.host = successor;
      this.broadcast(patch, now, online);
      this.schedule(now, online);
      return json(p);
    }
    if (tokens[id] !== token) return fail(403);
    if (method === 'DELETE' && !path) {
      if ([...online.keys()].some((k) => k !== id)) return fail(409);
      this.clear();
      return json(null);
    }
    if (method === 'DELETE' && path === 'p/' + id) {
      online.delete(id);
      const successor = room.host === id ? this.firstOnline(online, id) : undefined;
      if (!online.size) this.clear();
      else {
        const patch = { [path]: null };
        if (successor) patch.host = room.host = successor;
        delete room.p[id];
        delete tokens[id];
        this.kv.delete('hb:' + id);
        this.save();
        this.broadcast(patch, now, online);
        this.schedule(now, online);
      }
      return json(null);
    }
    if (method !== 'PATCH' && !(method === 'PUT' && /^q\/n\d{1,2}$/.test(path))) return fail(405);
    if (!data || typeof data !== 'object' || Array.isArray(data) || (method === 'PATCH' && path))
      return fail(400);
    const patch = {};
    for (const [k, v] of Object.entries(path ? { [path]: data } : data)) {
      const safe = patchValue(room, id, k, v, now, online, this.successor(now, online));
      if (safe === undefined) return fail(403);
      patch[k] = safe;
    }
    const next = structuredClone(room);
    for (const [k, v] of Object.entries(patch)) apply(next, k, v);
    if (!next.p[next.host] || Object.keys(next.p).some((k) => !tokens[k])) return fail(409);
    if (JSON.stringify(next).length > 400000) return fail(413);
    for (const k of Object.keys(tokens))
      if (!next.p[k]) {
        delete tokens[k];
        online.delete(k);
        this.kv.delete('hb:' + k);
      }
    this.state.room = next;
    this.save();
    this.broadcast(patch, now, online);
    this.schedule(now, online);
    return json(path ? data : patch);
  }
}

/* MAX_ACTIVE_ROOMS: the live rooms of one Worker, the test page's /probe rooms included (as api:CODE and
   probe:CODE, so the same code in both is two rooms).
   A room takes a place when it is created, renews it every ten minutes or so while it lives, and gives it
   back when it is cleared; a place nobody renewed in CLAIM_LEASE (a room that crashed) frees itself. */
export class Registry extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    this.sql.exec('CREATE TABLE IF NOT EXISTS rooms (code TEXT PRIMARY KEY, until INTEGER NOT NULL, gen TEXT)');
    // a registry made before generations: add the column (old rooms have none, and release as '')
    if (!this.sql.exec("SELECT 1 FROM pragma_table_info('rooms') WHERE name = 'gen'").toArray().length)
      this.sql.exec('ALTER TABLE rooms ADD COLUMN gen TEXT');
  }
  /* a code belongs to one Room object, so an unexpired entry for it is that room's place whichever
     generation holds it now; claiming moves it to the new generation */
  claim(code, max, lease, gen = '') {
    const now = Date.now();
    this.sql.exec('DELETE FROM rooms WHERE until < ?', now);
    const mine = this.sql.exec('SELECT 1 FROM rooms WHERE code = ?', code).toArray().length;
    const active = this.sql.exec('SELECT COUNT(*) AS n FROM rooms').one().n;
    if (!mine && active >= max) return { ok: false, active };
    this.sql.exec('INSERT OR REPLACE INTO rooms (code, until, gen) VALUES (?, ?, ?)', code, now + lease, gen);
    return { ok: true, active: active + (mine ? 0 : 1) };
  }
  // only the generation that registered gives the place back (a late release from an older room is ignored)
  release(code, gen = '') {
    this.sql.exec("DELETE FROM rooms WHERE code = ? AND COALESCE(gen, '') = ?", code, gen);
  }
  count() {
    this.sql.exec('DELETE FROM rooms WHERE until < ?', Date.now());
    return this.sql.exec('SELECT COUNT(*) AS n FROM rooms').one().n;
  }
}

const score = z
  .strictObject({
    n: name,
    s: num.int().min(0).max(20000),
    c: num.int().min(0).max(5),
    g: str(40).optional(),
    k: num.int(),
    ts: z.unknown(),
  })
  .refine((e) => e.k === e.s * 10 + e.c);
const BOARD_SUMMARY_TTL = 30000;
const DISPLAY_RANK_LIMIT = 100;

export class Board extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    this.init();
  }
  init() {
    this.ctx.storage.transactionSync(() => {
      this.sql.exec(
        'CREATE TABLE IF NOT EXISTS scores (id TEXT PRIMARY KEY, n TEXT, s INTEGER, c INTEGER, g TEXT, k INTEGER, ts INTEGER)',
      );
      this.sql.exec('CREATE INDEX IF NOT EXISTS ranking ON scores(k DESC, ts, id)');
      this.sql.exec(
        'CREATE TABLE IF NOT EXISTS board_summary (id INTEGER PRIMARY KEY CHECK (id = 1), n INTEGER NOT NULL)',
      );
      // Existing daily objects need one count to seed their total. Subsequent activations read
      // the singleton row. The trigger keeps the total consistent even through a Worker rollback.
      if (!this.sql.exec('SELECT 1 FROM board_summary WHERE id = 1').toArray().length)
        this.sql.exec('INSERT INTO board_summary (id, n) SELECT 1, COUNT(*) FROM scores');
      this.sql.exec(`
        CREATE TRIGGER IF NOT EXISTS scores_increment_total AFTER INSERT ON scores
        BEGIN
          UPDATE board_summary SET n = n + 1 WHERE id = 1;
        END
      `);
    });
  }
  /* the day is deleted KEEP_DAYS after it: 00:00 Taiwan time on the 8th day after (an alarm set with the
     first score; boards from before this get theirs on their next request) */
  async keep(day, now) {
    if (this.kept) return;
    this.kept = true;
    if ((await this.ctx.storage.getAlarm()) !== null) return;
    if (!this.sql.exec('SELECT 1 FROM scores LIMIT 1').toArray().length) return (this.kept = false);
    const test = testMs(this.env, 'TEST_BOARD_KEEP_MS');
    await this.ctx.storage.setAlarm(test !== null ? now + test : dayCloses(day) - 15 * 60000 + KEEP_DAYS * 86400000);
  }
  async alarm() {
    await this.ctx.storage.deleteAll();
    this.summary = null;
    this.kept = false;
    this.init();
    console.info({ event: 'board_deleted' });
  }
  getSummary() {
    const now = Date.now();
    if (!this.summary || now >= this.summaryExpires) {
      const list = this.sql.exec('SELECT * FROM scores ORDER BY k DESC,ts,id LIMIT 10').toArray();
      const { n } = this.sql.exec('SELECT n FROM board_summary WHERE id = 1').one();
      this.summary = { list, n };
      this.summaryExpires = now + BOARD_SUMMARY_TTL;
    }
    return this.summary;
  }
  async fetch(req) {
    const url = new URL(req.url),
      id = url.searchParams.get('id'),
      day = url.pathname.split('/')[3];
    const query = (sql, ...args) => this.sql.exec(sql, ...args).toArray();
    if (url.pathname.split('/').length !== 4 || !device.test(id)) return fail(400);
    const now = Date.now(), closed = now >= dayCloses(day);
    if (req.method === 'PUT') {
      // only today's board (Taiwan time) takes scores, and yesterday's until 00:15, when it closes
      if (closed || day > twDay(now)) return json({ error: 'closed' }, 403);
      const result = score.safeParse(await body(req));
      if (!result.success) return fail(400);
      const { n, s, c, g, k } = result.data;
      const added = query(
        'INSERT OR IGNORE INTO scores VALUES (?,?,?,?,?,?,?) RETURNING id',
        id,
        n,
        s,
        c,
        g || '',
        k,
        Date.now(),
      );
      if (added.length) this.summary = null;
      await this.keep(day, now);
      return json(added.length ? 'ok' : 'dup');
    }
    if (req.method !== 'GET') return fail(405);
    await this.keep(day, now);
    const { list, n } = this.getSummary();
    const me = list.some((e) => e.id === id)
      ? null
      : query('SELECT * FROM scores WHERE id=?', id)[0] || null;
    let above = 0;
    if (me) {
      // The game displays 100+ from this threshold. Older clients can still request an exact rank.
      above =
        url.searchParams.get('rankLimit') === String(DISPLAY_RANK_LIMIT)
          ? query(
              'SELECT COUNT(*) AS n FROM (SELECT 1 FROM scores WHERE k>? LIMIT ?)',
              me.k,
              DISPLAY_RANK_LIMIT,
            )[0].n
          : query('SELECT COUNT(*) AS n FROM scores WHERE k>?', me.k)[0].n;
    }
    return json({ list, n, me, above, closed });
  }
  /* history from Firebase (RPC from the authenticated route only): entries keep their own time, a device
     already on the board is skipped; nothing a normal request can reach */
  async importRows(day, rows) {
    let inserted = 0, skipped = 0, invalid = 0;
    this.ctx.storage.transactionSync(() => {
      for (const r of rows) {
        const e = score.safeParse({ n: r?.n, s: r?.s, c: r?.c, g: r?.g || undefined, k: r?.k, ts: r?.ts });
        if (!e.success || !device.test(r.id) || !Number.isInteger(r.ts) || r.ts <= 0) { invalid++; continue; }
        const added = this.sql.exec('INSERT OR IGNORE INTO scores VALUES (?,?,?,?,?,?,?) RETURNING id', r.id, e.data.n, e.data.s, e.data.c, e.data.g || '', e.data.k, r.ts).toArray();
        added.length ? inserted++ : skipped++;
      }
    });
    if (inserted) this.summary = null;
    await this.keep(day, Date.now());
    const { n } = this.sql.exec('SELECT n FROM board_summary WHERE id = 1').one();
    console.info({ event: 'board_import', inserted, skipped, invalid });
    return { inserted, skipped, invalid, total: n };
  }
  /* every entry of the day, for a rollback to Firebase (RPC from the authenticated route only) */
  exportRows() {
    return this.sql.exec('SELECT id, n, s, c, g, k, ts FROM scores ORDER BY k DESC, ts, id').toArray();
  }
}
