"""主持模式 (TV host): the host's screen goes on the TV and plays the music, everyone answers on a phone,
the host moves on with 「下一首」, may play along, and typing works on the phones.

    python3 tests/run_tv.py index.html src/bank.txt
"""
import base64, collections, os, pathlib, re, shutil, sys, tempfile, time
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_battle.py"), encoding="utf-8").read().split("with sync_playwright() as p:")[0])

MEDIA = collections.Counter()
def device(b, name, url=URL, w=390, h=844):
    c = b.new_context(viewport={"width": w, "height": h})
    c.route("https://itunes.apple.com/**", apple); c.route("https://api.deezer.com/**", deezer)
    def m(r, req=None, name=name):
        MEDIA[name] += 1; media(r)
    c.route(re.compile(r"https://(audio|dz)\.mock/.*"), m); c.route(re.compile(r"https://fonts\..*"), lambda r: r.abort())
    pg = c.new_page(); pg.on("pageerror", lambda e: errors.append(str(e))); pg.goto(url); open_more(pg)
    return c, pg

def at_round(pg, i):
    pg.wait_for_function(f"__erg.mp.room && __erg.mp.room.st === 'play' && +__erg.mp.room.cur === {i} && __erg.mp.room.at && __erg.srvNow() >= __erg.mp.room.at", timeout=90000)
    pg.wait_for_function(f"__erg.R && __erg.R.mpIdx === {i}", timeout=30000)

def answer_choice(pg, title, right):
    pg.wait_for_selector("#options:not(.locked) .opt", timeout=12000)
    opts = pg.locator("#options .opt .t").all_inner_texts()
    k = opts.index(title) if right else next(i for i, t in enumerate(opts) if t != title)
    pg.locator("#options .opt").nth(k).click()

def round_over(pg):
    pg.wait_for_function("document.querySelector('#mp-board') && !document.querySelector('#mp-board').hidden && /結束/.test(document.querySelector('#mp-board .mp-head').textContent)", timeout=60000)

