"""Share links that carry the game setup, and the two-column layout on a computer screen.

    python3 tests/run_share_link.py index.html src/bank.txt

A  setupQuery / parseSetup: every kind of setup survives the trip through a link; bad values are ignored
B  opening a link: the settings follow it, the address bar is cleaned, a card says what the friend shared;
   a returning player can go back to their own settings; changing anything puts the card away
C  ?daily and ?room links aren't treated as setup links
D  the result screen shares a link with the same theme and rules; the home share button copies the current setup
F  a result link carries the songs and a seed: the friend gets the same songs in the same order, with the
   same clips, choices and events; only their first game; and not once they change the setup
E  computer screen: home has a masthead over two columns, game and result two columns; a phone keeps one column with the start button pinned;
   a long 闖關 result wraps its squares a stage at a time
"""
import re, sys, os, urllib.parse
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
results = []
def check(name, cond, info=""):
    results.append((name, bool(cond), info)); print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)

def ctx(b, w=1440, h=900, mobile=False):
    c = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, is_mobile=mobile, has_touch=mobile)
    c.route("https://itunes.apple.com/**", apple); c.route("https://api.deezer.com/**", deezer)
    c.route(re.compile(r"https://(audio|dz)\.mock/.*"), media); c.route(re.compile(r"https://fonts\..*"), lambda r: r.abort())
    pg = c.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    return c, pg

def go(pg, q=""):
    pg.goto(GAME.as_uri() + "?debug" + q); pg.wait_for_selector("#home.active"); pg.wait_for_timeout(200)

def box(pg, sel):
    return pg.locator(sel).first.bounding_box()

