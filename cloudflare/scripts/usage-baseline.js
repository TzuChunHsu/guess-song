import assert from 'node:assert/strict';
import { setTimeout as wait } from 'node:timers/promises';

const target = new URL(process.argv[2] || 'http://127.0.0.1:8787');
const local = ['localhost', '127.0.0.1'].includes(target.hostname);
assert.ok(
  local || /^https:\/\/guess-song-cf-preview\.[a-z0-9-]+\.workers\.dev$/.test(target.origin),
  'Use the preview Worker or a local runtime',
);

const makePlayer = (n) => ({
  id: 'u' + crypto.randomUUID().replaceAll('-', '').slice(0, 12),
  token: crypto.randomUUID().replaceAll('-', ''),
  n,
});
const players = [makePlayer('Baseline A'), makePlayer('Baseline B')];
const [host, guest] = players;
const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
const code = Array.from(
  crypto.getRandomValues(new Uint8Array(4)),
  (byte) => alphabet[byte % alphabet.length],
).join('');
const path = '/probe/rooms/' + code;
let requests = 0;
let created = false;
let measuring = false;
const counts = players.map(() => ({ sent: 0, pong: 0, presenceUpdates: 0, otherFrames: 0 }));

async function request(route, method = 'GET', player, body) {
  requests++;
  const response = await fetch(new URL(route, target), {
    method,
    headers: player ? { 'X-Player': player.id, 'X-Session': player.token } : {},
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(10000),
  });
  assert.ok(response.ok, method + ' ' + route + ' returned ' + response.status);
  return response.json();
}

function connect(player, i) {
  const url = new URL(path + '/ws?presence=1', target);
  url.protocol = local && target.protocol === 'http:' ? 'ws:' : 'wss:';
  const socket = new WebSocket(url, ['songla', player.id, player.token]);
  player.socket = socket;
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(
      () => reject(new Error('Timed out waiting for the room snapshot')),
      10000,
    );
    socket.addEventListener('message', ({ data }) => {
      const count = counts[i];
      if (data === 'pong') {
        if (measuring) count.pong++;
        return;
      }
      const message = JSON.parse(data);
      if ('room' in message) {
        clearTimeout(timeout);
        resolve(Array.isArray(message.room?.online));
      } else if (measuring) {
        if (
          Array.isArray(message.online) ||
          Object.keys(message.patch || {}).some((key) => key.endsWith('/hb'))
        )
          count.presenceUpdates++;
        else count.otherFrames++;
      }
    });
    socket.addEventListener(
      'error',
      () => {
        clearTimeout(timeout);
        reject(new Error('WebSocket handshake failed'));
      },
      { once: true },
    );
  });
}

try {
  const health = await request('/health');
  const now = Date.now();
  await request(path, 'PUT', host, {
    v: 2,
    bv: 'baseline',
    host: host.id,
    st: 'lobby',
    ts: now,
    cfg: { r: 5 },
    p: { [host.id]: { n: host.n, j: now, hb: now, s: 0, c: 0 } },
  });
  created = true;
  await request(path + '/p/' + guest.id, 'PATCH', guest, { n: guest.n });
  const modes = await Promise.all(players.map(connect));
  assert.equal(modes[0], modes[1]);
  const modern = modes[0];
  const interval = modern ? 8000 : 4000;
  await wait(500); // Drain join notifications before measuring an idle lobby.
  const startedAt = new Date();
  measuring = true;
  for (let i = 0; i < 40 / (interval / 1000); i++) {
    await wait(interval);
    players.forEach(({ socket }, i) => {
      assert.equal(socket.readyState, WebSocket.OPEN);
      socket.send(modern ? 'ping' : 'hb');
      counts[i].sent++;
    });
  }
  await wait(1000);
  measuring = false;
  if (modern) {
    assert.ok(
      counts.every((c) => c.pong === c.sent && c.presenceUpdates === 0 && c.otherFrames === 0),
      JSON.stringify(counts),
    );
  } else {
    assert.ok(
      counts.every((c) => c.presenceUpdates > 0),
      JSON.stringify(counts),
    );
  }
  const finishedAt = new Date();
  // Transfer to the guest for cleanup on both versions.
  await request(path, 'PATCH', host, { host: guest.id, ['p/' + host.id]: null });
  await request(path, 'DELETE', guest);
  created = false;
  console.log(
    JSON.stringify(
      {
        versionId: health.versionId,
        startedAt,
        finishedAt,
        mode: modern ? 'auto-ping' : 'legacy-heartbeat',
        httpRequests: requests,
        webSocketConnections: 2,
        counts,
      },
      null,
      2,
    ),
  );
} finally {
  for (const player of players) player.socket?.close();
  if (created) {
    await request(path, 'PATCH', host, { host: guest.id, ['p/' + host.id]: null }).catch(() => {});
    await request(path, 'DELETE', guest).catch(() => {});
    await request(path, 'DELETE', host).catch(() => {});
  }
}
