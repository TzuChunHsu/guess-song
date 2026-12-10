const $ = (s) => document.querySelector(s);
const rows = [...document.querySelectorAll('li')];
const local = ['127.0.0.1', 'localhost'].includes(location.hostname);
const pages = location.hostname === 'cloudflare-preview.songla.pages.dev';
$('#url').value = pages
  ? ''
  : local && location.port !== '8787'
    ? 'http://127.0.0.1:8787'
    : location.origin;
const random = () => crypto.randomUUID().replaceAll('-', '');
const player = () => ({ id: 'u' + random().slice(0, 10), token: random() });
const check = (ok) => {
  if (!ok) throw Error('回傳資料不符預期');
};
function status(i, text, cls = '') {
  rows[i].className = cls;
  rows[i].querySelector('b').textContent = text;
}
$('form').onsubmit = async (e) => {
  e.preventDefault();
  const base = $('#url').value.trim().replace(/\/+$/, '');
  $('#game').hidden = true;
  $('#error').textContent = '';
  rows.forEach((_, i) => status(i, '待測試'));
  if (
    !/^https:\/\/guess-song-(cf-preview|production|event)\.[a-z0-9-]+\.workers\.dev$/.test(base) &&
    !(local && /^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(base))
  ) {
    $('#error').textContent = '請貼上 guess-song-cf-preview、guess-song-production 或 guess-song-event 的 workers.dev 網址。';
    return;
  }
  $('button').disabled = true;
  const a = player(),
    b = player(),
    sockets = [];
  const code = Array.from(crypto.getRandomValues(new Uint8Array(4)), (x) =>
    String.fromCharCode(65 + (x % 26)),
  ).join('');
  const room = '/probe/rooms/' + code;
  let i = 0,
    owner;
  async function request(path, method = 'GET', p, data) {
    const r = await fetch(base + path, {
      method,
      signal: AbortSignal.timeout(9000),
      headers: p ? { 'X-Player': p.id, 'X-Session': p.token } : {},
      body: JSON.stringify(data),
    });
    if (!r.ok) throw Error('HTTP ' + r.status);
    return r.json();
  }
  function connect(p) {
    const ws = new WebSocket(base.replace(/^http/, 'ws') + room + '/ws?presence=1', [
      'songla',
      p.id,
      p.token,
    ]);
    sockets.push(ws);
    return ws;
  }
  function receive(ws, valid) {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(Error('WebSocket 逾時')), 9000);
      ws.onmessage = (e) => {
        const message = e.data === 'pong' ? 'pong' : JSON.parse(e.data);
        if (!valid(message)) return;
        clearTimeout(timer);
        resolve(message);
      };
      ws.onerror = () => {
        clearTimeout(timer);
        reject(Error('WebSocket 連線失敗'));
      };
    });
  }
  async function step(fn) {
    status(i, '測試中…');
    const start = performance.now();
    await fn();
    status(i++, '通過 · ' + Math.round(performance.now() - start) + ' ms', 'ok');
  }
  try {
    await step(async () => check(/^guess-song-(cf-preview|production|event)$/.test((await request('/health')).service)));
    await step(async () => {
      const result = await request(room, 'PUT', a, {
        v: 2,
        bv: 'probe',
        host: a.id,
        st: 'lobby',
        ts: 0,
        cfg: { r: 5 },
        p: { [a.id]: { n: 'A', j: 0, hb: 0, s: 0, c: 0 } },
      });
      owner = a;
      check(result.host === a.id);
      await request(room + '/p/' + b.id, 'PATCH', b, { n: 'B' });
    });
    let first, second;
    await step(async () => {
      first = connect(a);
      second = connect(b);
      const peers = [first, second];
      const rooms = await Promise.all(peers.map((ws) => receive(ws, (x) => x.room?.p[b.id]?.n === 'B')));
      await Promise.all(
        peers.map((ws, i) => {
          if (!Array.isArray(rooms[i].room.online)) return;
          const pong = receive(ws, (x) => x === 'pong');
          ws.send('ping');
          return pong;
        }),
      );
      await Promise.all([
        ...[first, second].map((ws) => receive(ws, (x) => x.patch?.['cfg/r'] === 7)),
        request(room, 'PATCH', a, { 'cfg/r': 7 }),
      ]);
    });
    await step(async () => {
      second.close();
      const again = connect(b);
      await receive(again, (x) => x.room?.cfg.r === 7);
      await Promise.all([
        receive(again, (x) => x.patch?.host === b.id),
        request(room, 'PATCH', a, { host: b.id, ['p/' + a.id]: null }),
      ]);
      owner = b;
      await request(room, 'DELETE', b);
      owner = null;
    });
    await step(async () => {
      const day = new Date(Date.now() + 28800000).toISOString().slice(0, 10).replaceAll('-', '');
      const id = 'd' + random().slice(0, 12),
        path = '/probe/daily/' + day + '?id=' + id;
      const send = () => request(path, 'PUT', null, { n: '測試', s: 100, c: 1, k: 1001, ts: 0 });
      check((await send()) === 'ok');
      check((await send()) === 'dup');
      const board = await request(path);
      check((board.me || board.list.find((x) => x.id === id))?.s === 100);
    });
    const game = new URL(
      local ? 'http://127.0.0.1:8888/' : 'https://cloudflare-preview.songla.pages.dev/',
    );
    game.searchParams.set('cf', base);
    $('#game').href = game.href;
    $('#game').hidden = false;
  } catch (err) {
    status(i, '失敗', 'bad');
    $('#error').textContent = err.message + '。請確認 Worker 已部署、網址正確，並允許此測試頁來源。';
  } finally {
    sockets.forEach((s) => s.close());
    if (owner) await request(room, 'DELETE', owner).catch(() => {});
    $('button').disabled = false;
  }
};
