"""A game of one singer must not run dry when Apple's per-song search misses or Apple is resting.

    python3 tests/run_singer_pool.py index.html src/bank.txt

Scenarios (李聖傑, all years):
  A  Apple's per-song search and Deezer find nothing; only Apple's artist catalogue has the songs
  B  Apple refuses every request (rate limit) and Deezer's per-song search finds nothing;
     Deezer's list of the artist's top tracks has them
  D  every song is known to be missing: a clear message
  C  every song carries an old "not found" note in the cache (from before this fix): they are looked up again
"""
import json, re, sys, os, urllib.parse
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
results = []
def check(name, cond, info=""):
    results.append((name, bool(cond), info)); print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))

SINGER = "李聖傑"
mine = [b for b in bank if b["artist"] == SINGER]
calls = {"cat": 0, "song": 0, "dzart": 0, "dztop": 0, "dzsong": 0}

def track(b, tag):
    return {"trackName": b["title"], "artistName": SINGER, "collectionName": "Album", "previewUrl": f"https://audio.mock/{b['id']}-{tag}.m4a", "artworkUrl100": "", "trackViewUrl": ""}

def apple_mode(mode):
    def handler(r):
        url = r.request.url; q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        if mode == "down": return r.fulfill(status=403, body="")
        if q.get("id") == ["178889250"]:
            res = []                                             # the pinned recording is absent in these scenarios
        elif "attribute=artistTerm" in url:
            calls["cat"] += 1
            res = [track(b, "a1") for b in mine] if q["term"][0] == SINGER else []
        else:
            calls["song"] += 1; res = []                       # the per-song search misses everything
        r.fulfill(status=200, content_type="text/javascript", body=f"{q['callback'][0]}({json.dumps({'results': res}, ensure_ascii=False)});")
    return handler

def deezer_mode(mode):
    def handler(r):
        url = r.request.url; q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query); cb = q["callback"][0]
        data = []
        if "/search/artist" in url:
            calls["dzart"] += 1
            if mode == "top" and q["q"][0] in (SINGER, "Sam Lee"): data = [{"id": 4242, "name": "Sam Lee"}]
        elif "/artist/4242/top" in url:
            calls["dztop"] += 1
            data = [{"title": b["title"], "artist": {"name": "Sam Lee"}, "album": {"title": "x", "cover_small": "", "cover_big": ""}, "preview": f"https://dz.mock/{b['id']}-dz.mp3", "link": ""} for b in mine]
        else: calls["dzsong"] += 1
        r.fulfill(status=200, content_type="text/javascript", body=f"{cb}({json.dumps({'data': data}, ensure_ascii=False)});")
    return handler

def singer_page(b, apple_m, dz_m, init=None):
    c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    c.route("https://itunes.apple.com/**", apple_mode(apple_m)); c.route("https://api.deezer.com/**", deezer_mode(dz_m))
    c.route(re.compile(r"https://(audio|dz)\.mock/.*"), media); c.route(re.compile(r"https://fonts\..*"), lambda r: r.abort())
    pg = c.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(GAME.as_uri() + "?debug"); pg.wait_for_selector("#home.active")
    pg.evaluate("""(init) => {
      localStorage.setItem('erg_settings', JSON.stringify({ mode: 'classic', by: 'singer', singers: ['""" + SINGER + """'], more: true }));
      if (init) for (const [k, v] of Object.entries(init)) localStorage.setItem(k, JSON.stringify(v));
    }""", init)
    pg.reload(); pg.wait_for_selector("#home.active")
    return c, pg

def play(pg, rounds):
    pg.click("#btn-start"); pg.wait_for_selector("#game.active")
    got = []
    for r in range(rounds):
        pg.wait_for_function("document.querySelector('#status-text').textContent.startsWith('點唱片') || !document.querySelector('#modal').hidden", timeout=60000)
        if not pg.locator("#modal").is_hidden(): return got, pg.inner_text("#modal")
        pg.tap("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)
        got.append(pg.evaluate("__erg.R.song.title"))
        pg.locator("#options .opt").first.tap(); pg.wait_for_selector("#btn-next:not([hidden])")
        if r < rounds - 1: pg.click("#btn-next")
    return got, ""

with sync_playwright() as p:
    b = p.chromium.launch()
    check("setup: 李聖傑 has 20+ songs in the bank", len(mine) >= 20, len(mine))

    # A: only the artist catalogue knows the songs
    for k in calls: calls[k] = 0
    c, pg = singer_page(b, "catalog", "none")
    got, modal = play(pg, 4)
    check("A: plays a 李聖傑 game from the artist catalogue", len(got) == 4 and not modal, (got, modal[:60]))
    check("A: one catalogue search covers the songs (not one per song)", calls["cat"] == 1, dict(calls))
    check("A: the songs asked are all 李聖傑's", all(t in {x["title"] for x in mine} for t in got), got)
    c.close()

    # B: Apple refuses everything; Deezer's artist top tracks back it up
    for k in calls: calls[k] = 0
    c, pg = singer_page(b, "down", "top")
    got, modal = play(pg, 3)
    check("B: plays even while Apple refuses every request", len(got) == 3 and not modal, (got, modal[:60]))
    check("B: Deezer's artist list is fetched once", calls["dzart"] >= 1 and calls["dztop"] == 1, dict(calls))
    c.close()

    # C: old "not found" notes from before this fix don't block the songs
    import time
    old = {x["key"]: {"miss": True, "ts": int(time.time() * 1000)} for x in mine}
    for k in calls: calls[k] = 0
    c, pg = singer_page(b, "catalog", "none", {"erg_cache4": old})
    got, modal = play(pg, 2)
    check("C: old cached misses are looked up again", len(got) == 2 and not modal, (got, modal[:60]))
    c.close()

    # D: nothing anywhere: the message says what to do
    for k in calls: calls[k] = 0
    fresh = {k: dict(v, v=2) for k, v in old.items()}             # recent, current-format "not found" notes
    c, pg = singer_page(b, "catalog", "none", {"erg_cache4": fresh})
    got, modal = play(pg, 1)
    check("D: no playable song → a 題庫不夠 message about the singer", not got and "題庫不夠" in modal and "歌手" in modal, modal[:80])
    c.close()
    b.close()

fails = [r for r in results if not r[1]]
print(f"\n{len(results) - len(fails)}/{len(results)} checks passed")
for f in fails: print("FAILED:", f[0], f[2])
print("page errors:", errors or "none")
