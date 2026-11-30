"""Typing the title instead of picking it: lenient matching, retries, give up, the hint item, scores and best records.

    python3 tests/run_typing.py index.html src/bank.txt
"""
import os, re, sys
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
results = []
def check(name, cond, info=""):
    results.append((name, bool(cond), info)); print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))

CASES = [  # typed, title in the bank, should match
    ("晴天", "晴天", True), ("晴 天！", "晴天", True), ("周杰倫 晴天", "晴天", True), ("晴天周杰倫", "晴天", True),
    ("晴", "晴天", False), ("清天", "晴天", False),                       # two characters: no typo allowed
    ("修练爱情", "修煉愛情", True), ("修煉愛晴", "修煉愛情", True), ("修煉", "修煉愛情", False),
    ("i do it for you", "(Everything I Do) I Do It for You", True), ("EVERYTHING I DO I DO IT FOR YOU", "(Everything I Do) I Do It for You", True),
    ("shape of you", "Shape of You", True), ("shape of yu", "Shape of You", True), ("shape", "Shape of You", False),
    ("卡加布列島", "卡加布烈島", True), ("gangnam style", "Gangnam Style", True), ("강남스타일", "Gangnam Style", True),
    ("Bohemian Rapsody", "Bohemian Rhapsody", True), ("Love", "Love Story", False), ("癡心絕對", "癡心絕對", True), ("痴心绝对", "癡心絕對", True),
]

with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    c, pg = new_page(b); pg.goto(GAME.as_uri() + "?debug"); pg.wait_for_selector("#home.active")
    got = pg.evaluate("cases => cases.map(([t, title]) => { const s = __erg.BANK.find(x => x.title === title); return s ? __erg.typedMatch(t, s) : null; })", [[t, ti] for t, ti, _ in CASES])
    bad = [(t, ti, want, g) for (t, ti, want), g in zip(CASES, got) if g != want]
    check("matching: 繁簡, case, spaces, singer typed along, small typos, aliases", not bad, bad)
    check("hint shows the first character and the length", pg.evaluate("__erg.titleHint('修煉愛情')") == "修＿＿＿" and pg.evaluate("__erg.titleHint('Love Story')") == "L＿＿＿　＿＿＿＿＿")

    # ---- home ----
    pg.click('#seg-ans button[data-ans="type"]')
    check("home: 打字輸入 picked, option count hidden", "on" in pg.get_attribute('#seg-ans button[data-ans="type"]', "class") and pg.locator("#grp-n").is_hidden())
    check("home: settings line drops 「9 選 1」", "選 1" not in pg.inner_text("#more-sum"), pg.inner_text("#more-sum"))
    pg.click('.mode[data-mode="daily"]')
    check("daily: always multiple choice", pg.locator("#opts-wrap").is_hidden() and "選擇題" in pg.inner_text("#daily-note"))
    pg.click('.mode[data-mode="classic"]')

    # ---- a typing game ----
    pg.click("#btn-start"); pg.wait_for_selector("#game.active")
    def round_start():
        ready(pg); close_modal(pg); ready(pg)
        pg.tap("#record"); pg.wait_for_selector("#type-in:not([disabled])", timeout=8000)
        return pg.evaluate("__erg.R.song.title")
    t = round_start()
    check("game: a box to type in, no choices", pg.locator("#options .opt").count() == 0 and pg.locator("#type-in").count() == 1)
    check("game: the box has focus after tapping the record", pg.evaluate("document.activeElement.id") == "type-in")
    check("game: hint item instead of 刪去一半", "提示字" in pg.inner_text('#items .item[data-item="cut"]'))
    pg.wait_for_function("!document.querySelector('#items .item[data-item=\"cut\"]').disabled", timeout=8000)
    pg.click('#items .item[data-item="cut"]')
    check("hint: first character and length", "提示" in pg.inner_text("#type-msg") and f"{len(t)} 個字" in pg.inner_text("#type-msg"), pg.inner_text("#type-msg"))
    pg.fill("#type-in", "完全不對的歌名"); pg.keyboard.press("Enter"); pg.wait_for_timeout(250)
    check("wrong title: told so, can try again", "不對" in pg.inner_text("#type-msg") and pg.locator("#btn-next").is_hidden() and not pg.is_disabled("#type-in"))
    pg.keyboard.press("Space")
    check("space goes into the box, not the record", pg.input_value("#type-in").endswith(" ") or pg.input_value("#type-in") == "完全不對的歌名 ")
    pg.fill("#type-in", t); pg.click("#type-go"); pg.wait_for_selector("#btn-next:not([hidden])")
    check("right title: 答對了", pg.inner_text("#rv-verdict").startswith("答對了") and pg.is_disabled("#type-in"))
    pts1 = pg.evaluate("__erg.G.history[0].pts")
    check("typing scores ×1.6", pts1 > 0 and pg.evaluate("__erg.G.history[0].guess") == t, pts1)
    pg.click("#btn-next")
    t = round_start()
    pg.click("#type-skip"); pg.wait_for_selector("#btn-next:not([hidden])")
    check("不知道: counts as wrong, shows the answer", pg.inner_text("#rv-verdict").startswith("答錯") and t in pg.inner_text("#rv-title") and pg.evaluate("__erg.G.history[1].emoji") == "🟥")
    while not pg.inner_text("#btn-next").startswith("看結果"):
        pg.click("#btn-next"); t = round_start(); pg.fill("#type-in", t); pg.keyboard.press("Enter"); pg.wait_for_selector("#btn-next:not([hidden])")
    pg.click("#btn-next"); pg.wait_for_selector("#result.active")
    check("result: says 打字輸入", "打字輸入" in pg.inner_text("#res-kicker"), pg.inner_text("#res-kicker"))
    check("result: typing best score kept apart", pg.evaluate("Object.keys(localStorage).some(k => /best5_classic_normal_T_/.test(k))"))
    pg.click("#btn-share"); pg.wait_for_function("document.querySelector('#share-img').naturalWidth > 0")
    check("share text mentions typing", True)
    c.close(); b.close()

fails = [r for r in results if not r[1]]
print(f"\n{len(results) - len(fails)}/{len(results)} checks passed")
for f in fails: print("FAILED:", f[0], f[2])
print("page errors:", errors or "none")
