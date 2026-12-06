"""Play as a friend in Taiwan whose phone can't use the song-search services.

    python3 tests/run_taiwan.py index.html src/bank.txt [OLD_DIR]

The page is served over HTTP (so previews.json loads for real) to an iPhone-sized Chromium set to
zh-TW, Asia/Taipei and a Taipei location. The network is the failing one reported from Taiwan:
  - Apple's search answers 403 to everything (rate limit on a shared mobile-network address), or never answers
  - Deezer's search finds nothing
  - Apple's preview CDN plays (served here by a local stand-in: this sandbox can't reach Apple)
OLD_DIR (optional): a folder with an older index.html, to show the bug before the fix.
"""
import json, re, sys, os, time, threading, functools, http.server, pathlib, urllib.parse
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
results = []
def check(name, cond, info=""):
    results.append((name, bool(cond), info)); print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)

def serve(folder):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    h = functools.partial(Quiet, directory=str(folder))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}/"

NEW = serve(GAME.parent)
OLD = serve(pathlib.Path(sys.argv[3])) if len(sys.argv) > 3 else None
net = {"search": 0, "audio": 0}

def taiwan(b, p, apple_mode="403"):
    dev = dict(p.devices["iPhone 13"])
    dev.pop("default_browser_type", None)
    c = b.new_context(**dev, locale="zh-TW", timezone_id="Asia/Taipei", geolocation={"latitude": 25.033, "longitude": 121.565},
                      extra_http_headers={"Accept-Language": "zh-TW,zh;q=0.9"})
    def apple_search(r):
        net["search"] += 1
        if apple_mode == "403": return r.fulfill(status=403, body="")
        # "hang": never answers (the page gives up after its own timeout)
    def deezer_search(r):
        net["search"] += 1
        q = urllib.parse.parse_qs(urllib.parse.urlparse(r.request.url).query)
        r.fulfill(status=200, content_type="text/javascript", body=f"{q['callback'][0]}({{\"data\":[],\"total\":0}});")
    def apple_audio(r):
        net["audio"] += 1
        r.fulfill(status=200, content_type="audio/mp4", body=tone, headers={"Accept-Ranges": "bytes", "Access-Control-Allow-Origin": "*"})
    c.route("https://itunes.apple.com/**", apple_search)
    c.route("https://api.deezer.com/**", deezer_search)
    c.route("https://audio-ssl.itunes.apple.com/**", apple_audio)
    c.route(re.compile(r"https://(is\d-ssl\.mzstatic\.com|fonts\.).*"), lambda r: r.abort())
    pg = c.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    return c, pg

def start(pg, base, settings=None, daily=False):
    pg.goto(base + "?debug" + ("&daily" if daily else "")); pg.wait_for_selector("#home.active")
    if settings:
        pg.evaluate("s => localStorage.setItem('erg_settings', JSON.stringify(Object.assign(JSON.parse(localStorage.getItem('erg_settings') || '{}'), s)))", settings)
        pg.reload(); pg.wait_for_selector("#home.active")
        if settings.get("mode"): pg.click(f'.mode[data-mode="{settings["mode"]}"]')     # every visit opens on 經典十題
    pg.click("#btn-start"); pg.wait_for_selector("#game.active")

