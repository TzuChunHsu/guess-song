"""「再玩一局」: the next game is made ready on the result screen.

    python3 tests/run_again.py index.html src/bank.txt

The song searches answer slowly here (2.5 s each), like a slow phone network.
A  a new game from the home screen takes a while for its first song (the slow search)
B  on the result screen the next game is already lined up; 「再玩一局」 starts it at once,
   with none of the songs just played
C  changing the settings before starting drops it (the new game uses the new settings)
D  no audio elements left held after several games; the daily challenge isn't prepared ahead
"""
import json, re, sys, os, time, urllib.parse
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
results = []
def check(name, cond, info=""):
    results.append((name, bool(cond), info)); print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)

class Slow:                                         # the same answers, 2.5 s later (the delay runs in the page)
    def __init__(self, r): self.r = r; self.request = r.request
    def fulfill(self, **k):
        k["body"] = "setTimeout(function(){ " + k["body"] + " }, 2500);"
        self.r.fulfill(**k)

def page(b):
    c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    c.route("https://itunes.apple.com/**", lambda r: apple(Slow(r)))
    c.route("https://api.deezer.com/**", lambda r: deezer(Slow(r)))
    c.route(re.compile(r"https://(audio|dz)\.mock/.*"), media)
    c.route(re.compile(r"https://fonts\..*"), lambda r: r.abort())
    pg = c.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(GAME.as_uri() + "?debug"); pg.wait_for_selector("#home.active")
    pg.evaluate("s => localStorage.setItem('erg_settings', JSON.stringify(s))", {"mode": "classic", "cats": ["zh"], "more": True})
    pg.reload(); pg.wait_for_selector("#home.active")
    return c, pg

def first_song_wait(pg):
    t0 = time.time()
    pg.wait_for_function("document.querySelector('#status-text').textContent.startsWith('點唱片')", timeout=60000)
    return round(time.time() - t0, 2)

def play_out(pg):
    titles = []
    while True:
        pg.wait_for_function("document.querySelector('#status-text').textContent.startsWith('點唱片') || document.querySelector('#result.active')", timeout=60000)
        if pg.locator("#result.active").count(): return titles
        pg.tap("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)
        titles.append(pg.evaluate("__erg.R.song.id"))
        pg.locator("#options .opt").first.tap(); pg.wait_for_selector("#btn-next:not([hidden])")
        pg.click("#btn-next")

with sync_playwright() as p:
    b = p.chromium.launch()
    c, pg = page(b)

    pg.click("#btn-start"); pg.wait_for_selector("#game.active")
    fresh = first_song_wait(pg)
    check("A: from the home screen the first song waits for the slow search", fresh >= 2.0, f"{fresh} s")
    played = play_out(pg)
    pg.wait_for_function("__erg.next() && __erg.next().queue.length >= 1", timeout=20000)
    ready = pg.evaluate("__erg.next().queue.map(q => q.song.id)")
    check("B: on the result screen the next game already has songs ready", len(ready) >= 1 and not set(ready) & set(played), (ready, len(played)))
    pg.click("#btn-again"); pg.wait_for_selector("#game.active")
    again = first_song_wait(pg)
    first = pg.evaluate("__erg.G.queue.length >= 0 && __erg.R.song.id")
    check("B: 「再玩一局」 starts at once", again < 1.0, f"{again} s (fresh start was {fresh} s)")
    check("B: it opens with a prepared song, none of the songs just played", first in ready and first not in played, (first, ready))
    played2 = play_out(pg)
    check("B: the whole second game has no song from the first", not set(played2) & set(played), len(set(played2) & set(played)))

    # C: settings changed on the home screen → the prepared game is dropped
    pg.wait_for_function("__erg.next() && __erg.next().queue.length >= 1", timeout=20000)
    held = pg.evaluate("__erg.next().queue.map(q => q.song.id)")
    pg.click("#btn-home"); pg.wait_for_selector("#home.active")
    pg.click('#chips-cat button[data-cat="en"]'); pg.click('#chips-cat button[data-cat="zh"]')   # 西洋 only
    pg.click("#btn-start"); pg.wait_for_selector("#game.active")
    first_song_wait(pg)
    s = pg.evaluate("({ id: __erg.R.song.id, cat: __erg.R.song.cat, next: !!__erg.next() })")
    check("C: changed settings → the prepared game isn't used", s["cat"] == "en" and s["id"] not in held and not s["next"], s)

    # D: nothing held: after a few games only the current ones' songs keep audio elements
    for i in range(2):
        play_out(pg); pg.wait_for_function("__erg.next() && __erg.next().queue.length >= 1", timeout=20000)
        pg.click("#btn-again"); pg.wait_for_selector("#game.active"); first_song_wait(pg)
    busy = pg.evaluate("__erg.audioBusy()")
    check("D: no audio elements left held after several games", busy <= 4, busy)
    pg.click("#btn-quit") if pg.locator("#btn-quit").count() and pg.locator("#btn-quit").is_visible() else None
    c.close()

    c, pg = page(b)
    pg.evaluate("() => { const s = JSON.parse(localStorage.getItem('erg_settings')); s.mode = 'daily'; localStorage.setItem('erg_settings', JSON.stringify(s)); }")
    pg.reload(); pg.wait_for_selector("#home.active")
    pg.click('.mode[data-mode="daily"]')                  # every visit opens on 經典十題
    pg.click("#btn-start"); pg.wait_for_selector("#game.active")
    play_out(pg)
    pg.wait_for_timeout(500)
    check("D: the daily challenge isn't prepared ahead", pg.evaluate("__erg.next()") is None)
    c.close()
    b.close()

fails = [r for r in results if not r[1]]
print(f"\n{len(results) - len(fails)}/{len(results)} checks passed")
for f in fails: print("FAILED:", f[0], f[2])
print("page errors:", errors or "none")
