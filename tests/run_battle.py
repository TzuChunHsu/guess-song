"""Online battle: three players in separate browsers on the stand-in database.

    python3 tests/run_battle.py index.html src/bank.txt
Covers: create a named room, join by name / by code / by invite link, duplicate nicknames,
difficulty and song count, synced countdown, scoring rules (speed, streak, fastest bonus,
last song double, hard-mode penalty), scoreboards that agree on every device, final ranking,
play again, leaving, and the host dropping out mid-game.
"""
import json, os, pathlib, re, shutil, sys, tempfile, time
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
sys.path.insert(0, str(KIT))
import fake_firebase as FF

site = pathlib.Path(tempfile.mkdtemp())
shutil.copy(GAME, site / "index.html")
srv = FF.start(str(site))
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
URL = f"{BASE}/index.html?fb={BASE}&debug"
# ERG_CF=http://127.0.0.1:8787: the same game on a local Cloudflare Worker (cloudflare/README.md) instead of
# the stand-in Firebase; the few checks that reach into the stand-in database read the Worker instead
CF = os.environ.get("ERG_CF", "").rstrip("/")
if CF: URL = f"{BASE}/index.html?cf={CF}&debug"
def room_write(r, code, sub=""):
    """a write to the room (or to one of its paths), on either backend"""
    if CF: return r.url.split("?")[0].endswith(f"/api/rooms/{code}" + (f"/{sub}" if sub else ""))
    return f"/rooms/{code}{'/' + sub if sub else ''}.json?print=silent" in r.url
def cf_room(code):
    import urllib.request
    with urllib.request.urlopen(f"{CF}/api/rooms/{code}", timeout=10) as r: return json.loads(r.read() or b"null")
results = []
LOCKED = []
def check(name, ok, info=""):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else "")); sys.stdout.flush()

def player(b, url=URL):
    c = b.new_context(viewport={"width": 390, "height": 844})
    c.route("https://itunes.apple.com/**", apple); c.route("https://api.deezer.com/**", deezer)
    c.route(re.compile(r"https://(audio|dz)\.mock/.*"), media); c.route(re.compile(r"https://fonts\..*"), lambda r: r.abort())
    if CF: c.add_init_script("window.__socks=[];window.WebSocket=class extends WebSocket{constructor(...a){super(...a);window.__socks.push(this)}}")
    pg = c.new_page(); pg.on("pageerror", lambda e: errors.append(str(e))); pg.goto(url); open_more(pg)
    return c, pg

def room(pg): return pg.evaluate("__erg.mp.room")
def state(pg): return pg.evaluate("(() => { const r = __erg.mp.room; return r ? r.st : null })()")
def cur_title(pg):
    return pg.evaluate("(() => { const r = __erg.mp.room; const q = r.q['n' + r.cur]; const op = (q.op || []).find(o => +o[0] === +q.s); return op ? op[1] : __erg.BANK[q.s].title })()")