with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    # ---- the TV (a laptop on the TV, landscape) opens a 主持模式 room ----
    ct, T = device(b, "tv", w=1280, h=720)
    T.click('.mode[data-mode="battle"]')
    T.click('#seg-mpm button[data-m="tv"]')
    check("home: battle offers 主持模式 and 線上對戰", T.locator("#seg-mpm button").count() == 2 and "on" in T.get_attribute('#seg-mpm button[data-m="tv"]', "class"))
    T.click("#btn-tv-help"); T.wait_for_selector("#tvhelp-modal:not([hidden])")
    check("home: casting guide opens", "螢幕鏡像輸出" in T.inner_text("#tvhelp-modal") and "Smart View" in T.inner_text("#tvhelp-modal") and "HDMI" in T.inner_text("#tvhelp-modal"))
    T.click("#tvhelp-close")
    T.fill("#mp-name", "主持人"); T.click("#btn-start"); T.wait_for_selector("#lb-players .pl", timeout=15000)
    code = T.inner_text("#lb-code").strip()
    check("lobby: TV shows the code and a QR code to join", T.locator("#lb-tv").is_visible() and T.inner_text("#lb-code2") == code
          and T.evaluate("(() => { const c = document.querySelector('#lb-qr'); const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let dark = 0; for (let i = 0; i < d.length; i += 4) if (d[i] < 60) dark++; return dark > 2000; })()"))
    check("lobby: host-plays option shown, on by default", T.locator("#lb-hp-wrap").is_visible() and T.is_checked("#lb-hp"))
    check("lobby: TV gets the wide two-column layout", T.evaluate("getComputedStyle(document.querySelector('#lobby')).display") == "grid")
    T.screenshot(path="/tmp/tv-lobby.png")
    T.uncheck("#lb-hp"); T.wait_for_function("__erg.mp.room.cfg.hp === 0", timeout=8000)
    T.click('#lb-rounds button[data-r="5"]')
    # ---- two phones join ----
    cb, B = device(b, "phoneB", URL + f"&room={code}")
    B.wait_for_timeout(500); B.fill("#mp-name", "小美"); B.click("#mp-join"); B.wait_for_selector("#lb-players .pl", timeout=15000)
    cc, C = device(b, "phoneC", URL + f"&room={code}")
    C.wait_for_timeout(500); C.fill("#mp-name", "阿傑"); C.click("#mp-join"); C.wait_for_selector("#lb-players .pl", timeout=15000)
    T.wait_for_function("document.querySelectorAll('#lb-players .pl').length === 3", timeout=15000)
    check("lobby: the host only hosts, the count is the players", "2 人" in T.inner_text("#lb-count") and "主持（不計分）" in T.inner_text("#lb-players"), T.inner_text("#lb-count"))
    B.wait_for_function("/主持模式/.test(document.querySelector('#lb-cfg').textContent)", timeout=10000)
    check("lobby: phones see it is 主持模式", "主持模式" in B.inner_text("#lb-cfg"), B.inner_text("#lb-cfg"))
    T.wait_for_function("__erg.G && __erg.G.queue.length >= 2", timeout=60000)
    MEDIA["phoneB"] = MEDIA["phoneC"] = 0
    T.click("#lb-start")
    for pg in (T, B, C): pg.wait_for_selector("#game.active", timeout=20000)
    check("game: TV and phones get their own looks", T.evaluate("document.body.classList.contains('tv-host') && document.body.classList.contains('tv-watch')") and B.evaluate("document.body.classList.contains('tv-guest')"))
    check("game: TV uses two columns", T.evaluate("getComputedStyle(document.querySelector('#game')).display") == "grid")

    # ---- round 1: phones answer, TV reveals, nothing moves on until the host says so ----
    at_round(B, 0)
    title = cur_title(B)
    T.wait_for_timeout(400); T.screenshot(path="/tmp/tv-play.png"); B.screenshot(path="/tmp/phone-play.png")
    answer_choice(B, title, True); time.sleep(.5); answer_choice(C, title, False)
    for pg in (T, B, C): round_over(pg)
    T.wait_for_timeout(500); T.screenshot(path="/tmp/tv-reveal.png"); B.screenshot(path="/tmp/phone-reveal.png")
    check("round: TV reveals the answer", T.inner_text("#rv-verdict") == "答案揭曉" and title in T.inner_text("#rv-title"))
    check("round: TV board has both players, not the host", "小美" in T.inner_text("#mp-board") and "阿傑" in T.inner_text("#mp-board") and "主持人" not in T.inner_text("#mp-board"), T.inner_text("#mp-board"))
    check("round: host gets 「下一首」", T.locator("#btn-next").is_visible() and "下一首" in T.inner_text("#btn-next"))
    check("round: phones wait for the host", "主持人" in B.inner_text("#mp-board .mp-head"), B.inner_text("#mp-board .mp-head"))
    time.sleep(6.5)
    check("round: no automatic next song in 主持模式", T.evaluate("+__erg.mp.room.cur") == 0)
    sc = scores(T)
    check("round: right answer scored, host scores nothing", sc["小美"]["s"] > 0 and sc["阿傑"]["s"] == 0 and sc["主持人"]["s"] == 0, sc)
    T.click("#btn-next")

    # ---- round 2: the host lets everyone hear more; later answers score less ----
    at_round(B, 1)
    title = cur_title(B)
    T.wait_for_function("!document.querySelector('#btn-extend').disabled", timeout=15000)
    T.click("#btn-extend")
    B.wait_for_function("/聽長一點/.test(document.querySelector('#status-text').textContent)", timeout=8000)
    check("extend: phones are told the song now scores less", "×0.6" in B.inner_text("#status-text"), B.inner_text("#status-text"))
    answer_choice(B, title, True); answer_choice(C, title, True)
    round_over(T)
    check("extend: the later answers carry the lower score", B.evaluate("__erg.G.history[1].ok && __erg.R.penalty === 1"))
    for i in range(2, 5):
        T.click("#btn-next")
        at_round(B, i); title = cur_title(B)
        answer_choice(B, title, True); answer_choice(C, title, i % 2 == 0)
        round_over(T)
    check("last song: button says 看最後排名", "最後排名" in T.inner_text("#btn-next"))
    T.click("#btn-next")
    for pg in (T, B, C): pg.wait_for_selector("#result.active", timeout=30000)
    check("phones never loaded any music", MEDIA["phoneB"] == 0 and MEDIA["phoneC"] == 0, dict(MEDIA))
    check("final: TV shows the winner and the standings", T.inner_text("#res-rank").startswith("🏆 小美") and T.locator("#res-board .pl").count() == 2, T.inner_text("#res-rank"))
    check("final: phones show their own place", B.inner_text("#res-rank") == "冠軍！🏆" and C.inner_text("#res-rank") == "第 2 名", B.inner_text("#res-rank") + " / " + C.inner_text("#res-rank"))
    # ---- share cards after a battle ----
    for name, pg in (("tv", T), ("player", B)):
        pg.click("#btn-share"); pg.wait_for_function("document.querySelector('#share-img').naturalWidth > 0", timeout=15000)
        ok = pg.evaluate("[document.querySelector('#share-img').naturalWidth, document.querySelector('#share-img').naturalHeight]") == [1080, 1350]
        data = pg.evaluate("fetch(document.querySelector('#share-img').src).then(r => r.blob()).then(b => new Promise(res => { const f = new FileReader(); f.onload = () => res(f.result.split(',')[1]); f.readAsDataURL(b); }))")
        open(f"/tmp/share-battle-{name}.png", "wb").write(base64.b64decode(data))
        check(f"share: {name} gets a battle picture", ok)
        pg.click("#share-close")

    # ---- game 2: the host plays along; the TV never shows the host's pick ----
    T.click("#btn-again"); T.wait_for_selector("#lobby.active", timeout=15000)
    for pg in (B, C): pg.wait_for_selector("#lobby.active", timeout=15000)            # the phones follow the room back
    T.check("#lb-hp"); T.wait_for_function("__erg.mp.room.cfg.hp === 1", timeout=8000)
    T.wait_for_function("document.querySelectorAll('#lb-players .pl').length === 3 && /3 人/.test(document.querySelector('#lb-count').textContent)", timeout=15000)
    check("lobby: host playing counts as a player", "3 人" in T.inner_text("#lb-count"), T.inner_text("#lb-count"))
    T.wait_for_function("!document.querySelector('#lb-start').disabled", timeout=60000)
    T.click("#lb-start")
    at_round(T, 0)
    title = cur_title(T)
    T.wait_for_function("!document.querySelector('#options').classList.contains('locked')", timeout=15000)
    answer_choice(T, title, True)
    check("host plays: the TV doesn't mark the host's pick", T.locator("#options .opt.picked").count() == 0 and "房主已作答" in T.inner_text("#status-text"))
    answer_choice(B, title, False); answer_choice(C, title, True)
    round_over(T)
    sc = scores(T)
    check("host plays: host scored like a player", sc["主持人"]["s"] > 0 and T.locator("#mp-board .pl").count() == 3, sc)
    T.click("#btn-quit"); T.click("#modal-actions button.primary")
    for pg in (B, C): pg.wait_for_function("__erg.mp.room && __erg.mp.room.host !== undefined", timeout=5000)
    ct.close()
    # ---- game 3: typing on the phones (a new TV room) ----
    ct, T = device(b, "tv2", w=1280, h=720)
    T.click('.mode[data-mode="battle"]'); T.click('#seg-mpm button[data-m="tv"]'); T.click('#seg-ans button[data-ans="type"]')
    T.fill("#mp-name", "主持人"); T.fill("#mp-room", ""); T.click("#btn-start"); T.wait_for_selector("#lb-players .pl", timeout=15000)
    code = T.inner_text("#lb-code").strip()
    check("typing room: host can't play along", T.is_disabled("#lb-hp") and "打字" in T.inner_text("#lb-hp-note"))
    cd, D = device(b, "phoneD", URL + f"&room={code}")
    D.wait_for_timeout(500); D.fill("#mp-name", "小華"); D.click("#mp-join"); D.wait_for_selector("#lb-players .pl", timeout=15000)
    T.click('#lb-rounds button[data-r="5"]')
    T.wait_for_function("!document.querySelector('#lb-start').disabled", timeout=60000)
    T.click("#lb-start")
    at_round(D, 0)
    title = cur_title(D)
    D.wait_for_selector("#type-in:not([disabled])", timeout=12000)
    D.screenshot(path="/tmp/phone-type.png")
    check("typing: the phone gets a box to type in", D.locator("#options .opt").count() == 0)
    D.fill("#type-in", "這不是歌名"); D.keyboard.press("Enter"); D.wait_for_timeout(300)
    check("typing: a wrong title can be tried again", "不對" in D.inner_text("#type-msg") and not D.is_disabled("#type-in"))
    D.fill("#type-in", title); D.keyboard.press("Enter")
    round_over(T)
    check("typing: the right title scores", scores(T)["小華"]["s"] > 0 and "✓" in T.inner_text("#mp-board"), T.inner_text("#mp-board"))
    check("typing: the TV shows no input to type in", T.is_disabled("#type-in") if T.locator("#type-in").count() else True)
    # ---- leaving the room and playing solo: nothing from the battle may stay on screen ----
    clean = "(() => { const b = document.body.classList; return document.querySelector('#mp-board').hidden && !b.contains('tv-host') && !b.contains('tv-guest') && !b.contains('tv-watch') && !__erg.mp.code && !getComputedStyle(document.querySelector('#game')).gridTemplateAreas.includes('event board'); })()"   # the TV's big-screen grid is gone (a computer screen has its own two columns)
    for name, pg, mode in (("phone", D, "classic"), ("TV", T, "stage")):
        pg.click("#btn-quit"); pg.click("#modal-actions button.primary"); pg.wait_for_selector("#home.active")
        pg.click(f'.mode[data-mode="{mode}"]'); pg.click('#seg-ans button[data-ans="choice"]'); pg.click("#btn-start"); pg.wait_for_selector("#game.active")
        pg.wait_for_timeout(400); close_modal(pg)
        check(f"after leaving: {name} plays solo with no battle board, look or room left", pg.evaluate(clean) and pg.locator("#items").is_visible() and pg.locator("#btn-next").is_hidden(),
              pg.evaluate("[document.querySelector('#mp-board').hidden, document.body.className, __erg.mp.code]"))
    b.close()

fails = [r for r in results if not r]
print(f"\n{len(results) - len(fails)}/{len(results)} checks passed")
print("page errors:", errors or "none")
srv.shutdown()
