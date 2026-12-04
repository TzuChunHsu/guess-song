import re
"""Preview links looked up in advance (previews.json) and the 1985 default year range.

    python3 tests/run_previews.py index.html src/bank.txt

A  with saved links, a game needs no search at all (Apple and Deezer are never asked)
B  a saved link that won't play on this device: the song is looked up live instead
C  the error message shows the lookup numbers (for a screenshot)
D  years: 1985 – now for a new player; an old 「全部」 moves to 1985 once; a chosen range stays
"""
import json, re, sys, os, urllib.parse
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
results = []
def check(name, cond, info=""):
    results.append((name, bool(cond), info)); print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))

calls = {"it": 0, "dz": 0}
def count_apple(r): calls["it"] += 1; apple(r)
def count_deezer(r): calls["dz"] += 1; deezer(r)
def empty(r):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(r.request.url).query)
    calls["it" if "itunes" in r.request.url else "dz"] += 1
    r.fulfill(status=200, content_type="text/javascript", body=f"{q['callback'][0]}({{\"results\": [], \"data\": []}});")

def page(b, live, saved=None, settings=None):
    c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    c.route("https://itunes.apple.com/**", count_apple if live else empty)
    c.route("https://api.deezer.com/**", count_deezer if live else empty)
    c.route(re.compile(r"https://(audio|dz)\.mock/.*"), media)
    c.route(re.compile(r"https://bad\.mock/.*"), lambda r: r.fulfill(status=404, body=""))
    c.route(re.compile(r"https://fonts\..*"), lambda r: r.abort())
    pg = c.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(GAME.as_uri() + "?debug"); pg.wait_for_selector("#home.active")
    if settings is not None:
        pg.evaluate("s => localStorage.setItem('erg_settings', JSON.stringify(s))", settings)
        pg.reload(); pg.wait_for_selector("#home.active")
    if saved is not None:
        pg.evaluate("""host => { const p = {};
          __erg.BANK.filter(s => s.cat === 'zh').forEach(s => p[s.title + '|' + s.artist] = [`https://${host}/${s.id}-pre.m4a`, `Music1/v4/aa/${s.id}.jpg`, String(9000 + s.id)]);
          __erg.setPreviews({ v: 1, pre: { u: 'https://audio-ssl.itunes.apple.com/itunes-assets/', a: 'https://is1-ssl.mzstatic.com/image/thumb/' }, p }); }""", saved)
    return c, pg

