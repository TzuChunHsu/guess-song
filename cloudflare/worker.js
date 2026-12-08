import { DurableObject } from 'cloudflare:workers';
import { z } from 'zod';

const json = (data, status = 200) =>
  Response.json(data, { status, headers: { 'Cache-Control': 'no-store' } });
const fail = (status) => json({ error: status }, status);
const local = (origin) => /^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(origin);
const pid = /^u[a-z0-9]{6,16}$/;
const device = /^d[a-z0-9]{8,20}$/;

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const origin = req.headers.get('Origin');
    if (
      origin &&
      origin !== url.origin &&
      origin !== env.PAGES_ORIGIN &&
      !(local(url.origin) && local(origin))
    )
      return fail(403);
    const headers = {
      'Access-Control-Allow-Origin': origin || url.origin,
      Vary: 'Origin',
      'Access-Control-Allow-Methods': 'GET, PUT, PATCH, DELETE, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, X-Player, X-Session',
      'Access-Control-Max-Age': '86400',
    };
    if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers });
    const match = /^\/(api|probe)\/(rooms|daily)\/([^/]+)(\/.*)?$/.exec(url.pathname);
    let res;
    if (url.pathname === '/health') {
      res = json({
        service: 'guess-song-cf-preview',
        versionId: env.CF_VERSION_METADATA.id,
        now: Date.now(),
      });
    }
    else if (
      match &&
      !(
        await env.LIMIT.limit({
          key: 'guess-song-preview:' + (req.headers.get('CF-Connecting-IP') || 'local'),
        })
      ).success
    )
      res = fail(429);
    else if (match) {
      const [, scope, kind, id] = match;
      const room = kind === 'rooms';
      const valid = room
        ? /^[A-Z2-9]{4}$/.test(id)
        : /^20\d{6}$/.test(id) &&
          new Date(Date.UTC(+id.slice(0, 4), +id.slice(4, 6) - 1, +id.slice(6)))
            .toISOString()
            .slice(0, 10)
            .replaceAll('-', '') === id;
      if (!valid) res = fail(400);
      else {
        const ns = room ? env.ROOMS : env.BOARDS;
        res = await ns.getByName(scope + ':' + id).fetch(req);
      }
    } else res = fail(404);
    if (res.webSocket) return res;
    return new Response(res.body, {
      status: res.status,
      headers: { ...Object.fromEntries(res.headers), ...headers },
    });
  },
};