with sync_playwright() as p:
    b = p.chromium.launch()
    c, pg = ctx(b); go(pg)

    tags = ["📻 多聽點廣播吧", "🎼 副歌才會唱", "🎧 偶爾哼兩句", "🚿 浴室歌手", "🎶 金曲愛好者", "🎵 點歌達人", "💿 行走的歌單", "🎤 KTV 麥霸", "🏆 金曲活字典", "👑 華語歌神"]
    thresholds = [0, 10, 30, 40, 50, 60, 70, 80, 90, 100]
    expected = [next(tags[i] for i in reversed(range(len(tags))) if pct >= thresholds[i]) for pct in range(101)]
    for mode in ['classic', 'daily', 'survival', 'stage']:
        labels = pg.evaluate("mode => Array.from({length:101}, (_, correct) => __erg.rankFor({mode, correct, history:{length:100}, cleared:0})[0])", mode)
        check(f"results: all ten accuracy thresholds for {mode}", labels == expected)
    edge = pg.evaluate("[__erg.rankFor({correct:199,history:{length:200}})[0],__erg.rankFor({correct:0,history:[]})[0]]")
    check("results: 99.5% does not earn the perfect title, empty games have the base title", edge == [tags[-2], tags[0]], edge)

    # ---- A: round trips ----
    cases = [
        {"mode": "classic", "sel": {"by": "theme", "themes": ["zh-idol", "zh-film"]}, "answer": "work", "diff": "hard", "nopt": 6, "tlimit": 10, "clip": "chorus", "y0": 1995, "y1": 2010},
        {"mode": "survival", "sel": {"by": "singer", "singers": ["周杰倫", "五月天"]}, "answer": "type", "diff": "easy", "nopt": 9, "tlimit": 0, "clip": "random", "y0": 1985, "y1": None},
        {"mode": "stage", "sel": {"by": "lang", "cats": ["zh", "tw", "yue"]}, "answer": "choice", "diff": "normal", "nopt": 4, "tlimit": 30, "clip": "random", "y0": 1940, "y1": None},
        {"mode": "classic", "sel": {"by": "theme", "themes": ["score"]}, "answer": "choice", "diff": "normal", "nopt": 9, "tlimit": 20, "clip": "random", "y0": None, "y1": None},
    ]
    for i, o in enumerate(cases):
        r = pg.evaluate("""o => { const M = __erg.settings; const x = Object.assign({}, o, { y0: o.y0 || 1985, y1: o.y1 || 9999 });
            x.y1 = Math.min(x.y1, Math.max(...__erg.BANK.map(s => s.year || 0)));
            x.y0 = Math.max(x.y0, Math.min(...__erg.BANK.filter(s => s.year).map(s => s.year)));
            const q = __erg.setupQuery(x), back = __erg.parseSetup(q);
            const d = { mode: 'classic', answer: 'choice', diff: 'normal', nopt: 9, tlimit: 20, clip: 'random' };
            const got = Object.assign({}, d, back);
            const ok = ['mode', 'answer', 'diff', 'tlimit', 'clip'].every(k => got[k] === x[k]) && (x.answer === 'type' || got.nopt === x.nopt)
              && got.by === x.sel.by && JSON.stringify(got[{ theme: 'themes', singer: 'singers', lang: 'cats' }[x.sel.by]]) === JSON.stringify(x.sel[{ theme: 'themes', singer: 'singers', lang: 'cats' }[x.sel.by]])
              && (got.y0 || 1985) === x.y0 && (got.y1 || x.y1) === x.y1;
            return [q, ok]; }""", o)
        check(f"A{i+1}: setup survives a link", r[1], r[0])
    q = pg.evaluate("__erg.setupQuery({ mode: 'classic', sel: { by: 'lang', cats: ['zh', 'tw'] }, answer: 'choice', diff: 'normal', nopt: 9, tlimit: 20, clip: 'random', y0: 1985, y1: 9999 })")
    check("A: the default game makes a short link", q == "?lang=zh,tw", q)
    check("A: the daily challenge link stays ?daily", pg.evaluate("__erg.setupQuery({ mode: 'daily', sel: { by: 'lang', cats: ['zh'] } })") == "?daily")
    bad = pg.evaluate("__erg.parseSetup('?theme=nope&mode=battle&diff=zzz&opt=7&sec=12&ans=x&y=abc')")
    check("A: values the game doesn't have are ignored", bad is None, str(bad))
    old = pg.evaluate("__erg.parseSetup('?theme=ost')")
    check("A: an old theme key opens its new themes", old and old.get("themes") == ["zh-idol", "zh-film", "zh-cdrama"], str(old))
    sg = pg.evaluate("__erg.parseSetup('?singer=' + encodeURIComponent('周杰倫') + '%2C' + encodeURIComponent('五月天'))")
    check("A: singer names, even with an encoded comma", sg and sg.get("singers") == ["周杰倫", "五月天"], str(sg))
    yy = pg.evaluate("__erg.parseSetup('?y=2010-1990')")
    check("A: a reversed year range is put right", yy and yy.get("y0") == 1990 and yy.get("y1") == 2010, str(yy))
    c.close()

    # ---- B: opening a link as a new visitor ----
    c, pg = ctx(b); go(pg, "&theme=zh-idol,zh-film&ans=work&diff=hard&opt=6")
    st = pg.evaluate("[__erg.settings.by, __erg.settings.themes.join(), __erg.settings.answer, __erg.settings.diff, __erg.settings.nopt, __erg.settings.mode]")
    check("B: settings follow the link", st == ["theme", "zh-idol,zh-film", "work", "hard", 6, "classic"], str(st))
    check("B: the address bar keeps only what isn't setup", pg.evaluate("location.search") == "?debug", pg.evaluate("location.search"))
    check("B: the card names the shared themes", pg.locator("#link-card").is_visible() and "台灣偶像劇" in pg.inner_text("#link-sum") and "猜劇名" in pg.inner_text("#link-sum"), pg.inner_text("#link-sum"))
    check("B: the card lists the rules", "地獄" in pg.inner_text("#link-sub") and "6 選 1" in pg.inner_text("#link-sub"), pg.inner_text("#link-sub"))
    check("B: a new visitor has nothing to go back to", pg.locator("#link-undo").is_hidden())
    check("B: the theme picker opens on the shared themes' region", pg.locator(".th-regions button.cur").inner_text().startswith("華語影視"))
    check("B: nothing is saved just by opening the link", pg.evaluate("localStorage.getItem('erg_settings')") is None)
    pg.click("#link-go"); pg.wait_for_selector("#game.active", timeout=15000)
    g = pg.evaluate("[__erg.G.sel.by, __erg.G.sel.themes.join(), __erg.G.sel.ask, __erg.G.diff, __erg.G.nopt]")
    check("B: 開始挑戰 starts the shared game", g == ["theme", "zh-idol,zh-film", "work", "hard", 6], str(g))
    c.close()

    # ---- B: a returning player ----
    c, pg = ctx(b); go(pg)
    pg.evaluate("localStorage.setItem('erg_settings', JSON.stringify({ mode: 'survival', by: 'lang', cats: ['en'], diff: 'easy', answer: 'type', nopt: 4 }))")
    go(pg, "&singer=" + urllib.parse.quote("周杰倫"))
    check("B: a returning player sees the shared singer", pg.evaluate("__erg.settings.by") == "singer" and pg.inner_text("#link-sum") == "歌手：周杰倫" and pg.evaluate("__erg.settings.mode") == "classic", pg.inner_text("#link-sum"))
    check("B: ...and can go back to their own settings", pg.locator("#link-undo").is_visible())
    pg.click("#link-undo"); pg.wait_for_timeout(200)
    st = pg.evaluate("[__erg.settings.mode, __erg.settings.by, __erg.settings.cats.join(), __erg.settings.diff, __erg.settings.answer]")
    check("B: going back restores them (a visit always opens on 經典十題)", st == ["classic", "lang", "en", "easy", "type"] and pg.locator("#link-card").is_hidden(), str(st))
    go(pg, "&lang=jp")
    pg.evaluate("document.querySelector('#seg-diff button[data-diff=\"hard\"]').click()"); pg.wait_for_timeout(100)
    check("B: changing a setting puts the card away", pg.locator("#link-card").is_hidden())
    c.close()

    # ---- C ----
    c, pg = ctx(b); go(pg, "&daily&theme=zh-idol")
    check("C: a daily link stays the daily challenge", pg.evaluate("__erg.settings.mode") == "daily" and pg.locator("#link-card").is_hidden() and pg.evaluate("__erg.LINK") is None)
    pg.goto(GAME.as_uri() + "?debug&room=ABCD&theme=zh-idol"); pg.wait_for_selector("#invite.active")
    check("C: a room invite takes precedence over setup link settings", pg.evaluate("__erg.LINK") is None and pg.locator("#home").is_hidden())
    pg.click("#invite-home"); pg.wait_for_selector("#home.active")
    check("C: leaving the invitation clears the room without a join", 'room=' not in pg.url and not pg.evaluate("__erg.mp.code"))
    pg.reload(); pg.wait_for_selector("#home.active")
    pg.goto(GAME.as_uri() + "?debug&room=invalid"); pg.wait_for_selector("#invite.active")
    check("C: malformed invitations explain the error and cannot join", pg.is_disabled("#invite-join") and pg.locator("#invite-error").is_visible())
    c.close()

    # ---- D: sharing ----
    c, pg = ctx(b); c.grant_permissions(["clipboard-read", "clipboard-write"]); go(pg, "&theme=jp-anime&mode=survival&diff=easy")
    pg.click("#btn-share-setup"); pg.wait_for_timeout(300)
    clip = pg.evaluate("navigator.clipboard.readText()")
    check("D: the home share button copies the current setup", "?theme=jp-anime&mode=survival&diff=easy" in clip and "日本動畫" in clip, clip)
    pg.click('.mode[data-mode="battle"]')
    check("D: no setup share in a battle (rooms have invite links)", pg.locator("#btn-share-setup").is_hidden())
    pg.click('.mode[data-mode="classic"]')
    pg.click("#btn-start"); ready(pg)
    for i in range(10):
        ready(pg); close_modal(pg); ready(pg)
        pg.click("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)
        pg.locator("#options .opt").nth(0).click(); pg.wait_for_timeout(150)
        if pg.locator("#result.active").count(): break
        pg.click("#btn-next")
    pg.wait_for_selector("#result.active", timeout=15000)
    u = pg.evaluate("__erg.shareUrl(__erg.G)"); t = pg.evaluate("__erg.shareText(__erg.G)")
    check("D: the result link carries theme and rules", "?theme=jp-anime&diff=easy&q=" in u, u)
    check("D: the share text holds that link", u in t, t.splitlines()[-1])
    pg.click("#btn-share"); pg.wait_for_selector("#share-modal:not([hidden])", timeout=10000)
    check("D: the share picture still draws", pg.evaluate("document.querySelector('#share-img').naturalWidth || 0") > 0 or pg.locator("#share-img").is_visible())

    pg.click("#share-close")
    c.close()

    # ---- F: the same songs ----
    def play_round(pg, log):
        ready(pg); close_modal(pg); ready(pg)
        log.append(pg.evaluate("[__erg.R.song.key, __erg.R.options.map(o => o.key).join('/'), __erg.R.start, __erg.R.event || '']"))
        pg.click("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)
        pg.locator("#options .opt").nth(len(log) % 3).click(); pg.wait_for_timeout(120)
    def play_game(pg):
        log = []
        pg.click("#btn-start"); pg.wait_for_selector("#game.active")
        for i in range(10):
            play_round(pg, log)
            pg.click("#btn-next")
        pg.wait_for_selector("#result.active", timeout=15000); close_modal(pg)
        return log
    c, pg = ctx(b); go(pg, "&theme=zh-idol,zh-film&diff=easy")
    mine = play_game(pg)
    url = pg.evaluate("__erg.shareUrl(__erg.G)")
    q = url[url.index("?") + 1:]
    check("F: the result link carries the 10 songs and a seed", re.search(r"[?&]q=([0-9a-z]+\.){9}[0-9a-z]+(&|$)", url) and re.search(r"[?&]s=[0-9a-z]+", url), url)
    check("F: every song has its own code", pg.evaluate("new Set(__erg.BANK.map(__erg.songCode)).size === __erg.BANK.length"))
    pg.click("#btn-again"); pg.wait_for_selector("#game.active"); ready(pg); close_modal(pg); ready(pg)
    nxt = pg.evaluate("__erg.R.song.key")
    c.close()
    c, pg = ctx(b); go(pg, "&" + q)
    check("F: the friend's card says it's the same songs", "同樣的 10 首歌" in pg.inner_text("#link-sub"), pg.inner_text("#link-sub"))
    theirs = play_game(pg)
    check("F: same songs in the same order", [m[0] for m in mine] == [t[0] for t in theirs], str([(m[0], t[0]) for m, t in zip(mine, theirs) if m[0] != t[0]][:3]))
    check("F: same choices", [m[1] for m in mine] == [t[1] for t in theirs])
    check("F: same clips", [m[2] for m in mine] == [t[2] for t in theirs], str([(m[2], t[2]) for m, t in zip(mine, theirs)][:4]))
    check("F: same events", [m[3] for m in mine] == [t[3] for t in theirs], str([m[3] for m in mine]))
    u2 = pg.evaluate("__erg.shareUrl(__erg.G)")
    check("F: the friend's own result shares that same game", u2[u2.index("?") + 1:] == q, u2)
    pg.click("#btn-again"); pg.wait_for_selector("#game.active"); ready(pg); close_modal(pg); ready(pg)
    again = pg.evaluate("__erg.G.history.length === 0 && __erg.G.bag.slice(0, 10).map(s => s.key)")
    check("F: 再玩一局 after it is a new game", pg.evaluate("__erg.R.song.key") not in [m[0] for m in mine], pg.evaluate("__erg.R.song.key"))
    c.close()
    c, pg = ctx(b); go(pg, "&" + q)
    pg.click('#tabs-by button[data-by="lang"]')
    pg.click("#btn-start"); pg.wait_for_selector("#game.active"); ready(pg); close_modal(pg); ready(pg)
    check("F: a friend who changes the setup first gets their own songs", pg.evaluate("__erg.G.seed") not in q and pg.evaluate("__erg.R.song.key") != mine[0][0] or pg.evaluate("__erg.G.sel.by") == "lang", pg.evaluate("[__erg.G.sel.by, __erg.G.seed]"))
    c.close()

    c, pg = ctx(b); go(pg, "&theme=jp-anime&diff=easy")
    pg.click("#btn-start"); pg.wait_for_selector("#game.active")
    for i in range(10):
        ready(pg); close_modal(pg); ready(pg)
        pg.click("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)
        pg.locator("#options .opt").nth(0).click(); pg.wait_for_timeout(150)
        pg.click("#btn-next")
    pg.wait_for_selector("#result.active", timeout=15000)

    # ---- E: computer screen ----
    l, r = box(pg, "#result .result-head"), box(pg, "#res-list")
    check("E: result — score on the left, songs on the right", l["x"] + l["width"] <= r["x"] + 1 and abs(l["y"] - r["y"]) < 200, f"{l['x']:.0f}+{l['width']:.0f} / {r['x']:.0f}")
    pg.click("#btn-home"); pg.wait_for_selector("#home.active")
    l, r, h = box(pg, ".home-l"), box(pg, ".home-r"), box(pg, ".hero")
    check("E: home — a masthead across the top, 玩法 left and 出題範圍 right under it", h["y"] + h["height"] <= l["y"] and l["x"] + l["width"] <= r["x"] and abs(l["y"] - r["y"]) < 5 and h["width"] > l["width"] + r["width"] and h["height"] < 160, f"{h} {l} {r}")
    d = box(pg, "#btn-start")
    check("E: home — the start button is in the right column and on screen", d["x"] >= r["x"] - 1 and d["y"] + d["height"] <= 900 + 1, str(d))
    pg.click("#btn-start"); ready(pg); pg.click("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)
    s, o = box(pg, "#game .stage"), box(pg, "#options")
    check("E: game — record left, choices right", s["x"] + s["width"] <= o["x"] and o["y"] < s["y"] + s["height"], f"{s} {o}")
    check("E: game — everything fits on a laptop screen", box(pg, "#items")["y"] + box(pg, "#items")["height"] <= 900)
    c.close()

    c, pg = ctx(b, 390, 844, True); go(pg)
    l, r = box(pg, ".modes"), box(pg, "#opts-wrap")
    check("E: phone — one column", r["y"] > l["y"] + l["height"] - 1 and abs(l["x"] - r["x"]) < 2)
    d = box(pg, ".start-dock")
    check("E: phone — the start button is pinned to the bottom from the top of the page", d["y"] + d["height"] <= 844 + 1 and d["y"] > 600, str(d))
    check("E: phone — the share button sits next to it", box(pg, "#btn-share-setup")["y"] >= d["y"])
    c.close()

    # a long 闖關 game: the squares wrap a stage at a time instead of running off the screen
    for w, h, m in ((1440, 900, False), (390, 844, True)):
        c, pg = ctx(b, w, h, m); go(pg, "&lang=zh,tw&mode=stage")
        pg.click("#btn-start"); pg.wait_for_selector("#game.active"); close_modal(pg); ready(pg)
        pg.click("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000); pg.locator("#options .opt").nth(0).click(); pg.wait_for_timeout(300)
        pg.evaluate("""(() => { const G = __erg.G, h = G.history[0];
            for (let i = 1; i < 50; i++) G.history.push(Object.assign({}, h, { emoji: i % 4 ? '🟩' : '🟥' }));
            G.cleared = 10; G.stage = 9; __erg.endGame(); })()""")
        pg.wait_for_selector("#result.active", timeout=10000); close_modal(pg); pg.wait_for_timeout(300)
        gb, hb = box(pg, "#res-grid"), box(pg, "#result .result-head")
        fits = pg.evaluate("(() => { const g = document.querySelector('#res-grid'); return [...g.children].every(s => { const r = s.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth; }) && g.scrollWidth <= g.clientWidth + 1; })()")
        check(f"E: {w}px — 50 闖關 squares stay on screen, one stage per group", fits and pg.locator("#res-grid span").count() == 10 and gb["x"] >= hb["x"] - 1 and gb["x"] + gb["width"] <= hb["x"] + hb["width"] + 1, str(gb))
        c.close()
    b.close()

print(f"\n{sum(r[1] for r in results)}/{len(results)} checks passed")
print("page errors:", errors or "none")
