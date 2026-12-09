"""Connections: polling when streams are blocked (and back to the stream when they get through), and
pages that let go of their connection while nobody is looking.

    python3 tests/run_battle_connections.py index.html src/bank.txt [previous-index.html]
Covers: polling is slow and never overlaps, the stream takes over again once it works, a page in the
background or left idle in the lobby closes its stream and stops its heartbeat, it joins back when
looked at or tapped (again as a player if a new game dropped it meanwhile), and a room that closed
meanwhile is reported without leaving a stray player behind in the database.
"""
import os, pathlib, re, shutil, sys, tempfile, time
from urllib.parse import urlsplit
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
sys.path.insert(0, str(KIT))
import fake_firebase as FF
FF.KEEPALIVE["s"] = 1                    # notice closed streams quickly

site = pathlib.Path(tempfile.mkdtemp()); shutil.copy(GAME, site / "index.html")
if len(sys.argv) > 3:
    shutil.copy(sys.argv[3], site / "previous.html")
srv = FF.start(str(site))
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
URL = f"{BASE}/index.html?fb={BASE}&debug"
results = []
def check(name, ok, info=""):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else "")); sys.stdout.flush()

def player(b, url=URL):
    c = b.new_context(viewport={"width": 390, "height": 844})
    c.route("https://itunes.apple.com/**", apple); c.route("https://api.deezer.com/**", deezer)
    c.route(re.compile(r"https://(audio|dz)\.mock/.*"), media); c.route(re.compile(r"https://fonts\..*"), lambda r: r.abort())
    # let the test hide and show the page
    c.add_init_script("""(() => { let v = 'visible'; Object.defineProperty(document, 'visibilityState', { get: () => v });
      Object.defineProperty(document, 'hidden', { get: () => v === 'hidden' });
      window.__setVis = x => { v = x; document.dispatchEvent(new Event('visibilitychange')); }; })();""")
    pg = c.new_page(); pg.on("pageerror", lambda e: errors.append(str(e))); pg.goto(url); open_more(pg)
    pg.evaluate("__erg.MP_LISTEN.probeMs = 3000")
    return c, pg

def listeners(code):
    with FF.LOCK: return sum(1 for lp, _ in FF.LISTENERS if lp == ["rooms", code])
def room_gets(code):
    return sum(1 for m, p in FF.LOG if m == "GET" and p == f"rooms/{code}")

def watch_writes(pg):
    writes = []
    def record(response):
        request = response.request
        url = urlsplit(response.url)
        if request.method in ("PUT", "PATCH") and url.path.startswith("/rooms/") and url.path.endswith(".json"):
            writes.append((url.path, url.query, response.status, request.post_data_json))
    pg.on("response", record)
    return writes

def age_player(code, pid):
    path = ["rooms", code, "p", pid, "hb"]
    with FF.LOCK:
        value = int(time.time() * 1000) - 32000
        FF.set_at(path, value)
        FF.notify(path)
    return value

