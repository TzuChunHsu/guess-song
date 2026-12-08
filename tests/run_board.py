"""Daily challenge leaderboard on the stand-in database.

    python3 tests/run_board.py index.html src/bank.txt
"""
import os, pathlib, re, shutil, sys, tempfile, time
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
sys.path.insert(0, str(KIT))
import fake_firebase as FF

site = pathlib.Path(tempfile.mkdtemp()); shutil.copy(GAME, site / "index.html")
srv = FF.start(str(site))
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
URL = f"{BASE}/index.html?fb={BASE}&debug"
results = []
def check(name, ok, info=""):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else "")); sys.stdout.flush()

def player(b):
    c = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    c.route("https://itunes.apple.com/**", apple); c.route("https://api.deezer.com/**", deezer)
    c.route(re.compile(r"https://(audio|dz)\.mock/.*"), media); c.route(re.compile(r"https://fonts\..*"), lambda r: r.abort())
    c.add_init_script("window.__last=null;const op=HTMLMediaElement.prototype.play;HTMLMediaElement.prototype.play=function(){if(this.src.indexOf('mock')>0||this.src.startsWith('blob:')&&this.duration>1)window.__last=this;return op.call(this)};")
    pg = c.new_page(); pg.on("pageerror", lambda e: errors.append(str(e))); pg.goto(URL); return c, pg

def play_daily(pg, right):
    pg.click('.mode[data-mode="daily"]'); pg.click("#btn-start")
    for i in range(5):
        answer_song(pg, correct=(i < right)); pg.click("#btn-next")
    pg.wait_for_selector("#result.active", timeout=20000)

