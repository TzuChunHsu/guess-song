"""Home and navigation details on a phone.

    python3 tests/run_ux.py index.html src/bank.txt

A  every visit opens on 經典十題, whatever was played last
B  依主題／依歌手 start with nothing picked; Start then says what's missing instead of starting;
   a returning player's old automatic pick is cleared; a theme of older songs opens up the years
C  the numbers on the chips agree with 「共 N 首」; the 9 region tabs stay one line on a small phone;
   messages show above the pinned start button
D  quitting says what really happens; the phone's back button steps back inside the game
"""
import re, sys, os
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
results = []
def check(name, cond, info=""):
    results.append((name, bool(cond), info)); print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)

def ctx(b, w=390, h=844):
    c = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, is_mobile=True, has_touch=True)
    c.route("https://itunes.apple.com/**", apple); c.route("https://api.deezer.com/**", deezer)
    c.route(re.compile(r"https://(audio|dz)\.mock/.*"), media); c.route(re.compile(r"https://fonts\..*"), lambda r: r.abort())
    pg = c.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    return c, pg
def go(pg, q=""):
    pg.goto(GAME.as_uri() + "?debug" + q); pg.wait_for_selector("#home.active"); pg.wait_for_timeout(200)
def stored(pg, s):
    pg.evaluate("s => localStorage.setItem('erg_settings', JSON.stringify(s))", s); pg.reload(); pg.wait_for_selector("#home.active"); pg.wait_for_timeout(200)
def total(pg):
    m = re.search(r"共 (\d+) 首", pg.inner_text("#pick-sum")); return int(m.group(1)) if m else None
def toast(pg): return pg.inner_text("#toast-top") + pg.inner_text("#toast")