with sync_playwright() as p:
    b = p.chromium.launch()
    # ---- streams blocked: polling, slowly ----
    FF.NO_STREAM["on"] = True
    ca, A = player(b)
    writes = watch_writes(A)
    A.click('.mode[data-mode="battle"]'); A.fill("#mp-name", "阿明"); A.click("#btn-start")
    A.wait_for_selector("#lb-players .pl", timeout=30000)
    code = A.inner_text("#lb-code").strip()
    aid = A.evaluate("__erg.mp.pid")
    check("create retains the server timestamp response", any(x[0] == f"/rooms/{code}.json" and x[1:3] == ("", 200) for x in writes))
    path = f"/rooms/{code}/p/{aid}.json"
    A.wait_for_function("performance.now() - __erg.mp.hbAt < 100 && performance.now() > 10000", timeout=15000)
    A.wait_for_timeout(100)
    check("a standalone heartbeat sends only hb and reads the server timestamp", (path, "", 200, {"hb": {".sv": "timestamp"}}) in writes)
    hb_count = sum(x[0] == path for x in writes)
    A.wait_for_timeout(5500)
    check("modern room does not send every four seconds", sum(x[0] == path for x in writes) == hb_count)
    A.wait_for_function("__erg.mp.sub && __erg.mp.sub.polling()", timeout=15000)
    check("streams blocked: the page polls instead", True)
    FF.LOG.clear(); time.sleep(8.5)
    n = room_gets(code)
    check("lobby polling is every few seconds, not every second", 1 <= n <= 4, n)
    # ---- streams get through again: the stream takes over ----
    FF.NO_STREAM["on"] = False
    A.wait_for_function("__erg.mp.sub && !__erg.mp.sub.polling()", timeout=20000)
    check("when the stream works again it takes over from polling", listeners(code) == 1, listeners(code))
    FF.LOG.clear(); time.sleep(4.5)
    check("...and polling stops", room_gets(code) == 0, room_gets(code))
    if len(sys.argv) > 3:
        cl, L = player(b, URL.replace("index.html", "previous.html"))
        L.click('.mode[data-mode="battle"]'); L.fill("#mp-name", "舊版"); L.fill("#mp-code", code); L.click("#mp-join")
        L.wait_for_selector("#lb-players .pl", timeout=15000)
        lid = L.evaluate("__erg.mp.pid")
        A.wait_for_function("id => !!__erg.mp.room.p[id]", arg=lid, timeout=10000)
        hb_count = sum(x[0] == path for x in writes)
        A.wait_for_timeout(8800)
        check("old client stays in the room and new host uses the old four-second cadence", sum(x[0] == path for x in writes) >= hb_count + 2 and L.evaluate("!__erg.mp.isHost && __erg.mp.room.host") == aid)
        L.click("#lb-leave"); L.wait_for_selector("#home.active", timeout=10000)
        A.wait_for_function("id => !__erg.mp.room.p[id]", arg=lid, timeout=10000)
        cl.close()
    # ---- B joins; B's page goes to the background ----
    cb, B = player(b)
    bwrites = watch_writes(B)
    B.click('.mode[data-mode="battle"]'); B.fill("#mp-name", "小美"); B.fill("#mp-code", code); B.click("#mp-join")
    B.wait_for_selector("#lb-players .pl", timeout=15000)
    A.wait_for_function("document.querySelectorAll('#lb-players .pl').length === 2", timeout=15000)
    check("two pages, two connections", listeners(code) == 2, listeners(code))
    B.evaluate("__erg.MP_PAUSE.hidden = 1500"); B.evaluate("__setVis('hidden')")
    B.wait_for_function("__erg.mp.paused === 'hidden'", timeout=10000)
    time.sleep(2.5)
    check("a page left in the background lets go of its connection", listeners(code) == 1, listeners(code))
    hb = (FF.get_at(["rooms", code, "p"]) or {})
    bid = B.evaluate("__erg.mp.pid")
    bpath = f"/rooms/{code}/p/{bid}/hb.json"
    check("joining retains the server timestamp response", any(x[0] == f"/rooms/{code}/p.json" and x[1:3] == ("", 200) and x[3].get(bid, {}).get("hb") == {".sv": "timestamp"} for x in bwrites))
    hb0 = hb.get(bid, {}).get("hb"); time.sleep(5)
    check("...and stops its heartbeat", (FF.get_at(["rooms", code, "p", bid]) or {}).get("hb") == hb0)
    B.evaluate("__setVis('visible')")
    B.wait_for_function("!__erg.mp.paused && __erg.mp.room", timeout=10000)
    time.sleep(1)
    check("looking at the page again joins back", listeners(code) == 2 and B.locator("#mp-pause").is_hidden(), listeners(code))
    check("resuming an existing player writes just hb and retains its response", (bpath, "", 200, {".sv": "timestamp"}) in bwrites)
    # ---- idle in the lobby ----
    B.evaluate("__erg.MP_PAUSE.idle = 2000; __erg.mpSeen.input = Date.now() - 60000")
    B.wait_for_function("__erg.mp.paused === 'idle'", timeout=10000)
    check("left alone in the lobby: paused, with a note", B.locator("#mp-pause").is_visible(), B.inner_text("#mp-pause"))
    B.evaluate("__erg.MP_PAUSE.idle = 15 * 60000")
    B.mouse.click(200, 400)
    B.wait_for_function("!__erg.mp.paused", timeout=10000)
    check("a tap joins back", True)
    # ---- dropped by a new game while away: joins again as a player ----
    B.evaluate("__erg.MP_PAUSE.hidden = 1000"); B.evaluate("__setVis('hidden')")
    B.wait_for_function("__erg.mp.paused === 'hidden'", timeout=10000)
    stale = age_player(code, bid)
    A.wait_for_function("([id, hb]) => __erg.mp.room.p[id].hb === hb", arg=[bid, stale], timeout=10000)
    A.wait_for_function("__erg.G && __erg.G.queue.length >= 1", timeout=60000)
    A.click("#lb-start")
    A.wait_for_function("__erg.mp.room && __erg.mp.room.st === 'play'", timeout=20000)
    check("a new game drops the player who's away", bid not in (FF.get_at(["rooms", code, "p"]) or {}))
    B.evaluate("__setVis('visible')")
    for _ in range(60):
        if (FF.get_at(["rooms", code, "p", bid]) or {}).get("j"): break
        time.sleep(.25)
    check("...who joins again on return, as a full player", all(k in FF.get_at(["rooms", code, "p", bid]) for k in ("n", "j", "hb", "s", "c")), FF.get_at(["rooms", code, "p", bid]))
    # ---- the room closes while a page is away ----
    B.evaluate("__setVis('hidden')")
    B.wait_for_timeout(2500)
    check("mid-game a page in the background keeps its connection for a while", not B.evaluate("__erg.mp.paused"))
    B.evaluate("__erg.MP_PAUSE.hiddenPlay = 1000")
    B.wait_for_function("__erg.mp.paused === 'hidden'", timeout=10000)
    stale = age_player(code, bid)
    A.wait_for_function("([id, hb]) => __erg.mp.room.p[id].hb === hb", arg=[bid, stale], timeout=10000)
    A.click("#btn-quit"); A.wait_for_selector("#modal-actions button.primary", timeout=5000)
    A.click("#modal-actions button.primary")
    A.wait_for_function("!__erg.mp.code", timeout=15000)
    time.sleep(1)
    check("the last active player leaving closes the room", FF.get_at(["rooms", code]) is None, FF.get_at(["rooms", code]))
    B.evaluate("__setVis('visible')")
    B.wait_for_function("!__erg.mp.code", timeout=15000)
    time.sleep(1.5)
    check("coming back to a closed room says so", "房間已關閉" in B.inner_text("#modal"), B.inner_text("#modal")[:40])
    check("...and leaves nothing behind in the database", FF.get_at(["rooms", code]) is None, FF.get_at(["rooms", code]))
    check("page errors: none", not errors, errors[:3])
    b.close()
print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