with sync_playwright() as p:
    b = p.chromium.launch()
    c1, A = player(b)
    A.click('.mode[data-mode="daily"]')
    A.wait_for_selector("#home-daily-board:not([hidden])", timeout=10000)
    check("home shows today's board (empty)", "還沒有人上榜" in A.inner_text("#home-daily-board"))
    play_daily(A, 4)
    check("result offers to post the score", A.locator("#daily-board-wrap").is_visible() and A.locator("#daily-submit").is_visible())
    A.fill("#daily-name", "阿明"); A.click("#btn-daily-submit")
    A.wait_for_function("document.querySelector('#daily-board').textContent.includes('阿明')", timeout=10000)
    check("posted score appears on the board", "阿明" in A.inner_text("#daily-board"))
    check("post box hides after posting", A.locator("#daily-submit").is_hidden())
    score_a = int(A.inner_text("#res-score").replace(",", "") or 0)
    c2, B = player(b)
    play_daily(B, 5)
    B.fill("#daily-name", "小美"); B.click("#btn-daily-submit")
    B.wait_for_function("document.querySelector('#daily-board').textContent.includes('小美')", timeout=10000)
    rows = B.locator("#daily-board .pl .pl-name").all_inner_texts()
    check("board is sorted by score", [r.replace("你", "") for r in rows] == ["小美", "阿明"], rows)
    check("my row is highlighted", B.locator("#daily-board .pl.me").count() == 1)
    # one try a day: no 再玩一局, and Start on the home screen says to come back tomorrow
    check("one try a day: the result has no 再玩一局", B.locator("#btn-again").is_hidden())
    B.click("#btn-home"); B.wait_for_selector("#home.active")
    check("one try a day: Start says it's been played today", "明天再來" in B.inner_text("#btn-start"), B.inner_text("#btn-start"))
    B.click("#btn-start"); B.wait_for_timeout(400)
    check("one try a day: tapping it says so and doesn't start", "一天只能玩一次" in B.inner_text("#toast-top") and B.locator("#home.active").count() == 1, B.inner_text("#toast-top"))
    B.goto(URL + "&daily"); B.wait_for_selector("#home.active")
    B.click("#btn-start"); B.wait_for_timeout(300)
    check("one try a day: a daily link the same day doesn't start it either", B.locator("#home.active").count() == 1 and "明天再來" in B.inner_text("#btn-start"))
    # leaving halfway still uses up the day
    c4, D = player(b)
    D.click('.mode[data-mode="daily"]'); D.click("#btn-start")
    answer_song(D, correct=True); D.wait_for_timeout(300)
    D.reload(); D.wait_for_selector("#home.active"); D.click('.mode[data-mode="daily"]')
    check("one try a day: closing the page halfway counts as the try", "明天再來" in D.inner_text("#btn-start") and "今日 1/5 · 沒玩完" in D.inner_text("#best-daily"), D.inner_text("#best-daily"))
    D.click("#btn-start"); D.wait_for_timeout(300)
    check("one try a day: ...so it can't start again", D.locator("#home.active").count() == 1)
    c4.close()
    c5, E = player(b)
    E.click('.mode[data-mode="daily"]'); E.click("#btn-start"); E.wait_for_selector("#game.active"); E.wait_for_timeout(500)
    E.click("#btn-quit"); E.click("#modal-actions button.primary"); E.wait_for_selector("#home.active")
    check("one try a day: leaving before the first song doesn't use it up", "明天再來" not in E.inner_text("#btn-start") and "今天還沒玩" in E.inner_text("#best-daily"))
    c5.close()
    day = next(iter(FF.get_at(["daily"]) or {}), "")
    keys = list((FF.get_at(["daily", day]) or {}).keys())
    check("one entry per device per day", len(keys) == 2, keys)
    check("the player count went up once per entry", FF.get_at(["dailyN", day]) == 2, FF.get_at(["dailyN", day]))
    import urllib.request, urllib.error, urllib.parse, json
    def http(method, path, body=None, query=""):
        req = urllib.request.Request(f"{BASE}/{path}.json" + (("?" + query) if query else ""), method=method,
                                     data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(req) as r: return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e: return e.code, None
    q = lambda **kw: "&".join(f"{k}={urllib.parse.quote(json.dumps(v))}" for k, v in kw.items())
    # a forged write over someone else's entry is refused by the rules
    check("entries can't be overwritten", http("PUT", f"daily/{day}/{keys[0]}", {"n": "x", "s": 1, "c": 0, "k": 10, "ts": 1})[0] == 401)
    check("a score that doesn't match its sort key is refused",
          http("PATCH", "", {f"daily/{day}/dzzzzzzzzz1": {"n": "x", "s": 100, "c": 1, "k": 99999, "ts": 1}, f"dailyN/{day}": 3})[0] == 401)
    check("the count can't be raised by more than one", http("PUT", f"dailyN/{day}", 10)[0] == 401)
    check("the whole board can't be downloaded", http("GET", f"daily/{day}")[0] == 401 and http("GET", "daily")[0] == 401)
    check("...nor more than the top 10 at once", http("GET", f"daily/{day}", query=q(orderBy="k", limitToLast=50))[0] == 401)
    check("old pages' board: one day only", http("GET", "board", query=q(orderBy="$key", startAt="", endAt="~"))[0] == 401
          and http("GET", "board", query=q(orderBy="$key", startAt=day + "_", endAt=day + "_~"))[0] == 200)
    # a busy day: 30 more players, most of them above 小美 and 阿明
    for i in range(30):
        st, n = http("GET", f"dailyN/{day}")
        sc = 19000 - i * 10
        assert http("PATCH", "", {f"daily/{day}/dseed{i:06d}": {"n": f"玩家{i}", "s": sc, "c": 5, "k": sc * 10 + 5, "ts": 1}, f"dailyN/{day}": (n or 0) + 1})[0] == 200
    FF.LOG.clear()
    c3, C = player(b)
    C.click('.mode[data-mode="daily"]')
    C.wait_for_function("document.querySelector('#home-daily-board').textContent.includes('32 人')", timeout=10000)
    check("home shows the top 5 and the day's player count", C.locator("#home-daily-board .pl").count() == 5 and "32 人" in C.inner_text("#home-daily-board"), C.inner_text("#home-daily-board")[:80])
    gets = [x for x in FF.LOG if x[0] == "GET" and x[1].startswith("daily/")]
    check("only the top of the board is asked for", gets == [("GET", f"daily/{day}")], gets)
    B.click('.mode[data-mode="daily"]'); B.evaluate("__erg.daily.cache = {}")
    B.reload(); B.wait_for_selector("#home.active"); B.click('.mode[data-mode="daily"]')
    B.wait_for_function("document.querySelector('#home-daily-board .pl.me')", timeout=10000)
    me = B.inner_text("#home-daily-board .pl.me")
    check("a player outside the top 10 still sees their own place", me.startswith("31") and "小美" in me, me)
    c3.close()
    check("page errors: none", not errors, errors[:3])
    b.close()
print(f"\n{sum(results)}/{len(results)} checks passed")
