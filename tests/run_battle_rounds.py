"""Online battle: a game runs for as many songs as the host chose.

    python3 tests/run_battle_rounds.py index.html src/bank.txt
Three things used to end a 20-song game early: a choice with fewer songs than that, players' phones
reporting songs they can't load (a full room uses songs up quickly), and the music files or searches
being out of reach for a while. If they stay out of reach the game ends, and every screen says why.
"""
import os
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_battle.py"), encoding="utf-8").read().split("with sync_playwright() as p:")[0])

DOWN = {"on": False}
def gate(fn):
    return lambda r: r.abort() if DOWN["on"] else fn(r)
def host(b):
    c, pg = player(b)
    c.route(re.compile(r"https://(audio|dz)\.mock/.*"), gate(media))
    c.route("https://itunes.apple.com/**", gate(apple)); c.route("https://api.deezer.com/**", gate(deezer))
    pg.click('.mode[data-mode="battle"]'); pg.fill("#mp-name", "房主"); pg.click("#btn-start")
    pg.wait_for_selector("#lb-players .pl", timeout=20000)
    pg.click('#lb-rounds button[data-r="20"]')
    return c, pg
# a singer (and years) with few songs: at least lo, at most hi
PICK = """([lo, hi]) => { for (const a of new Set(__erg.BANK.map(s => s.artists[0]))) for (let y = 1980; y < 2024; y++){
  const sel = __erg.cleanSel({ by: 'singer', cats: ['zh'], themes: [], singers: [a], ask: '' });
  if (!sel.singers.includes(a)) break;
  const n = __erg.poolSel(sel, y, 2100).length; if (n < lo) break; if (n <= hi) return [a, y, n]; } }"""
def singer(pg, lo, hi):
    name, y, n = pg.evaluate(PICK, [lo, hi])
    st = pg.evaluate("""([a, y]) => { const r = __erg.mp.room, cfg = Object.assign({}, r.cfg, { by: 'singer', singers: [a], y0: y, y1: 2100 }); r.cfg = cfg;
        return fetch(`/rooms/${__erg.mp.code}.json`, { method: 'PATCH', body: JSON.stringify({ cfg }) }).then(x => x.status) }""", [name, y])
    assert st == 200, st
    pg.wait_for_function(f"__erg.G && !__erg.G.dead && __erg.G.queue.length >= 2 && __erg.G.poolArr.length === {n}", timeout=90000)
    return name, n
# answers every song as soon as it plays, so a round takes a few seconds; keeps what was asked
AUTO = """() => { window.__asked = {}; setInterval(() => { const r = __erg.mp.room; if (!r || r.st !== 'play') return;
  const q = r.q && r.q['n' + r.cur]; if (q && r.at) __asked[r.cur] = q.s;
  if (r.at && __erg.srvNow() < r.at - 300) return;
  const o = document.querySelector('#options:not(.locked):not(.done) .opt'); if (o) o.click(); else if (__erg.R && __erg.R.mpStarted && !__erg.R.answered) document.querySelector('#record').click(); }, 200) }"""
def finish(pg, t=420):
    pg.wait_for_selector("#result.active", timeout=t * 1000)
    a = pg.evaluate("__asked"); return [a[k] for k in sorted(a, key=int)]