with sync_playwright() as p:
    b = p.chromium.launch()
    c, pg = ctx(b); go(pg)

    # ---- A ----
    stored(pg, {"mode": "survival", "by": "lang", "cats": ["zh"]})
    check("A: a visit after playing 生存模式 opens on 經典十題", pg.evaluate("__erg.settings.mode") == "classic" and pg.get_attribute('.mode[data-mode="classic"]', "aria-checked") == "true" and "經典十題" in pg.inner_text("#btn-start"))
    stored(pg, {"mode": "battle", "by": "lang", "cats": ["zh"]})
    check("A: ...and after a battle", pg.evaluate("__erg.settings.mode") == "classic")
    go(pg, "&daily")
    check("A: a daily-challenge link still opens the daily challenge", pg.evaluate("__erg.settings.mode") == "daily")

    # ---- B ----
    go(pg); stored(pg, {"by": "lang", "cats": ["zh", "tw"]})
    pg.click('#tabs-by button[data-by="theme"]'); pg.wait_for_timeout(150)
    check("B: 依主題 starts with nothing picked", pg.locator("#chips-cat button[data-theme].on").count() == 0 and "還沒選主題" in pg.inner_text("#pick-sum"), pg.inner_text("#pick-sum"))
    pg.click("#btn-start"); pg.wait_for_timeout(300)
    check("B: Start with no theme says to pick one, and doesn't start", "先選一個主題" in toast(pg) and pg.locator("#home.active").count() == 1, toast(pg))
    check("B: ...and brings the picker into view", pg.evaluate("document.querySelector('#tabs-by').getBoundingClientRect().top") < 400)
    pg.click('#chips-cat .th-regions button[data-region="zhtv"]'); pg.click('#chips-cat button[data-theme="zh-idol"]')
    n_chip = int(pg.inner_text('#chips-cat button[data-theme="zh-idol"] small'))
    check("C: a theme's number is the songs it gives", n_chip == total(pg), f"{n_chip} vs {total(pg)}")
    pg.click('#chips-cat button[data-theme="zh-idol"]')
    check("B: the last theme can be turned off again", pg.locator("#chips-cat button[data-theme].on").count() == 0)
    pg.click('#tabs-by button[data-by="singer"]'); pg.wait_for_timeout(150)
    check("B: 依歌手 starts with nothing picked", pg.locator("#chips-cat button[data-singer].on").count() == 0 and "還沒選歌手" in pg.inner_text("#pick-sum"))
    pg.click("#btn-start"); pg.wait_for_timeout(300)
    check("B: Start with no singer says to pick one", "先選一位歌手" in toast(pg) and pg.locator("#home.active").count() == 1, toast(pg))
    pg.click('#chips-cat button[data-singer="五月天"]')
    n_chip = int(pg.inner_text('#chips-cat button[data-singer="五月天"] small'))
    check("C: a singer's number is the songs they give", n_chip == total(pg), f"{n_chip} vs {total(pg)}")
    pg.click('#tabs-by button[data-by="lang"]')
    n_zh = int(pg.inner_text('#chips-cat button[data-cat="zh"] small')); n_tw = int(pg.inner_text('#chips-cat button[data-cat="tw"] small'))
    check("C: language numbers add up to 「共 N 首」", n_zh + n_tw == total(pg), f"{n_zh}+{n_tw} vs {total(pg)}")
    stored(pg, {"by": "lang", "cats": ["zh"], "themes": ["zh-idol"], "singers": [pg.evaluate("__erg.SINGERS[0][0]")]})
    check("B: a returning player's automatic picks are cleared", pg.evaluate("__erg.settings.themes.length + __erg.settings.singers.length") == 0)
    stored(pg, {"by": "theme", "cats": ["zh"], "themes": ["zh-idol"], "pickDef": 1})
    check("B: picks someone made themselves stay", pg.evaluate("__erg.settings.themes") == ["zh-idol"])
    stored(pg, {"by": "theme", "cats": ["zh"], "themes": [], "y0": 1985, "y1": 2030, "pickDef": 1})
    pg.click('#chips-cat .th-regions button[data-region="zh"]')
    shown = int(pg.inner_text('#chips-cat button[data-theme="zh-folk"] small'))
    pg.click('#chips-cat button[data-theme="zh-folk"]'); pg.wait_for_timeout(200)
    check("B: picking 校園民歌 (older songs) opens the years up and says so", pg.evaluate("__erg.settings.y0") == pg.evaluate("Math.min(...__erg.BANK.filter(s => s.year).map(s => s.year))") and "年代" in toast(pg) and total(pg) == shown, f"{toast(pg)} / {pg.inner_text('#pick-sum')}")
    c.close()

    # ---- C: small phone ----
    c, pg = ctx(b, 375, 667); go(pg)
    pg.click('#tabs-by button[data-by="theme"]'); pg.wait_for_timeout(150)
    rb = pg.locator("#chips-cat .th-regions").bounding_box()
    check("C: the 9 region tabs stay one line on a 375 px phone", rb["height"] < 52, str(rb))
    pg.click('#chips-cat .th-regions button[data-region="score"]'); pg.wait_for_timeout(150)
    cur = pg.locator("#chips-cat .th-regions button.cur").bounding_box()
    check("C: the picked region scrolls into view", cur["x"] >= rb["x"] - 1 and cur["x"] + cur["width"] <= rb["x"] + rb["width"] + 1, f"{cur} in {rb}")
    pg.click('#tabs-by button[data-by="lang"]'); pg.evaluate("scrollTo(0, 0)"); pg.wait_for_timeout(200)
    pg.click("#btn-share-setup"); pg.wait_for_timeout(250)
    tb, db = pg.locator("#toast .toast").last.bounding_box(), pg.locator(".start-dock .start").bounding_box()
    check("C: a message shows above the pinned start button", tb["y"] + tb["height"] <= db["y"] + 1, f"{tb} / {db}")
    pg.click('#tabs-by button[data-by="theme"]'); pg.click("#btn-start"); pg.wait_for_timeout(700)
    tb, db = pg.locator("#toast-top .toast").last.bounding_box(), pg.locator(".start-dock .start").bounding_box()
    check("C: the pick-a-theme reminder shows at the top, clear of the start button", tb["y"] < 60 and (tb["y"] + tb["height"] <= db["y"] or tb["y"] >= db["y"] + db["height"]), f"{tb} / {db}")
    c.close()

    # ---- D ----
    c, pg = ctx(b); go(pg)
    pg.click("#btn-start"); pg.wait_for_selector("#game.active"); ready(pg); close_modal(pg); ready(pg)
    pg.click("#btn-quit"); pg.wait_for_timeout(200)
    check("D: quitting before any answer just leaves", "還沒答任何一首" in pg.inner_text("#modal-text") and pg.locator("#modal-actions button.primary").inner_text() == "離開")
    pg.click("#modal-actions button:not(.primary)")
    pg.tap("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000); pg.locator("#options .opt").first.tap(); pg.wait_for_timeout(200)
    pg.click("#btn-quit"); pg.wait_for_timeout(200)
    check("D: quitting after answering says the score counts what was answered", "1 首結算" in pg.inner_text("#modal-text") and pg.locator("#modal-actions button.primary").inner_text() == "結算這局", pg.inner_text("#modal-text"))
    pg.click("#modal-actions button:not(.primary)"); pg.wait_for_timeout(100)
    pg.go_back(); pg.wait_for_timeout(400)
    check("D: back during a game asks first and stays in the game", pg.locator("#game.active").count() == 1 and pg.locator("#modal").is_visible() and pg.url.startswith("file:"), pg.inner_text("#modal-title"))
    pg.go_back(); pg.wait_for_timeout(400)
    check("D: back again closes the question (繼續玩)", pg.locator("#game.active").count() == 1 and pg.locator("#modal").is_hidden())
    pg.click("#btn-quit"); pg.click("#modal-actions button.primary"); pg.wait_for_selector("#result.active", timeout=10000); close_modal(pg)
    pg.go_back(); pg.wait_for_timeout(400)
    check("D: back on the result goes to the menu", pg.locator("#home.active").count() == 1 and pg.url.startswith("file:"))
    hl = pg.evaluate("history.length")
    pg.click("#btn-start"); pg.wait_for_selector("#game.active"); ready(pg); close_modal(pg); ready(pg)
    pg.click("#btn-quit"); pg.click("#modal-actions button.primary"); pg.wait_for_selector("#home.active"); pg.wait_for_timeout(400)
    check("D: going home by a button leaves no extra back step", pg.evaluate("history.state") is None, pg.evaluate("[history.length, history.state]"))
    c.close()
    b.close()

print(f"\n{sum(r[1] for r in results)}/{len(results)} checks passed")
print("page errors:", errors or "none")