def play(pg, rounds):
    pg.click("#btn-start"); pg.wait_for_selector("#game.active")
    got = []
    for r in range(rounds):
        pg.wait_for_function("document.querySelector('#status-text').textContent.startsWith('點唱片') || !document.querySelector('#modal').hidden", timeout=60000)
        if not pg.locator("#modal").is_hidden(): return got, pg.inner_text("#modal")
        pg.tap("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)
        got.append(pg.evaluate("({ t: __erg.R.song.title, pre: !!__erg.R.info.pre, u: __erg.R.info.u, link: __erg.R.info.link, art: __erg.R.info.art })"))
        pg.locator("#options .opt").first.tap(); pg.wait_for_selector("#btn-next:not([hidden])")
        if r < rounds - 1: pg.click("#btn-next")
    return got, ""

ZH = {"mode": "classic", "by": "lang", "cats": ["zh"], "more": True}
def saved(host):
    return host                     # built in the page from the game's own song list (see page())

with sync_playwright() as p:
    b = p.chromium.launch()

    # A: saved links only — the search services aren't even asked
    for k in calls: calls[k] = 0
    c, pg = page(b, live=False, saved="audio.mock", settings=ZH)
    got, modal = play(pg, 4)
    check("A: plays from saved links", len(got) == 4 and not modal and all(g["pre"] for g in got), (len(got), modal[:60]))
    check("A: no search at all", calls == {"it": 0, "dz": 0}, calls)
    check("A: Apple Music link and cover rebuilt from the short form", all(re.fullmatch(r"https://music\.apple\.com/tw/song/\d+", g["link"]) and g["art"].startswith("https://is1-ssl.mzstatic.com/image/thumb/Music1/v4/aa/") and g["art"].endswith(".jpg/600x600bb.jpg") for g in got), got if got else "")
    c.close()

    # B: every saved link is broken here: live search takes over, nothing is marked unplayable
    for k in calls: calls[k] = 0
    c, pg = page(b, live=True, saved="bad.mock", settings=ZH)
    got, modal = play(pg, 3)
    check("B: a saved link that won't play falls back to a live search", len(got) == 3 and not modal and not any(g["pre"] for g in got) and calls["it"] >= 3, (got[:1], modal[:60], calls))
    dead = pg.evaluate("Object.keys(JSON.parse(localStorage.getItem('erg_deadSongs') || '{}')).length")
    check("B: the songs aren't marked unplayable", dead == 0, dead)
    c.close()

    # C: nothing anywhere: the message carries the lookup numbers
    c, pg = page(b, live=False, settings=dict(ZH, by="singer", singers=["李聖傑"]))
    pg.evaluate("""() => { const c = {}; __erg.BANK.filter(s => s.artist === '李聖傑').forEach(s => c[s.title + '|' + s.artist] = { miss: true, v: 2, ts: Date.now() }); localStorage.setItem('erg_cache4', JSON.stringify(c)); }""")
    pg.reload(); pg.wait_for_selector("#home.active")
    got, modal = play(pg, 1)
    check("C: 題庫不夠 shows the lookup numbers", "題庫不夠" in modal and "查歌：預存" in modal and "Apple" in modal, modal[:120])
    c.close()

    # D: the year range
    c, pg = page(b, live=False)
    yr = pg.evaluate("[__erg.settings.y0, __erg.settings.y1]")
    maxy = max(x["year"] for x in bank)
    check("D: a new player starts at 1985 – now", yr == [1985, maxy], yr)
    check("D: a new player starts with 華語 + 台語", pg.evaluate("__erg.settings.cats") == ["zh", "tw"], pg.evaluate("__erg.settings.cats"))
    pg.evaluate("s => localStorage.setItem('erg_settings', JSON.stringify(s))", {"cats": ["zh", "tw", "yue", "en", "kr", "jp", "ot"]})
    pg.reload(); pg.wait_for_selector("#home.active")
    check("D: the old default (every language) moves to 華語 + 台語 once", pg.evaluate("__erg.settings.cats") == ["zh", "tw"], pg.evaluate("__erg.settings.cats"))
    pg.evaluate("s => localStorage.setItem('erg_settings', JSON.stringify(s))", {"cats": ["zh", "tw", "yue", "en", "kr", "jp", "ot"], "catsDef": 1})
    pg.reload(); pg.wait_for_selector("#home.active")
    check("D: every language chosen after the change stays", len(pg.evaluate("__erg.settings.cats")) == 7, pg.evaluate("__erg.settings.cats"))
    check("D: there's a 1985 至今 preset, lit by default", "1985 至今" in (pg.text_content("#yr-presets") or "") and pg.evaluate("document.querySelector('#yr-presets button.on')?.textContent") == "1985 至今")
    for saved_s, want, name in [({"y0": min(x["year"] for x in bank), "y1": maxy, "ySeen": [min(x["year"] for x in bank), maxy]}, 1985, "an old 「全部」 moves to 1985 once"),
                                ({"y0": 1990, "y1": 2005}, 1990, "a chosen range stays"),
                                ({"y0": min(x["year"] for x in bank), "y1": maxy, "yDef": 1985}, min(x["year"] for x in bank), "「全部」 chosen after the change stays")]:
        pg.evaluate("s => localStorage.setItem('erg_settings', JSON.stringify(s))", saved_s)
        pg.reload(); pg.wait_for_selector("#home.active")
        check("D: " + name, pg.evaluate("__erg.settings.y0") == want, pg.evaluate("[__erg.settings.y0, __erg.settings.y1]"))
    c.close()
    b.close()

fails = [r for r in results if not r[1]]
print(f"\n{len(results) - len(fails)}/{len(results)} checks passed")
for f in fails: print("FAILED:", f[0], f[2])
print("page errors:", errors or "none")