with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    only = os.environ.get("ONLY", "12345")
    if "1" in only:
        c, H = host(b); (name, n) = singer(H, 11, 14)
        H.evaluate(AUTO); H.click("#lb-start"); asked = finish(H)
        check(f"{n} songs to choose from ({name}), 20 asked for: 20 are played", len(asked) == 20, len(asked))
        check("…every song comes up before any comes back", len(set(asked)) >= 10 and len(set(asked[:len(set(asked))])) == len(set(asked)), asked)
        check("…and none comes back within the next few", all(asked[i] not in asked[max(0, i - 3):i] for i in range(len(asked))), asked)
        c.close()
    if "2" in only:
        c, H = host(b); (name, n) = singer(H, 25, 28)
        H.evaluate(AUTO)
        # 19 phones, each unable to load songs written ahead (three reports each are listened to)
        H.evaluate("""() => { let n = 0; setInterval(() => { const r = __erg.mp.room; if (!r || r.st !== 'play' || __erg.mp.patching) return;
          const k = +r.cur + 1, q = r.q && r.q['n' + k]; if (!q || n >= 57 || (r.bad && r.bad['n' + k])) return;
          const id = 'uv3phone' + String(n++ % 19).padStart(8, '0'); (r.bad = r.bad || {})['n' + k] = { [id]: String(q.s) }; }, 400) }""")
        H.click("#lb-start"); asked = finish(H)
        check(f"{n} songs, 19 phones reporting songs they can't load: 20 are played", len(asked) == 20, len(asked))
        c.close()
    if "3" in only:
        c, H = host(b)
        H.wait_for_function("__erg.G && __erg.G.queue.length >= 2", timeout=60000)
        H.evaluate(AUTO); H.click("#lb-start")
        H.wait_for_function("+__erg.mp.room.cur >= 1 && __erg.mp.room.at", timeout=60000)
        DOWN["on"] = True
        H.wait_for_function("(() => { const r = __erg.mp.room; return !(r.q && r.q['n' + r.cur]) })()", timeout=120000)
        H.wait_for_timeout(15000)                  # everyone waits for a song for 15 s
        still = state(H); DOWN["on"] = False
        check("no song for 15 s: the game waits", still == "play", still)
        asked = finish(H)
        check("…and still plays all 20", len(asked) == 20, len(asked))
        check("…with nothing about an early end", H.locator("#res-early").is_hidden())
        c.close()
    if "4" in only:
        c, H = host(b); cg, B = player(b, URL + f"&room={H.inner_text('#lb-code').strip()}")
        B.fill("#invite-name", "客人"); B.click("#invite-join"); B.wait_for_selector("#lb-players .pl", timeout=20000)
        H.wait_for_function("__erg.G && __erg.G.queue.length >= 2", timeout=60000)
        H.evaluate(AUTO); B.evaluate(AUTO); H.click("#lb-start")
        H.wait_for_function("+__erg.mp.room.cur >= 1 && __erg.mp.room.at", timeout=60000)
        DOWN["on"] = True
        H.wait_for_function("(() => { const r = __erg.mp.room; return !(r.q && r.q['n' + r.cur]) })()", timeout=120000)
        t0 = time.time(); H.wait_for_selector("#result.active", timeout=90000); took = time.time() - t0
        B.wait_for_selector("#result.active", timeout=15000); DOWN["on"] = False
        check("the music never comes back: the game ends after about 30 s", 27 <= took <= 45, round(took))
        h, g = H.inner_text("#res-early"), B.inner_text("#res-early")
        check("the host sees why", "／20 首" in h and "你的裝置載不到歌" in h, h)
        check("…and so does everyone else", "／20 首" in g and "房主的裝置載不到歌" in g, g)
        if os.environ.get("SHOT"): B.screenshot(path=os.environ["SHOT"])
        c.close(); cg.close()
    if "5" in only:
        # songs swapped away come back before anything repeats, and stay even if they are reported again
        c, H = host(b); name, n = singer(H, 11, 14)
        r = H.evaluate("""() => { const g = __erg.G, pool = g.poolArr, out = pool.slice(0, 3); g.dead = false;
          const t = { mode: 'battle', poolArr: pool, history: [], played: new Set(pool.map(s => s.id)), failed: new Set(out.map(s => s.id)), bag: [] };
          out.forEach(s => __erg.benchSong(t, s));
          __erg.refillBattle(t); const first = t.bag.map(s => s.id); t.bag.forEach(s => t.played.add(s.id)); t.bag = [];
          out.forEach(s => __erg.benchSong(t, s)); const again = t.benched.size;
          __erg.refillBattle(t); return { out: out.map(s => s.id), first, again, then: t.bag.length } }""")
        check("swapped songs come back first", sorted(r["first"]) == sorted(r["out"]), r)
        check("…only once, then songs repeat", r["again"] == 0 and r["then"] > 0, r)
        c.close()
    check("page errors: none", not errors, errors[:3])
    b.close()
print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
