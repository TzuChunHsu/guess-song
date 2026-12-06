import os
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
O = "/home/claude/work/ux/"
def ctx(b, w=390, h=844, mobile=True, q=""):
    c = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=mobile, has_touch=mobile)
    c.route("https://itunes.apple.com/**", apple); c.route("https://api.deezer.com/**", deezer)
    c.route(re.compile(r"https://(audio|dz)\.mock/.*"), media); c.route(re.compile(r"https://fonts\..*"), lambda r: r.abort())
    c.route(re.compile(r"https://.*firebase.*"), lambda r: r.abort())
    pg = c.new_page(); pg.on("pageerror", lambda e: errors.append(str(e))); pg.goto(GAME.as_uri() + "?debug" + q); pg.wait_for_selector("#home.active"); pg.wait_for_timeout(700); return c, pg
def shot(pg, n): pg.screenshot(path=O + n + ".png")
def play_one(pg, k=0):
    ready(pg); close_modal(pg); ready(pg)
    pg.tap("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000); pg.locator("#options .opt").nth(k).tap(); pg.wait_for_timeout(250)
with sync_playwright() as p:
    b = p.chromium.launch()
    c, pg = ctx(b, 375, 812)
    pg.click('#tabs-by button[data-by="theme"]'); pg.wait_for_timeout(200); pg.locator("#tabs-by").scroll_into_view_if_needed(); shot(pg, "20_theme375")
    pg.click('.th-regions button[data-region="score"]'); pg.wait_for_timeout(200); shot(pg, "21_theme_other")
    pg.click('#tabs-by button[data-by="lang"]'); pg.evaluate("scrollTo(0,0)")
    pg.click("#btn-start"); pg.wait_for_selector("#game.active"); play_one(pg); pg.wait_for_timeout(300)
    pg.click("#btn-quit"); pg.wait_for_timeout(400); shot(pg, "22_quit")
    pg.click("#modal button:has-text('繼續玩')"); pg.wait_for_timeout(200)
    for i in range(9):
        pg.click("#btn-next"); play_one(pg, i % 3)
    pg.click("#btn-next"); pg.wait_for_selector("#result.active", timeout=15000); close_modal(pg); pg.wait_for_timeout(1200)
    shot(pg, "23_result"); pg.evaluate("scrollTo(0, 700)"); pg.wait_for_timeout(300); shot(pg, "24_result2")
    pg.evaluate("scrollTo(0, 99999)"); pg.wait_for_timeout(300); shot(pg, "25_result3")
    c.close()
    c, pg = ctx(b, q="&lang=zh,tw&ans=type&mode=survival")
    shot(pg, "26_link")
    pg.click("#btn-start"); pg.wait_for_selector("#game.active"); ready(pg); close_modal(pg); ready(pg)
    pg.tap("#record"); pg.wait_for_timeout(1500); shot(pg, "27_typing")
    c.close()
    b.close()
print(errors)
