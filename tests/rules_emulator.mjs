// database.rules.json on Firebase's own database emulator: every write and read the game makes must
// pass, and the abuse the rules are there to stop must be refused.
//   firebase emulators:exec --only database --project demo-guess-song "node tests/rules_emulator.mjs"
// (run by .github/workflows/rules.yml; needs Java and firebase-tools)
import { readFileSync } from 'node:fs';

const HOST = 'http://' + (process.env.FIREBASE_DATABASE_EMULATOR_HOST || '127.0.0.1:9000');
const NS = 'demo-guess-song-default-rtdb';
const TS = { '.sv': 'timestamp' };
let pass = 0, fail = 0;

async function req(method, path, body, query = {}, owner = false){
  const q = new URLSearchParams(Object.assign({ ns: NS }, Object.fromEntries(Object.entries(query).map(([k, v]) => [k, k === 'print' ? v : JSON.stringify(v)]))));
  const r = await fetch(`${HOST}/${path}.json?${q}`, {
    method, headers: owner ? { Authorization: 'Bearer owner' } : {},
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  const t = await r.text();
  return { status: r.status, body: t ? JSON.parse(t) : null };
}
async function expect(name, want, p){
  const { status, body } = await p;
  const ok = want === 'ok' ? status === 200 : want === 'silent' ? status === 204 && body === null : status === 401 || status === 403;
  ok ? pass++ : fail++;
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${ok ? '' : `  [got ${status}, wanted ${want}: ${JSON.stringify(body).slice(0, 200)}]`}`);
}
const get = (p, q) => req('GET', p, undefined, q);
const put = (p, v) => req('PUT', p, v);
const patch = (p, v) => req('PATCH', p, v);
const del = p => req('DELETE', p);

// load the rules into the emulator's database (as the owner)
const rules = readFileSync(new URL('../database.rules.json', import.meta.url), 'utf8');
const lr = await fetch(`${HOST}/.settings/rules.json?ns=${NS}`, { method: 'PUT', headers: { Authorization: 'Bearer owner' }, body: rules });
if (!lr.ok){ console.log('could not load the rules:', lr.status, await lr.text()); process.exit(1); }
await expect('rules are in force (the root is closed)', 'no', put('x', 1));

// ---- a battle, write by write, as the game does it ----
const A = 'uv3aaaaaaaaaaaa', B = 'uv3bbbbbbbbbbbb', C = 'uccccccccc';
const cfg = { by: 'lang', cats: ['zh', 'tw'], themes: ['zh-idol'], singers: ['周杰倫', 'Taylor Swift'], y0: 1985, y1: 2026, diff: 'normal', n: 6, t: 20, clip: 'random', r: 10, m: 'online', ans: 'choice', hp: 1 };
await expect('create a room', 'ok', put('rooms/AB2C', { v: 2, bv: 'k3j9x1', host: A, ts: TS, st: 'lobby', cfg, nm: '測試歌房', p: { [A]: { n: '阿明', j: TS, hb: TS, s: 0, c: 0 } } }));
await expect('read the room', 'ok', get('rooms/AB2C'));
await expect('check the rules reach rooms (rooms/ZZZZ)', 'ok', get('rooms/ZZZZ'));
await expect('join', 'ok', patch(`rooms/AB2C/p/${B}`, { n: '小美', j: TS, hb: TS, s: 0, c: 0 }));
await expect('join again (already in)', 'ok', patch(`rooms/AB2C/p/${B}`, { n: '小美', hb: TS }));
await expect('third player', 'ok', patch(`rooms/AB2C/p/${C}`, { n: '阿明2', j: TS, hb: TS, s: 0, c: 0 }));
{
  const url = `${HOST}/rooms/AB2C/p.json?ns=${NS}`;
  const read = await fetch(url, { headers: { 'X-Firebase-ETag': 'true' } });
  const etag = read.headers.get('ETag');
  const players = await read.json();
  const join = (id) => fetch(url, { method: 'PUT', headers: { 'If-Match': etag },
    body: JSON.stringify({ ...players, [id]: { n: '來賓', j: TS, hb: TS, s: 0, c: 0 } }) });
  const bids = ['uv3dddddddddddd', 'uv3eeeeeeeeeeee'];
  const writes = await Promise.all(bids.map(join));
  const winning = await writes.find(r => r.status === 200)?.json();
  const added = bids.find(id => winning?.[id]);
  const ok = !!etag && writes.map(r => r.status).sort().join(',') === '200,412' && typeof winning?.[added]?.hb === 'number';
  ok ? pass++ : fail++;
  console.log(`${ok ? 'PASS' : 'FAIL'} concurrent roster updates allow one write and retain the join timestamp`);
  if (added) await del(`rooms/AB2C/p/${added}`);
}
{
  const { status, body } = await patch(`rooms/AB2C/p/${A}`, { hb: TS });
  const ok = status === 200 && typeof body?.hb === 'number' && !('n' in body);
  ok ? pass++ : fail++;
  console.log(`${ok ? 'PASS' : 'FAIL'} heartbeat returns a server timestamp and no nickname`);
}
await expect('host changes settings with an empty response', 'silent', req('PATCH', 'rooms/AB2C', { cfg: Object.assign({}, cfg, { by: 'singer', singers: ['周杰倫'] }) }, { print: 'silent' }));
await expect('host changes the song count', 'ok', patch('rooms/AB2C', { 'cfg/r': 15 }));
await expect('TV mode settings', 'ok', patch('rooms/AB2C', { cfg: Object.assign({}, cfg, { m: 'tv', ans: 'type', hp: 0 }) }));
await expect('start a game (and drop a player who left)', 'ok', patch('rooms/AB2C', { st: 'play', cur: 0, at: null, q: null, a: null, bad: null, ext: null, gk: 'mabc123xyz9', ts: TS, [`p/${A}/s`]: 0, [`p/${A}/c`]: 0, [`p/${B}/s`]: 0, [`p/${B}/c`]: 0, [`p/${C}`]: null }));
const u = 'https://audio-ssl.itunes.apple.com/itunes-assets/AudioPreview211/v4/d0/c9/f6/d0c9f679-5af6-a0d3-ea72-ca97144aec33/mzaf_3810195087857353563.plus.aac.p.m4a';
const art = 'https://is1-ssl.mzstatic.com/image/thumb/Music112/v4/a1/e2/48/a1e248b2-fa77-1537-3702-642ba4fa3d48/06UMGIM43948.rgb.jpg/600x600bb.jpg';
const q = (n, extra = {}) => Object.assign({ s: 1234, u, st: 31.5, o: [...Array(n).keys()].map(i => 1234 + i),
  op: [...Array(n).keys()].map(i => [1234 + i, '一首歌的名字 (feat. Someone)', '某某歌手、另一位', i ? 2008 : 0]), src: 'Apple Music', art, th: art, lk: 'https://music.apple.com/tw/album/x/1440784715?i=1440784720', alt: [u, u] }, extra);
await expect('a question with 9 choices and an empty response', 'silent', req('PUT', 'rooms/AB2C/q/n0', q(9), { print: 'silent' }));
await expect('a chorus question', 'ok', put('rooms/AB2C/q/n1', q(6, { ch: 1, ce: 47.25 })));
await expect('a question from an older page (no op)', 'ok', put('rooms/AB2C/q/n2', { s: 99, u, st: 0, o: [99, 100, 101, 102] }));
await expect('start the song', 'ok', patch('rooms/AB2C', { at: Date.now() + 3000 }));
await expect('an answer with a heartbeat and an empty response', 'silent', req('PATCH', 'rooms/AB2C', { [`a/n0/${A}`]: { k: 1234, t: 3.42, p: 810 }, [`p/${A}/s`]: 810, [`p/${A}/c`]: 1, [`p/${A}/tt`]: 3.42, [`p/${A}/hb`]: TS }, { print: 'silent' }));
await expect('a typed wrong answer', 'ok', patch('rooms/AB2C', { [`a/n0/${B}`]: { k: 1235, t: 5.1, p: -200, g: '猜錯的歌名' }, [`p/${B}/s`]: 0, [`p/${B}/c`]: 0, [`p/${B}/tt`]: 0 }));
await expect('time up / can\'t play', 'ok', patch('rooms/AB2C', { [`a/n1/${B}`]: { k: -2, t: 0, p: 0 } }));
// a page that can't get the live stream polls the room in parts (src/battle.js mpPollRoom): the database must
// answer these reads, and order the room's keys the way the poll counts on (questions and answers left out)
{
  const mid = await get('rooms/AB2C', { orderBy: '$key', startAt: 'at', endAt: 'p' });
  const end = await get('rooms/AB2C', { orderBy: '$key', startAt: 'r' });
  const keys = await get('rooms/AB2C/q', { shallow: true });
  const ans = await get('rooms/AB2C/a/n0');
  const one = await get('rooms/AB2C/q/n0');
  const m = mid.body || {}, e = end.body || {};
  const ok = [mid, end, keys, ans, one].every(r => r.status === 200) && m.p && m.cfg && m.host && m.gk && 'cur' in m && m.at
    && !('q' in m) && !('a' in m) && !('st' in m) && e.st === 'play' && e.v === 2 && !('q' in e) && Object.keys(e).every(k => ['st', 'ts', 'v'].includes(k))
    && keys.body && keys.body.n0 === true && keys.body.n1 === true && ans.body && ans.body[A] && one.body && one.body.s;
  ok ? pass++ : fail++;
  console.log(`${ok ? 'PASS' : 'FAIL'} polling reads the room in parts${ok ? '' : `  [${JSON.stringify({ mid: [mid.status, Object.keys(m)], end: [end.status, e], keys: [keys.status, keys.body] }).slice(0, 300)}]`}`);
}
await expect('a preview that won\'t play', 'ok', patch('rooms/AB2C', { [`bad/n1/${B}`]: '1234' }));
await expect('the host swaps it', 'ok', patch('rooms/AB2C', { 'q/n1': null, [`bad/n1/${B}`]: null }));
await expect('TV: listen longer', 'ok', patch('rooms/AB2C', { 'ext/n0/e1': TS }));
await expect('next song', 'ok', patch('rooms/AB2C', { cur: 1, at: null }));
await expect('host drops out, the next player takes over', 'ok', patch('rooms/AB2C', { host: B }));
await expect('game over', 'ok', patch('rooms/AB2C', { st: 'end' }));
await expect('play again', 'ok', patch('rooms/AB2C', { st: 'lobby', cur: 0, at: null, q: null, a: null, bad: null, ext: null }));
await expect('a player leaves', 'ok', patch('rooms/AB2C', { [`p/${A}`]: null, host: B }));
await expect('the last player closes the room', 'ok', del('rooms/AB2C'));

// ---- what the room rules stop ----
await put('rooms/XY3Z', { v: 2, bv: 'x', host: A, ts: TS, st: 'lobby', cfg, p: { [A]: { n: 'a', j: TS, hb: TS, s: 0, c: 0 } } });
await expect('listing every room', 'no', get('rooms'));
await expect('a room code that isn\'t one', 'no', put('rooms/abcd', { v: 2 }));
await expect('something else stored in a room', 'no', patch('rooms/XY3Z', { junk: 'x' }));
await expect('a huge blob in a room', 'no', patch('rooms/XY3Z', { nm: 'x'.repeat(100000) }));
await expect('a huge preview link', 'no', put('rooms/XY3Z/q/n0', q(4, { u: 'x'.repeat(5000) })));
await expect('extra fields in a question', 'no', put('rooms/XY3Z/q/n0', q(4, { junk: 'x' })));
await expect('more than 10 choices', 'no', put('rooms/XY3Z/q/n0', q(4, { o: [...Array(30).keys()] })));
await expect('extra fields on a player', 'no', patch(`rooms/XY3Z/p/${A}`, { junk: 'x' }));
await expect('a strange state', 'no', patch('rooms/XY3Z', { st: 'hacked' }));
await expect('a player id that isn\'t one', 'no', patch('rooms/XY3Z', { 'p/hacker': { n: 'x' } }));

// ---- the daily board ----
const day = '20261208', N = `dailyN/${day}`;
const entry = (s, c, extra = {}) => Object.assign({ n: '阿明', s, c, g: '🟩🟩🟥🟩🟨', k: s * 10 + c, ts: TS }, extra);
await expect('post a score (entry and count in one write)', 'ok', patch('', { [`daily/${day}/dabcdefgh01`]: entry(3200, 4), [N]: 1 }));
await expect('a second player', 'ok', patch('', { [`daily/${day}/dabcdefgh02`]: entry(4100, 5, { n: '小美' }), [N]: 2 }));
await expect('the same device again', 'no', patch('', { [`daily/${day}/dabcdefgh01`]: entry(9999, 5), [N]: 3 }));
await expect('a stale count (someone posted meanwhile)', 'no', patch('', { [`daily/${day}/dabcdefgh03`]: entry(100, 1), [N]: 2 }));
await expect('a count raised by two', 'no', put(N, 4));
await expect('the count wiped', 'no', del(N));
await expect('a sort key that doesn\'t match the score', 'no', patch('', { [`daily/${day}/dabcdefgh04`]: entry(100, 1, { k: 999999 }), [N]: 3 }));
await expect('an impossible score', 'no', patch('', { [`daily/${day}/dabcdefgh05`]: entry(99999, 5), [N]: 3 }));
await expect('extra fields', 'no', patch('', { [`daily/${day}/dabcdefgh06`]: entry(100, 1, { junk: 'x'.repeat(1000) }), [N]: 3 }));
await expect('a long grid', 'no', patch('', { [`daily/${day}/dabcdefgh07`]: entry(100, 1, { g: '🟩'.repeat(100) }), [N]: 3 }));
await expect('the top 10', 'ok', get(`daily/${day}`, { orderBy: 'k', limitToLast: 10 }));
await expect('the places just above mine', 'ok', get(`daily/${day}`, { orderBy: 'k', startAt: 32005, limitToFirst: 100 }));
await expect('my own entry', 'ok', get(`daily/${day}/dabcdefgh01`));
await expect('the player count', 'ok', get(N));
await expect('the whole day at once', 'no', get(`daily/${day}`));
await expect('the whole board at once', 'no', get('daily'));
await expect('more than the top 10', 'no', get(`daily/${day}`, { orderBy: 'k', limitToLast: 11 }));
await expect('more than 100 above', 'no', get(`daily/${day}`, { orderBy: 'k', startAt: 0, limitToFirst: 101 }));
const top = await get(`daily/${day}`, { orderBy: 'k', limitToLast: 1 });
const ok1 = top.body && Object.keys(top.body).join() === 'dabcdefgh02';
ok1 ? pass++ : fail++; console.log(`${ok1 ? 'PASS' : 'FAIL'} the database sorts by score  [${JSON.stringify(top.body && Object.keys(top.body))}]`);

// ---- the board of older pages ----
await expect('an older page posts', 'ok', put(`board/${day}_dabcdefgh01`, { n: '阿明', s: 3200, c: 4, g: '🟩🟩🟥🟩🟨', ts: TS }));
await expect('...once', 'no', put(`board/${day}_dabcdefgh01`, { n: '阿明', s: 9999, c: 5, g: '', ts: TS }));
await expect('...and reads its day', 'ok', get('board', { orderBy: '$key', startAt: `${day}_`, endAt: `${day}_~` }));
await expect('the old board, whole', 'no', get('board'));
// (startAt '' is refused by the database itself as a bad query, before the rules: these are real queries the rules must refuse)
await expect('the old board, every day', 'no', get('board', { orderBy: '$key', startAt: '2', endAt: '2~' }));
await expect('the old board, a whole month', 'no', get('board', { orderBy: '$key', startAt: day.slice(0, 6), endAt: day.slice(0, 6) + '~' }));
await expect('the old board, a day-long prefix that spans days', 'no', get('board', { orderBy: '$key', startAt: day.slice(0, 7) + '0~', endAt: day.slice(0, 7) + '9~' }));
await expect('the old board, extra fields', 'no', put(`board/${day}_dabcdefgh09`, { n: 'x', s: 1, ts: TS, junk: 'x' }));

console.log(`\n${pass}/${pass + fail} checks passed`);
process.exit(fail ? 1 : 0);
