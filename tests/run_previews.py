import re
"""Preview links looked up in advance (previews.json) and the 1990 default year range.

    python3 tests/run_previews.py index.html src/bank.txt

A  with saved links, a game needs no search at all (Apple and Deezer are never asked)
B  a saved link that won't play on this device: the song is looked up live instead
C  the error message shows the lookup numbers (for a screenshot)
D  years: 1990 – now for a new player; an old 「全部」 moves to 1990 once; a chosen range stays
E  a song never takes another language's recording (〈償還 (日文)〉, an album 「(日文專輯)」, 〈拒絕再玩 (國)〉, 〈Kill This Love (Japan Version)〉);
   a live, re-recorded or otherwise named version ranks under the plain one, a version named in the song's own language above it
F  a pinned recording is used even if a player or the preview file has an older edition cached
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
    check("D: a new player starts at 1990 – now", yr == [1990, maxy], yr)
    check("D: a new player starts with 華語 + 台語", pg.evaluate("__erg.settings.cats") == ["zh", "tw"], pg.evaluate("__erg.settings.cats"))
    pg.evaluate("s => localStorage.setItem('erg_settings', JSON.stringify(s))", {"cats": ["zh", "tw", "yue", "en", "kr", "jp", "ot"]})
    pg.reload(); pg.wait_for_selector("#home.active")
    check("D: the old default (every language) moves to 華語 + 台語 once", pg.evaluate("__erg.settings.cats") == ["zh", "tw"], pg.evaluate("__erg.settings.cats"))
    pg.evaluate("s => localStorage.setItem('erg_settings', JSON.stringify(s))", {"cats": ["zh", "tw", "yue", "en", "kr", "jp", "ot"], "catsDef": 1})
    pg.reload(); pg.wait_for_selector("#home.active")
    check("D: every language chosen after the change stays", len(pg.evaluate("__erg.settings.cats")) == 7, pg.evaluate("__erg.settings.cats"))
    check("D: there's a 1990 至今 preset, lit by default", "1990 至今" in (pg.text_content("#yr-presets") or "") and pg.evaluate("document.querySelector('#yr-presets button.on')?.textContent") == "1990 至今")
    for saved_s, want, name in [({"y0":1985,"y1":maxy,"yDef":1985},1990,"old default migrates"), ({"y0":1985,"y1":2005,"yDef":1985},1985,"custom end stays"), ({"y0": min(x["year"] for x in bank), "y1": maxy, "ySeen": [min(x["year"] for x in bank), maxy]}, 1990, "an old 「全部」 moves to 1990 once"),
                                ({"y0": 1990, "y1": 2005}, 1990, "a chosen range stays"),
                                ({"y0": min(x["year"] for x in bank), "y1": maxy, "yDef": 1990}, min(x["year"] for x in bank), "「全部」 chosen after the change stays")]:
        pg.evaluate("s => localStorage.setItem('erg_settings', JSON.stringify(s))", saved_s)
        pg.reload(); pg.wait_for_selector("#home.active")
        check("D: " + name, pg.evaluate("__erg.settings.y0") == want, pg.evaluate("[__erg.settings.y0, __erg.settings.y1]"))

    # A reported song belonged to a different singer with a similar name.
    sc = pg.evaluate("""() => { const s = __erg.BANK.find(x => x.title === '倒帶' && x.artist === '蔡依林');
      return { removed: !__erg.BANK.some(x => x.key === '失眠晚餐|蔡依林'),
        scores: ['蔡依林', 'Jolin Tsai', '蔡依林不帥', '蔡依林不帅', 'Jolin Tsai Tribute', '蔡依林、陶喆', '陶喆 & Jolin Tsai'].map(a => __erg.candScore(s, s.title, a, '')) }; }""")
    check("E: wrong artist credit is removed from the bank", sc["removed"], sc)
    scores = sc["scores"]
    check("E: full artist aliases and collaboration credits match, lookalikes do not", all(scores[i] > 0 for i in (0, 1, 5, 6)) and all(scores[i] < 0 for i in (2, 3, 4)), scores)

    # E: 鄧麗君〈償還〉 is a Mandarin song; Apple also sells her Japanese 〈つぐない〉 under the same title
    sc = pg.evaluate("""() => { const s = __erg.BANK.find(x => x.title === '償還' && x.artist === '鄧麗君');
      return [['償還', '君之日和 鄧麗君'], ['償還 (日文)', '君天籟之音101'], ['償還 (日語)', '天國的情人'], ['償還', '復黑: Teresa Teng Best 20 (日文專輯)'], ['償還', '君之千言萬語 - 日語3']]
        .map(([n, a]) => __erg.candScore(s, n, '鄧麗君', a)); }""")
    check("E: 〈償還〉 takes the Mandarin recording", sc[0] >= 10, sc)
    check("E: 〈償還〉 never takes a Japanese one (title or album says 日文/日語)", all(x < 0 for x in sc[1:]), sc)
    jp = pg.evaluate("""() => { const s = __erg.BANK.find(x => x.cat === 'jp'); return __erg.candScore(s, s.title + ' (日文)', s.artist, ''); }""")
    check("E: a Japanese song still takes a 「(日文)」 recording", jp > 0, jp)
    sc = pg.evaluate("""() => { const f = (t, a) => __erg.BANK.find(x => x.title === t && x.artist === a), c = (s, n, al) => __erg.candScore(s, n, s.artist, al || '');
      const leslie = f('拒絕再玩', '張國榮'), faye = f('執迷不悔', '王菲'), bp = f('Kill This Love', 'BLACKPINK'), rose = f('九百九十九朵玫瑰', '邰正宵'), dz = f('謝謝你的愛', '劉德華');
      return { yueMandarin: [c(leslie, '拒絕再玩 (國)'), c(leslie, '拒絕再玩', '復黑王: 拒絕再玩 (國)'), c(leslie, '拒絕再玩')],
               zhMandarin: [c(faye, '執迷不悔 (國語版)'), c(faye, '執迷不悔'), c(dz, '謝謝你的愛 (國)')],
               mixed: c(faye, '執迷不悔', '國語粵語金曲'),
               kr: [c(bp, 'Kill This Love (Japan Version)'), c(bp, 'Kill This Love (JP ver.)'), c(bp, 'Kill This Love')],
               alt: [c(rose, '九百九十九朵玫瑰'), c(rose, '九百九十九朵玫瑰(深情搖滾版)'), c(rose, '九百九十九朵玫瑰 (2011 Version)'), c(rose, '九百九十九朵玫瑰 (ライヴver.)'), c(rose, '九百九十九朵玫瑰 (Single Version)')] }; }""")
    check("E: a Cantonese song never takes the Mandarin 「(國)」 recording, nor one off a 「(國)」 album", sc["yueMandarin"][0] < 0 and sc["yueMandarin"][1] < 0 and sc["yueMandarin"][2] >= 10, sc["yueMandarin"])
    check("E: a Mandarin song prefers 「(國語版)」 to the plain (Cantonese) title", sc["zhMandarin"][0] > sc["zhMandarin"][1] and sc["zhMandarin"][2] > 10, sc["zhMandarin"])
    check("E: an album of both languages says nothing either way", sc["mixed"] >= 10, sc["mixed"])
    check("E: a Korean song never takes its Japan / JP version", sc["kr"][0] < 0 and sc["kr"][1] < 0 and sc["kr"][2] >= 10, sc["kr"])
    a = sc["alt"]
    check("E: plain > named version (深情搖滾版) > re-recording (2011 Version) > live (ライヴ); 〈(Single Version)〉 counts as plain", a[0] > a[1] > a[2] > a[3] > 0 and a[4] == a[0], a)
    c.close()

    c, pg = page(b, live=True)
    q = pg.evaluate("""() => { const s = __erg.BANK.find(x => x.key === '最近|李聖傑');
      return __erg.setupQuery({ sel: { by: 'singer', singers: ['李聖傑'] }, songs: [s] }); }""")
    pg.evaluate("""() => localStorage.setItem('erg_cache4', JSON.stringify({ '最近|李聖傑': {
      u: 'https://audio.mock/0-hits.m4a', src: 'Apple Music', ts: Date.now() } }))""")
    pg.goto(GAME.as_uri() + q + "&debug"); pg.wait_for_selector("#home.active")
    cached_versions = pg.evaluate("""() => { const s = __erg.BANK.find(x => x.key === '最近|李聖傑');
      const set = id => __erg.setPreviews({ p: { [s.key]: ['https://audio.mock/0-pre.m4a', '', id] } });
      set('178889250'); const correct = __erg.preInfo(s)?.link;
      set('1635352859'); return [correct, __erg.preInfo(s)]; }""")
    check("F: preloaded links accept the album version and reject the compilation", cached_versions == ["https://music.apple.com/tw/song/178889250", None], cached_versions)
    got, modal = play(pg, 1)
    check("F: a shared round plays the original album even with a stale cache", len(got) == 1 and got[0]["t"] == "最近" and got[0]["u"].endswith("-album.m4a") and not modal, (got, modal))
    c.close()
    b.close()

fails = [r for r in results if not r[1]]
print(f"\n{len(results) - len(fails)}/{len(results)} checks passed")
for f in fails: print("FAILED:", f[0], f[2])
print("page errors:", errors or "none")