async function body(req) {
  if (+req.headers.get('Content-Length') > 32768 || !req.body) return null;
  const decoder = new TextDecoder();
  let data = '',
    size = 0;
  for await (const chunk of req.body) {
    if ((size += chunk.length) > 32768) return null;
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
const active = (p, now) => p && now - p.hb < 15000;

// Normalize each allowed path before applying any of a multi-location write.
function patchValue(room, id, path, value, now) {
  const host = room.host === id;
  if (path === 'host') {
    if (typeof value !== 'string' || !pid.test(value) || !room.p[value]) return;
    if (host || (value === id && now - room.p[room.host].hb >= 20000 && active(room.p[id], now)))
      return value;
    return;
  }
  const [kind, key, field] = path.split('/');
  if (
    /^p\/u[a-z0-9]{6,16}$/.test(path) &&
    value === null &&
    (key === id || (host && !active(room.p[key], now)))
  )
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
    for (const [id, p] of Object.entries(this.state.room?.p || {})) {
      p.hb = Math.max(p.hb, this.kv.get('hb:' + id) || 0);
    }
  }
  save() {
    this.kv.put('state', this.state);
    if (!this.nextAlarm) {
      this.nextAlarm = Date.now() + 300000;
      this.ctx.waitUntil(this.ctx.storage.setAlarm(this.nextAlarm));
    }
  }
  broadcast(event) {
    const data = JSON.stringify(event);
    for (const ws of this.ctx.getWebSockets()) {
      const { id, token } = ws.deserializeAttachment();
      try {
        if (this.state.tokens[id] !== token) {
          ws.send('{"room":null}');
          ws.close(1000, 'left');
        } else ws.send(data);
      } catch {
        /* disconnected */
      }
    }
  }
  clear() {
    for (const id of Object.keys(this.state.tokens)) this.kv.delete('hb:' + id);
    this.state = { room: null, tokens: {} };
    this.kv.delete('state');
    this.broadcast({ room: null });
  }
  alarm() {
    this.nextAlarm = 0;
    if (this.state.room && Object.values(this.state.room.p).some((p) => Date.now() - p.hb < 300000))
      this.save();
    else this.clear();
  }
  webSocketMessage(ws, msg) {
    const { id, token } = ws.deserializeAttachment();
    if (msg !== 'hb' || this.state.tokens[id] !== token) return ws.close(1008, 'invalid');
    const p = this.state.room.p[id],
      now = Date.now();
    if (now - p.hb < 1000) return;
    p.hb = now;
    this.kv.put('hb:' + id, now);
    this.broadcast({ patch: { ['p/' + id + '/hb']: now } });
  }
  webSocketClose(ws) {
    ws.close(1000);
  }
  async fetch(req) {
    const url = new URL(req.url),
      path = url.pathname.split('/').slice(4).join('/');
    const method = req.method;
    const data = ['PUT', 'PATCH'].includes(method) ? await body(req) : null;
    // All mutations below are synchronous, including SQLite-backed storage.
    const { room, tokens } = this.state,
      now = Date.now();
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
      this.ctx.acceptWebSocket(server);
      server.serializeAttachment({ id, token });
      server.send(JSON.stringify({ room }));
      return new Response(null, {
        status: 101,
        webSocket: client,
        headers: { 'Sec-WebSocket-Protocol': 'songla' },
      });
    }
    if (method === 'GET') {
      if (!room) return json(null);
      if (path === 'p') return json(room.p);
      if (path === 'host') return json(room.host);
      if (/^p\/u[a-z0-9]{6,16}$/.test(path)) return json(room.p[path.slice(2)] || null);
      if (path) return fail(404);
      const { q, a, ...lite } = room;
      return json(lite);
    }
    const id = req.headers.get('X-Player'),
      token = req.headers.get('X-Session');
    if (!pid.test(id) || !/^[a-f0-9]{32}$/.test(token)) return fail(403);
    if (method === 'PUT' && !path) {
      const parsed = create.safeParse(data);
      if (!parsed.success || data.host !== id || !data.p[id] || Object.keys(data.p).length !== 1)
        return fail(400);
      if (room && Object.values(room.p).some((p) => now - p.hb < 300000)) return fail(409);
      if (room) this.clear();
      const next = parsed.data;
      next.ts = next.p[id].j = next.p[id].hb = now;
      this.state = { room: next, tokens: { [id]: token } };
      this.save();
      return json(next);
    }
    if (!room) return fail(404);
    if (method === 'PATCH' && path === 'p/' + id) {
      if (tokens[id] && tokens[id] !== token) return fail(403);
      if (!name.safeParse(data?.n).success) return fail(400);
      if (!room.p[id] && Object.keys(room.p).length >= 64) return fail(429);
      tokens[id] = token;
      const p = (room.p[id] ??= { j: now, s: 0, c: 0 });
      p.n = data.n.trim();
      p.hb = now;
      this.save();
      this.broadcast({ patch: { [path]: p } });
      return json(p);
    }
    if (tokens[id] !== token) return fail(403);
    if (method === 'DELETE' && !path) {
      if (Object.entries(room.p).some(([k, p]) => k !== id && active(p, now))) return fail(409);
      this.clear();
      return json(null);
    }
    if (method !== 'PATCH' && !(method === 'PUT' && /^q\/n\d{1,2}$/.test(path))) return fail(405);
    if (!data || typeof data !== 'object' || Array.isArray(data) || (method === 'PATCH' && path))
      return fail(400);
    const patch = {};
    for (const [k, v] of Object.entries(path ? { [path]: data } : data)) {
      const safe = patchValue(room, id, k, v, now);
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
        this.kv.delete('hb:' + k);
      }
    this.state.room = next;
    this.save();
    this.broadcast({ patch });
    return json(path ? data : patch);
  }
}

const score = z
  .strictObject({
    n: name,
    s: num.int().min(0).max(10000),
    c: num.int().min(0).max(5),
    g: str(40).optional(),
    k: num.int(),
    ts: z.unknown(),
  })
  .refine((e) => e.k === e.s * 10 + e.c);
export class Board extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    this.sql.exec(
      'CREATE TABLE IF NOT EXISTS scores (id TEXT PRIMARY KEY, n TEXT, s INTEGER, c INTEGER, g TEXT, k INTEGER, ts INTEGER)',
    );
    this.sql.exec('CREATE INDEX IF NOT EXISTS ranking ON scores(k DESC, ts, id)');
  }
  async fetch(req) {
    const url = new URL(req.url),
      id = url.searchParams.get('id');
    if (url.pathname.split('/').length !== 4 || !device.test(id)) return fail(400);
    const query = (sql, ...args) => this.sql.exec(sql, ...args).toArray();
    if (req.method === 'PUT') {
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
      return json(added.length ? 'ok' : 'dup');
    }
    if (req.method !== 'GET') return fail(405);
    const list = query('SELECT * FROM scores ORDER BY k DESC,ts,id LIMIT 10');
    const n = query('SELECT COUNT(*) AS n FROM scores')[0].n;
    const me = list.some((e) => e.id === id)
      ? null
      : query('SELECT * FROM scores WHERE id=?', id)[0] || null;
    const above = me ? query('SELECT COUNT(*) AS n FROM scores WHERE k>?', me.k)[0].n : 0;
    return json({ list, n, me, above });
  }
}