def play(pg, rounds, limit=40):
    """Answer `rounds` songs; returns (seconds waited for each song, titles, message if it stopped)."""
    waits, titles = [], []
    for r in range(rounds):
        t0 = time.time()
        try:
            pg.wait_for_function("document.querySelector('#status-text').textContent.startsWith('點唱片') || document.querySelector('#result.active') || !document.querySelector('#modal').hidden", timeout=limit * 1000)
        except Exception:
            return waits, titles, "still: " + pg.inner_text("#status-text")
        if not pg.locator("#modal").is_hidden(): return waits, titles, pg.inner_text("#modal")
        if pg.locator("#result.active").count(): return waits, titles, "result"
        waits.append(round(time.time() - t0, 1))
        pg.tap("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)
        titles.append(pg.evaluate("__erg.R.song.title + ' · ' + __erg.R.song.artist"))
        if pg.evaluate("__erg.G.typing"):
            pg.fill("#type-in", pg.evaluate("__erg.R.song.title")); pg.press("#type-in", "Enter")
        else:
            texts = pg.locator("#options .opt .t").all_inner_texts()            # answer right (survival ends after 3 misses)
            want = pg.evaluate("__erg.R.song.title")
            pg.locator("#options .opt").nth(texts.index(want) if want in texts else 0).tap()
        pg.wait_for_selector("#btn-next:not([hidden])")
        pg.click("#btn-next")
    return waits, titles, ""

with sync_playwright() as p:
    b = p.chromium.launch()
    saved = len(json.loads((GAME.parent / "previews.json").read_text(encoding="utf-8"))["p"])
    print(f"previews.json: {saved} songs", flush=True)

    if OLD:   # the bug, before the fix
        c, pg = taiwan(b, p)
        start(pg, OLD)
        t0 = time.time()
        waits, titles, stop = play(pg, 1, limit=90)
        check("before the fix: no song ever plays — 找歌中 for a long time, then nothing found (the reported bug)", not titles and (stop.startswith("still: 找歌中") or "題庫不夠" in stop), f"{time.time() - t0:.0f} s, then: " + stop[:40].replace(chr(10), " "))
        c.close()

    c, pg = taiwan(b, p)
    pg.goto(NEW + "?debug"); pg.wait_for_selector("#home.active")
    env = pg.evaluate("({ tz: Intl.DateTimeFormat().resolvedOptions().timeZone, lang: navigator.language, ua: /iPhone/.test(navigator.userAgent), y: [__erg.settings.y0, __erg.settings.y1], cats: __erg.settings.cats })")
    check("player: iPhone, zh-TW, Asia/Taipei; defaults 華語＋台語, 1985 – now", env["tz"] == "Asia/Taipei" and env["lang"] == "zh-TW" and env["ua"] and env["y"][0] == 1985 and env["cats"] == ["zh", "tw"], env)
    c.close()

    cases = [
        ("classic, a new player's default game (華語＋台語)", None, 10, "403"),
        ("classic, every language", {"cats": ["zh", "tw", "yue", "en", "kr", "jp", "ot"]}, 6, "403"),
        ("classic while Apple never answers", None, 4, "hang"),
        ("one singer: 李聖傑", {"by": "singer", "singers": ["李聖傑"]}, 6, "403"),
        ("theme: 日本動畫 + K-pop 女團", {"by": "theme", "themes": ["jp-anime", "kr-girl"]}, 4, "403"),
        ("typing answers, 華語", {"answer": "type", "cats": ["zh"]}, 3, "403"),
        ("survival", {"mode": "survival"}, 4, "403"),
    ]
    for name, s, n, mode in cases:
        net["search"] = net["audio"] = 0
        c, pg = taiwan(b, p, mode)
        start(pg, NEW, s)
        waits, titles, stop = play(pg, n)
        pre = pg.evaluate("__erg.R ? !!__erg.R.info.pre : null") if titles else None
        check(f"{name}: {n} songs play", len(titles) == n and not stop.startswith("still") and "題庫不夠" not in stop, (waits, stop[:80]))
        check(f"{name}: each song ready within 8 s", waits and max(waits) <= 8, waits)
        print("   songs:", " / ".join(titles[:6]), f"| searches tried {net['search']}, audio loads {net['audio']}", flush=True)
        c.close()

    # the daily challenge, on Taiwan's date
    c, pg = taiwan(b, p)
    start(pg, NEW, None, daily=True)
    n = pg.evaluate("__erg.G.rounds")
    waits, titles, stop = play(pg, n)
    check(f"daily challenge (Taiwan date {pg.evaluate('__erg.G.dateKey')}): all {n} songs play", len(titles) == n, (waits, stop[:60]))
    c.close()
    b.close()

fails = [r for r in results if not r[1]]
print(f"\n{len(results) - len(fails)}/{len(results)} checks passed")
for f in fails: print("FAILED:", f[0], f[2])
print("page errors:", errors or "none")