def play_round(pages, picks, idx):
    """picks: list of 'right' / 'wrong' / None per page; waits for every device to finish the round."""
    for pg in pages:
        pg.wait_for_function(f"__erg.mp.room && +__erg.mp.room.cur === {idx} && __erg.mp.room.at", timeout=90000)
        pg.wait_for_function(f"__erg.R && __erg.R.mpIdx === {idx}", timeout=30000)    # the screen has caught up with the room
    title = cur_title(pages[0])
    order = []
    for pg, pick in zip(pages, picks):
        if pick is None: continue
        try: pg.wait_for_selector("#options:not(.locked)", timeout=12000)
        except Exception:
            pg.click("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)    # autoplay refused: tap
        opts = pg.locator("#options .opt .t").all_inner_texts()
        k = opts.index(title) if pick == "right" else next(i for i, t in enumerate(opts) if t != title)
        pg.locator("#options .opt").nth(k).click(); order.append(pg)
        if len(order) == 1 and len([x for x in picks if x]) > 1:     # others still answering: nothing may show
            LOCKED.append(pg.evaluate("document.querySelector('#reveal').hidden && !document.querySelector('#options .opt.correct') && !/答對|答錯|✓/.test(document.querySelector('#mp-board').textContent) && document.querySelector('#options .opt.picked') !== null"))
        time.sleep(0.6)                                 # answer one after another: speed order is known
    for pg in pages:
        pg.wait_for_function("document.querySelector('#mp-board') && !document.querySelector('#mp-board').hidden && /結束/.test(document.querySelector('#mp-board .mp-head').textContent)", timeout=60000)
    return title

def scores(pg):
    return pg.evaluate("(() => { const r = __erg.mp.room; const o = {}; for (const [id, p] of Object.entries(r.p || {})) o[p.n] = { s: +p.s || 0, c: +p.c || 0 }; return o })()")

with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=user-gesture-required"])
    # ---- host creates a named room ----
    ca, A = player(b)
    A.click('.mode[data-mode="battle"]')
    check("battle panel shows with the full settings", A.locator("#battle-wrap").is_visible() and A.locator("#grp-free").is_visible() and A.locator('#seg-time button[data-t="0"]').is_hidden())
    A.click("#btn-start"); time.sleep(.3)
    check("nickname is required", A.locator("#lobby").is_hidden() and A.evaluate("document.activeElement.id") == "mp-name")
    A.fill("#mp-name", "阿明"); A.fill("#mp-room", "測試歌房")
    A.click("#btn-start")
    A.wait_for_selector("#lobby.active", timeout=15000)
    check("no host buttons before the room loads", A.locator("#lb-start").is_hidden() or A.locator("#lb-players .pl").count() > 0)
    A.wait_for_selector("#lb-players .pl", timeout=15000)
    code = A.inner_text("#lb-code").strip()
    check("room created with a 4-letter code", bool(re.fullmatch(r"[A-Z2-9]{4}", code)), code)
    check("room name shown in lobby", "測試歌房" in A.inner_text("#lb-name"))
    check("host sees host controls", A.locator("#lb-start").is_visible() and A.locator("#lb-wait").is_hidden())
    # ---- B joins by room name, C by invite link with a duplicate nickname ----
    cb, B = player(b)
    B.click('.mode[data-mode="battle"]'); B.fill("#mp-name", "小美"); B.fill("#mp-code", "測試歌房"); B.click("#mp-join")
    B.wait_for_selector("#lobby.active", timeout=15000)
    check("join by room name", B.inner_text("#lb-code").strip() == code)
    cc, C = player(b, URL + f"&room={code}")
    check("invite opens the dedicated room form", C.inner_text("#invite-code") == code and C.locator("#home").is_hidden())
    C.click("#invite-join")
    check("invite nickname is required", C.locator("#invite-error").is_visible() and C.locator("#invite-name").evaluate("el => document.activeElement === el"))
    C.fill("#invite-name", "阿明"); C.press("#invite-name", "Enter")
    C.wait_for_selector("#lobby.active", timeout=15000); C.wait_for_selector("#lb-players .pl", timeout=15000)
    check("duplicate nickname gets a number", C.input_value("#invite-name") == "阿明2", C.input_value("#invite-name"))
    check("guest sees waiting note, no host controls", C.locator("#lb-wait").is_visible() and C.locator("#lb-start").is_hidden())
    A.wait_for_function("document.querySelectorAll('#lb-players .pl').length === 3", timeout=15000)
    check("lobby lists 3 players on the host", A.locator("#lb-players .pl").count() == 3, A.inner_text("#lb-count"))
    # wrong code
    cd, D = player(b)
    D.click('.mode[data-mode="battle"]'); D.fill("#mp-name", "路人"); D.fill("#mp-code", "QQQQ"); D.click("#mp-join"); D.wait_for_timeout(1500)
    check("unknown room is refused", D.locator("#lobby").is_hidden() and D.locator("#home").is_visible())
    cd.close()
    # ---- the host sets everything a solo game has, right in the room; guests see it ----
    check("host has the full settings panel in the room", A.evaluate("!!document.querySelector('#lb-opts-slot #opts-wrap')") and A.locator("#seg-diff").is_visible() and A.locator("#yr-a").is_visible())
    check("guests get a summary, not the controls", C.locator("#lb-host").is_hidden() and C.evaluate("!document.querySelector('#lobby #opts-wrap')"))
    check("no 'no time limit' in a battle", A.locator('#seg-time button[data-t="0"]').is_hidden())
    A.click('#tabs-by button[data-by="singer"]'); A.wait_for_timeout(300)
    check("no singer picked yet: the host's start says so", A.is_disabled("#lb-start") and "先選一位歌手" in A.inner_text("#lb-start"), A.inner_text("#lb-start"))
    A.click('#chips-cat button[data-singer="周杰倫"]')
    C.wait_for_function("/周杰倫 · 1985 至今/.test(document.querySelector('#lb-cfg').textContent)", timeout=10000)
    check("a room can play one singer; guests see who", True, C.inner_text("#lb-cfg"))
    A.click('#tabs-by button[data-by="theme"]'); A.click('#chips-cat .th-regions button[data-region="zhtv"]'); A.click('#chips-cat button[data-theme="zh-idol"]')
    C.wait_for_function("/台灣偶像劇・台劇/.test(document.querySelector('#lb-cfg').textContent)", timeout=10000)
    check("a room can play a theme", True, C.inner_text("#lb-cfg"))
    A.click('#tabs-by button[data-by="lang"]')
    for k in ("tw", "yue", "en", "kr", "jp", "ot"):
        if "on" in (A.get_attribute(f'#chips-cat button[data-cat="{k}"]', "class") or ""): A.click(f'#chips-cat button[data-cat="{k}"]')
    A.click('#yr-presets button:has-text("2000 年代")')
    A.click('#seg-diff button[data-diff="normal"]'); A.click('#seg-n button[data-n="6"]'); A.click('#seg-time button[data-t="15"]')
    A.click('#lb-rounds button[data-r="5"]')
    C.wait_for_function("/華語 · 2000 – 2009/.test(document.querySelector('#lb-cfg').textContent) && /普通 · 6 選 1 · 限時 15 秒 · 5 首/.test(document.querySelector('#lb-cfg').textContent)", timeout=10000)
    check("guests see every setting the host picked", True, C.inner_text("#lb-cfg"))
    check("hard-mode penalty rule hidden on normal", C.evaluate("document.querySelector('#lb-rules-wrong').hidden"))
    # ---- play 5 songs ----
    A.wait_for_function("__erg.G && __erg.G.queue.length >= 2", timeout=60000)
    check("host prepares songs while everyone waits in the lobby", True)
    t_start = time.time()
    with A.expect_response(lambda r: room_write(r, code, "q/n0") and r.request.method == "PUT") as question:
        with A.expect_response(lambda r: room_write(r, code) and r.request.method == "PATCH" and r.request.post_data_json.get("st") == "play") as start:
            A.click("#lb-start")
    check("room updates and question uploads succeed" + ("" if CF else " with empty response bodies"), start.value.status == question.value.status == (200 if CF else 204))
    for pg in (A, B, C): pg.wait_for_selector("#game.active", timeout=20000)
    check("everyone moves to the game", True)
    A.wait_for_function("__erg.mp.room.at", timeout=60000)
    check("first song starts counting down right after start", time.time() - t_start < 4, round(time.time() - t_start, 1))
    A.wait_for_function("Object.keys(__erg.mp.room.q || {}).length >= 3", timeout=30000)
    check("host keeps three songs written ahead", True)
    ats = [pg.evaluate("__erg.mp.room.at") for pg in (A, B, C)]
    check("same start time on every device", len(set(ats)) == 1)
    nopt = A.locator("#options .opt").count()
    check("6 choices as set in the room", nopt == 6, nopt)
    qs = A.evaluate("Object.values(__erg.mp.room.q).map(q => { const s = __erg.BANK[q.s]; return [s.cat, s.year] })")
    check("questions follow the room's categories and years", all(c == "zh" and 2000 <= y <= 2009 for c, y in qs), qs)
    check("time limit as set in the room", A.evaluate("__erg.G.tlimit") == 15)
    if A.evaluate("__erg.srvNow() < __erg.mp.room.at - 800"):
        A.click("#record"); time.sleep(.2)
        check("record can't be played before the countdown ends", A.locator("#options.locked").count() == 1)
    aid = A.evaluate("__erg.mp.pid")
    with A.expect_response(lambda r: room_write(r, code) and r.request.method == "PATCH" and f"a/n0/{aid}" in r.request.post_data_json) as answer:
        play_round([A, B, C], ["right", "right", "wrong"], 0)
    body = answer.value.request.post_data_json
    if CF: check("answer is one write, with no heartbeat or nickname (the Worker keeps presence)", answer.value.status == 200 and f"p/{aid}/hb" not in body and f"p/{aid}/n" not in body, body)
    else: check("answer updates the heartbeat in one silent write without sending a nickname", answer.value.status == 204 and body.get(f"p/{aid}/hb") == {".sv": "timestamp"} and f"p/{aid}/n" not in body)
    s1 = {n: v["s"] for n, v in scores(A).items()}
    check("song 1: fastest right answer gets the +200 bonus", s1["阿明"] > s1["小美"] >= 500 and s1["阿明"] >= 900, s1)
    check("song 1: wrong answer scores 0", s1["阿明2"] == 0)
    boardA = A.inner_text("#mp-board"); picked = C.inner_text("#options .opt.wrong .t").strip()
    check("board marks the fastest with 🥇", "🥇" in boardA, boardA.replace("\n", " | ")[:160])
    for who, pg in (("host", A), ("another player", B), ("the player", C)):
        check(f"{who} sees which wrong song was picked", f"✗ {picked}" in pg.inner_text("#mp-board").replace("\u00a0", " "), picked)
    if os.environ.get("SHOT"): A.locator("#mp-board").scroll_into_view_if_needed(); A.screenshot(path=os.environ["SHOT"])
    play_round([A, B, C], ["right", "wrong", "right"], 1)
    s2 = {n: v["s"] for n, v in scores(A).items()}
    gainA = s2["阿明"] - s1["阿明"]
    check("song 2: streak +100 on the 2nd in a row", gainA >= 500 + 100 + 200, gainA)
    play_round([A, B, C], [None, "right", "right"], 2)        # A doesn't answer: time runs out
    s3 = {n: v["s"] for n, v in scores(B).items()}
    check("song 3: not answering scores 0 and the round still ends", s3["阿明"] == s2["阿明"], (s2["阿明"], s3["阿明"]))
    play_round([A, B, C], ["right", "right", "right"], 3)
    pre = {n: v["s"] for n, v in scores(B).items()}
    A.wait_for_function("__erg.mp.room && +__erg.mp.room.cur === 4", timeout=60000)
    A.wait_for_selector("#event:not([hidden])", timeout=20000)
    check("last song is announced as double", "最後一首" in A.inner_text("#event"))
    play_round([A, B, C], ["wrong", "right", "wrong"], 4)
    post = {n: v["s"] for n, v in scores(B).items()}
    gainB = post["小美"] - pre["小美"]
    check("last song: points doubled", gainB >= 2 * (500 + 100) + 200, gainB)
    for pg in (A, B, C): pg.wait_for_selector("#result.active", timeout=30000)
    check("everyone gets the final ranking", True)
    ranks = [[n.replace("你", "").strip() for n in pg.locator("#res-board .pl .pl-name").all_inner_texts()] for pg in (A, B, C)]
    check("all devices agree on the ranking", ranks[0] == ranks[1] == ranks[2], ranks[0])
    totals = [pg.locator("#res-board .pl .pl-total").all_inner_texts() for pg in (A, B, C)]
    check("all devices agree on the scores", totals[0] == totals[1] == totals[2], totals[0])
    check("result shows my rank title", re.search(r"冠軍|第 \d 名", A.inner_text("#res-rank")) is not None, A.inner_text("#res-rank"))
    check("song list has 5 songs", A.locator("#res-list .song").count() == 5)
    check("guest's again button says back to room", "回房間" in C.inner_text("#btn-again"))
    A.screenshot(path=str(KIT / "shots" / "battle-result.png"), full_page=True)
    # ---- play again, then the host leaves in the lobby ----
    A.click("#btn-again")
    for pg in (A, B, C): pg.wait_for_selector("#lobby.active", timeout=15000)
    check("play again: everyone back in the lobby", True)
    sc = scores(A)
    check("lobby keeps everyone; scores reset when the next game starts", len(sc) == 3)
    A.click("#lb-leave"); A.wait_for_selector("#home.active", timeout=10000)
    B.wait_for_function("!document.querySelector('#lb-start').hidden", timeout=15000)
    check("host leaves: next player becomes host", B.locator("#lb-start").is_visible(), B.inner_text("#lb-players"))
    # ---- B hosts a hard game; B drops out mid-game; C takes over and finishes ----
    B.wait_for_function("!!document.querySelector('#lb-opts-slot #opts-wrap')", timeout=10000)
    check("new host's panel shows the room's settings", B.get_attribute('#seg-n button.on', "data-n") == "6" and B.get_attribute('#seg-time button.on', "data-t") == "15" and "2000" in B.inner_text("#yr-label"))
    B.click('#seg-diff button[data-diff="hard"]'); B.click('#seg-n button[data-n="9"]'); B.click('#seg-time button[data-t="10"]'); B.click('#lb-rounds button[data-r="5"]')
    C.wait_for_function("!document.querySelector('#lb-rules-wrong').hidden", timeout=10000)
    check("hard: penalty rule shown", True)
    B.click("#lb-start")
    for pg in (B, C): pg.wait_for_selector("#game.active", timeout=20000)
    check("hard = 9 choices", B.wait_for_function("document.querySelectorAll('#options .opt').length === 9", timeout=60000) is not None)
    play_round([B, C], ["right", "wrong"], 0)
    sc = scores(C)
    check("hard: wrong guess can't go below 0", sc["阿明2"]["s"] == 0, sc)
    # network blip during song 2: every live stream drops and has to reconnect
    for pg in (B, C): pg.wait_for_function("__erg.mp.room && +__erg.mp.room.cur === 1 && __erg.mp.room.at", timeout=60000)
    if CF:
        for pg in (B, C): pg.evaluate("window.__socks.forEach(s => s.close())")
    else: FF.drop_streams()
    play_round([B, C], ["right", "right"], 1)
    check("network blip: the song still finishes on both devices", True)
    # a friend joins in the middle of the game
    ce, E = player(b, URL + f"&room={code}")
    E.fill("#invite-name", "遲到的"); E.click("#invite-join")
    E.wait_for_selector("#game.active", timeout=30000)
    check("late joiner goes straight into the game", True)
    before = scores(C)["阿明2"]["s"]
    play_round([B, C, E], ["right", "wrong", "right"], 2)
    after = scores(C)["阿明2"]["s"]
    check("hard: wrong answer costs 200", after == before - 200, (before, after))
    e_score = scores(B)["遲到的"]["s"]
    check("late joiner scores", e_score > 0, e_score)
    # E reloads the page and comes back
    E.reload(); E.wait_for_selector("#invite.active")
    check("after a reload the invitation remembers the room and nickname", E.inner_text("#invite-code") == code and E.input_value("#invite-name") == "遲到的")
    E.click("#invite-join"); E.wait_for_selector("#game.active", timeout=30000)
    check("rejoin keeps the score", E.evaluate("__erg.mp.room.p[__erg.mp.pid].s") == e_score)
    cb.close()                                                  # host's phone dies
    C.wait_for_function("__erg.mp.isHost", timeout=45000)
    check("host gone: the earliest remaining player takes over", not E.evaluate("__erg.mp.isHost"))
    for i in (3, 4): play_round([C, E], ["right", "right"], i)
    for pg in (C, E): pg.wait_for_selector("#result.active", timeout=40000)
    check("game finishes after the takeover", C.locator("#res-list .song").count() == 5)
    names = [n.replace("你", "").strip() for n in E.locator("#res-board .pl .pl-name").all_inner_texts()]
    check("final ranking includes the late joiner", "遲到的" in names and "小美" in names, names)

    # Leave the settled scoreboard open, then reopen the room from each side.
    final_board = E.inner_text("#res-board")
    check("results use a five-minute idle timeout", E.evaluate("__erg.MP_PAUSE.result === 300000"))
    E.evaluate("__erg.mpSeen.input = Date.now() - 295000")
    E.wait_for_timeout(500)
    check("results stay connected before five minutes", E.evaluate("!!__erg.mp.sub && !__erg.mp.paused"))
    for pg in (C, E):
        pg.evaluate("__erg.mpSeen.input = Date.now() - 301000")
        pg.wait_for_function("__erg.mp.paused === 'result' && !__erg.mp.sub && !__erg.mp.tick", timeout=10000)
    E.click("#res-rank")
    check("a paused score stays visible without reconnecting on a tap", E.evaluate("__erg.mp.paused === 'result'") and E.inner_text("#res-board") == final_board)
    C.click("#btn-again"); C.wait_for_selector("#lobby.active", timeout=15000)
    C.wait_for_function("__erg.mp.room.st === 'lobby' && __erg.mp.isHost", timeout=15000)
    check("a paused host can return to the lobby", not C.evaluate("__erg.mp.paused"))
    eid = E.evaluate("__erg.mp.pid")
    path = ["rooms", code, "p", eid, "hb"]
    stale = int(time.time() * 1000) - 32000
    if CF:      # the Worker itself sees E's socket close and says E is gone
        C.wait_for_function("id => !__erg.mp.room.online.includes(id)", arg=eid, timeout=40000)
    else:
        with FF.LOCK:
            FF.set_at(path, stale)
            FF.notify(path)
        C.wait_for_function("([id, hb]) => __erg.mp.room.p[id].hb === hb", arg=[eid, stale], timeout=10000)
    C.click("#lb-start"); C.wait_for_selector("#game.active", timeout=15000)
    C.wait_for_function("id => __erg.mp.room.st === 'play' && !__erg.mp.room.p[id]", arg=eid, timeout=15000)
    check("scores remain visible after the host starts a new game", E.locator("#result").is_visible() and E.inner_text("#res-board") == final_board)
    new_game = C.evaluate("__erg.mp.gameKey")
    E.click("#btn-again"); E.wait_for_selector("#game.active", timeout=15000)
    check("returning from paused scores rejoins the game already in progress", E.evaluate("__erg.mp.gameKey") == new_game and E.evaluate("__erg.mp.room.p[__erg.mp.pid].n") == "遲到的")

    # ---- leaving the last player deletes the room ----
    for pg in (E, C):
        pg.click("#btn-quit"); pg.click("#modal-actions button.primary"); pg.wait_for_selector("#home.active", timeout=10000)
    time.sleep(1)
    check("room deleted when the last player leaves", (cf_room(code) if CF else FF.get_at(["rooms", code])) is None)
    if not CF: check("nothing written outside rooms/", all(path.startswith("rooms/") for m, path in FF.LOG if m != "GET"))
    check("a pick stays hidden until the song ends", bool(LOCKED) and all(LOCKED), LOCKED)
    check("page errors: none", not errors, errors[:3])
    b.close()
print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
