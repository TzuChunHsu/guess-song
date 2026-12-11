"""Cloudflare rooms after the page was in the background (phones pause a page's timers there).

    (cd cloudflare && npx wrangler dev)     then     ERG_CF=http://127.0.0.1:8787 python3 tests/run_cf_resume.py index.html src/bank.txt
Covers: timers paused for 30 s with a healthy socket → a ping, no reconnect; coming back to a socket that
no longer answers → reconnected within a few seconds (not after the 24 s silence); the room stays usable.
"""
import os, pathlib, re, shutil, sys, tempfile, time
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
sys.path.insert(0, str(KIT))
import fake_firebase as FF

CF = os.environ.get("ERG_CF", "http://127.0.0.1:8787").rstrip("/")
site = pathlib.Path(tempfile.mkdtemp()); shutil.copy(GAME, site / "index.html")
srv = FF.start(str(site))
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
URL = f"{BASE}/index.html?cf={CF}&debug"
results = []
def check(name, ok, info=""):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else "")); sys.stdout.flush()

INIT = """(() => { let v = 'visible'; Object.defineProperty(document, 'visibilityState', { get: () => v });
      Object.defineProperty(document, 'hidden', { get: () => v === 'hidden' });
      window.__setVis = x => { v = x; document.dispatchEvent(new Event('visibilitychange')); };
      const send = WebSocket.prototype.send; window.__dropPings = false;
      WebSocket.prototype.send = function(d){ if (window.__dropPings && d === 'ping') return; return send.call(this, d); }; })();"""
with sync_playwright() as p:
    b = p.chromium.launch()
    def context():
        c = b.new_context(viewport={"width": 390, "height": 844})
        c.route("https://itunes.apple.com/**", apple); c.route("https://api.deezer.com/**", deezer)
        c.route(re.compile(r"https://(audio|dz)\.mock/.*"), media); c.route(re.compile(r"https://fonts\..*"), lambda r: r.abort())
        c.add_init_script(INIT)
        return c
    c = context()

    pg = c.new_page()
    pg.on("pageerror", lambda e: errors.append(str(e)))
    sockets = []
    pg.on("websocket", lambda ws: sockets.append(ws.url) if "/ws" in ws.url else None)
    pg.clock.install()                                   # time runs as usual until fast_forward jumps it
    pg.goto(URL); open_more(pg)
    pg.click('.mode[data-mode="battle"]'); pg.fill("#mp-name", "阿明"); pg.click("#btn-start")
    pg.wait_for_selector("#lb-players .pl", timeout=30000)
    pg.wait_for_function("__erg.mp.room && __erg.mp.sub", timeout=15000)
    time.sleep(1)
    check("room open over one WebSocket", len(sockets) == 1, sockets)

    # the phone paused the page for 30 s; the socket itself is fine
    pg.clock.fast_forward("00:30")
    pg.wait_for_timeout(4000)
    check("timers paused 30 s, socket fine: a ping, no reconnect", len(sockets) == 1 and pg.locator("#mp-net").is_hidden(), len(sockets))
    pg.clock.fast_forward("00:09"); pg.wait_for_timeout(2000)
    check("...and the next regular check is happy too", len(sockets) == 1, len(sockets))

    code = pg.inner_text("#lb-code").strip()

    # back to a socket that no longer answers: reconnected within a few seconds (a second player, on a page
    # with the real clock: the installed clock above fires timers late)
    pb = context().new_page()     # its own context: the clock belongs to a context
    pb.on("pageerror", lambda e: errors.append(str(e)))
    socks_b = []
    pb.on("websocket", lambda ws: socks_b.append(ws.url) if "/ws" in ws.url else None)
    pb.goto(URL); open_more(pb)
    pb.click('.mode[data-mode="battle"]'); pb.fill("#mp-name", "小美"); pb.fill("#mp-code", code); pb.click("#mp-join")
    pb.wait_for_selector("#lb-players .pl", timeout=15000)
    pb.wait_for_function("__erg.mp.room && __erg.mp.sub", timeout=15000)
    time.sleep(1)
    pb.evaluate("__setVis('hidden')"); time.sleep(1)
    pb.evaluate("window.__dropPings = true")
    time.sleep(1.5)
    t0 = time.time()
    pb.evaluate("__setVis('visible')")
    for _ in range(100):
        if len(socks_b) >= 2: break
        pb.wait_for_timeout(100)                         # (lets Playwright deliver the page's events; time.sleep doesn't)
    took = time.time() - t0
    check("back to a silent socket: reconnected in about 5 s, not 24", len(socks_b) == 2 and took < 8, f"{len(socks_b)} sockets, {took:.1f} s")
    pb.evaluate("window.__dropPings = false")
    pb.wait_for_function("__erg.mp.room && __erg.mp.room.p && Object.keys(__erg.mp.room.p).length === 2", timeout=15000)
    check("the room is back, with both players", True)
    check("page errors: none", not errors, errors[:3])
    b.close()
print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
