"""Daily challenge leaderboard on the stand-in database.

    python3 tests/run_board.py index.html src/bank.txt
"""
import json, os, pathlib, re, shutil, sys, tempfile, time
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

def player(b, clock=False):
    c = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    c.route("https://itunes.apple.com/**", apple); c.route("https://api.deezer.com/**", deezer)
    c.route(re.compile(r"https://(audio|dz)\.mock/.*"), media); c.route(re.compile(r"https://fonts\..*"), lambda r: r.abort())
    c.add_init_script("window.__last=null;const op=HTMLMediaElement.prototype.play;HTMLMediaElement.prototype.play=function(){if(this.src.indexOf('mock')>0||this.src.startsWith('blob:')&&this.duration>1)window.__last=this;return op.call(this)};")
    pg = c.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    if clock: pg.clock.install()
    pg.goto(URL); return c, pg

def board_gets():
    return [path for method, path in FF.LOG if method == "GET" and path.startswith("daily/")]

def play_daily(pg, right):
    pg.click('.mode[data-mode="daily"]'); pg.click("#btn-start")
    for i in range(5):
        answer_song(pg, correct=(i < right)); pg.click("#btn-next")
    pg.wait_for_selector("#result.active", timeout=20000)

with sync_playwright() as p:
    b = p.chromium.launch()
    c1, A = player(b, clock=True)
    daily_mode = '.mode[data-mode="daily"]'
    board_route = re.compile(re.escape(BASE) + r"/daily/\d+\.json\?")
    check("the ordinary home page doesn't preload the board", board_gets() == [] and A.locator("#home-daily-wrap").is_hidden())
    A.click(daily_mode)
    A.wait_for_function("document.querySelector('#home-daily-board').textContent.includes('還沒有人上榜')")
    check("home shows today's board (empty)", "還沒有人上榜" in A.inner_text("#home-daily-board"))
    A.click("#btn-home-daily-refresh"); A.click(daily_mode)
    check("repeated mode clicks and manual refresh share the five-second cooldown", len(board_gets()) == 1, board_gets())
    play_daily(A, 4)
    check("result offers to post the score", A.locator("#daily-board-wrap").is_visible() and A.locator("#daily-submit").is_visible())
    check("result displays the existing board without another board read", len(board_gets()) == 1 and "還沒有人上榜" in A.inner_text("#daily-board"))

    A.fill("#daily-name", "阿明")
    A.route(f"{BASE}/.json", lambda r: r.fulfill(status=503), times=1)
    A.click("#btn-daily-submit")
    A.wait_for_function("!document.querySelector('#btn-daily-submit').disabled")
    check("a failed score upload leaves the form open and doesn't refresh", A.locator("#daily-submit").is_visible() and len(board_gets()) == 1)

    # Hold the pre-upload snapshot so it arrives after the write succeeds.
    held = []
    A.route(board_route, lambda r: held.append((r, r.fetch())), times=1)
    A.wait_for_timeout(5000)
    A.click("#btn-daily-refresh")
    A.wait_for_function("document.querySelector('#daily-board').getAttribute('aria-busy') === 'true'")
    A.click("#btn-daily-submit")
    A.wait_for_selector("#daily-submit", state="hidden", timeout=10000)
    check("successful upload waits for the pending board read", len(held) == 1 and len(board_gets()) == 2 and A.locator("#btn-daily-refresh").is_disabled(), board_gets())
    route, stale = held.pop()
    route.fulfill(response=stale)
    A.wait_for_function("document.querySelector('#daily-board').textContent.includes('阿明')", timeout=10000)
    check("posted score appears after exactly one forced read", len(board_gets()) == 3 and "阿明" in A.inner_text("#daily-board"), board_gets())
    check("post box hides after posting", A.locator("#daily-submit").is_hidden())

    dk = A.evaluate("__erg.todayKey()")
    daily_id = A.evaluate("JSON.parse(localStorage.getItem('erg_devId'))")
    own = FF.get_at(["daily", dk.replace("-", ""), daily_id])
    rank = {"date": dk, "source": BASE, "status": "provisional", "asOf": own["ts"], "total": 1106,
            "ranks": [[own["k"] + 10, 1], [own["k"] - 10, 238]]}
    rank_url = re.compile(re.escape(BASE) + r"/rankings/\d{8}\.json$")
    rank_requests = []
    def serve_rank(route):
        rank_requests.append(route.request.url)
        if route.request.url.endswith(dk.replace("-", "") + ".json"):
            route.fulfill(json=rank)
        else:
            route.fulfill(status=404)
    A.route(rank_url, serve_rank)
    check("after posting there is no automatic personal rank request", not rank_requests and len(board_gets()) == 3 and A.locator("#btn-result-daily-rank").is_visible())
    personal = A.locator("#result-daily-rank-info")
    button = A.locator("#btn-result-daily-rank")
    size = button.bounding_box()
    check("result presents a full-width, large ranking action on mobile", size["height"] >= 56 and size["width"] >= 280 and personal.is_hidden(), size)
    def rank_message(text):
        button.click()
        A.wait_for_function("text => !document.querySelector('#btn-result-daily-rank').disabled && document.querySelector('#result-daily-rank-info').textContent.includes(text)", arg=text)
        return personal.inner_text()

    message = rank_message("即時排名")
    check("a fresh top 10 result reuses the existing leaderboard read", "第 1 名" in message and len(board_gets()) == 3 and not rank_requests, message)
    A.clock.fast_forward(5001)
    message = rank_message("預估排名")
    check("a new middle-ranked score gets an estimate between score groups without another leaderboard read",
          "約第 238 名" in message and "前 21.50%" in message and "參考 1,106 人" in message and "快照" not in message and len(board_gets()) == 4, message)
    rank["ranks"][1][0] = own["k"]
    message = rank_message("預估排名")
    check("an equal score uses the same estimated rank", "約第 238 名" in message and len(board_gets()) == 4)

    rank["ranks"] = [[own["k"], 42]]
    message = rank_message("即時排名")
    query = urllib.parse.parse_qs(FF.READS[-1]["query"])
    check("an estimated top 100 rank is confirmed in one query for strictly better scores",
          "第 1 名" in message and len(board_gets()) == 5
          and query == {"orderBy": ['"k"'], "limitToFirst": ["100"], "startAfter": [str(own["k"])]}, query)
    rank_message("即時排名")
    check("rechecking within the cooldown reuses the personal score and rank lookup", len(board_gets()) == 5)

    A.clock.fast_forward(5001)
    limit_urls = []
    def full_rank_window(route):
        limit_urls.append(route.request.url)
        route.fulfill(json={f"player{i}": {"k": own["k"] + 1} for i in range(100)})
    A.route(lambda url: url.startswith(f"{BASE}/daily/") and "startAfter=" in url, full_rank_window, times=1)
    message = rank_message("預估排名")
    check("a full query window keeps the estimated rank instead of claiming an exact rank", "約第 42 名" in message and len(limit_urls) == 1)

    rank["asOf"] += 1
    rank["total"] = 265
    message = rank_message("當時排名")
    check("a published provisional rank shows the actual score, position, total and percentage together",
          all(value in message for value in (f"{own['s']:,} 分", "第 42 名", "265 人", "前 15.85%")) and len(board_gets()) == 5, message)
    rank["status"] = "final"
    A.click("#btn-home")
    A.click("#home-daily-rank button")
    A.wait_for_function("document.querySelector('#home-daily-rank-info').textContent.includes('最終排名')")
    check("final rank can be seen from the home challenge panel", "前 15.85%" in A.inner_text("#home-daily-rank-info"))
    rank["asOf"] = own["ts"]
    A.click("#home-daily-rank button")
    A.wait_for_function("document.querySelector('#home-daily-rank-info').textContent.includes('截止後提交')")
    check("late scores are excluded from final results even if a matching score exists", "未列入最終排名" in A.inner_text("#home-daily-rank-info") and len(board_gets()) == 5)
    A.fill("#daily-rank-date", "2020-01-01")
    A.click("#home-daily-rank button")
    A.wait_for_function("document.querySelector('#home-daily-rank-info').textContent.includes('還在準備中')")
    check("an unpublished date doesn't read the personal Firebase record", len(board_gets()) == 5 and rank_requests[-1].endswith("20200101.json"))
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
    before_link = board_gets()
    B.goto(URL + "&daily"); B.wait_for_selector("#home.active")
    check("the daily link selects the mode without preloading the board", B.locator(daily_mode).get_attribute("aria-checked") == "true" and board_gets() == before_link)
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
    import urllib.request, urllib.error, urllib.parse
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
    c3, C = player(b, clock=True)
    requests = []
    C.on("request", lambda req: requests.append(req) if board_route.match(req.url) else None)
    C.click(daily_mode)
    C.wait_for_function("document.querySelector('#home-daily-board').textContent.includes('32 人')", timeout=10000)
    check("home shows the top 10 and the day's player count", C.locator("#home-daily-board .pl").count() == 10 and "32 人" in C.inner_text("#home-daily-board"), C.inner_text("#home-daily-board")[:80])
    check("the board uses one bounded REST read", board_gets() == [f"daily/{day}"] and len(requests) == 1
          and requests[0].method == "GET" and requests[0].resource_type == "fetch"
          and urllib.parse.parse_qs(urllib.parse.urlsplit(requests[0].url).query) == {"orderBy": ['"k"'], "limitToLast": ["10"]})
    C.clock.fast_forward(60000); C.click("#btn-sfx")
    check("no periodic polling or fetch on home re-render", board_gets() == [f"daily/{day}"])
    C.route(board_route, lambda r: r.fulfill(status=503), times=1)
    C.click("#btn-home-daily-refresh")
    C.wait_for_function("document.querySelector('#home-daily-board').textContent.includes('更新失敗')")
    check("a failed refresh keeps the last loaded board", C.locator("#home-daily-board .pl").count() == 10)
    C.clock.fast_forward(5000)
    C.click("#btn-home-daily-refresh")
    C.wait_for_function("!document.querySelector('#btn-home-daily-refresh').disabled")
    check("manual refresh makes a new request after cooldown", board_gets() == [f"daily/{day}"] * 2 and len(requests) == 3 and "更新失敗" not in C.inner_text("#home-daily-board"))
    FF.LOG.clear()
    B.click(daily_mode)
    B.wait_for_function("document.querySelector('#home-daily-board').textContent.includes('你的成績已提交')", timeout=10000)
    check("players outside the top 10 get a submission status with no extra rank query", board_gets() == [f"daily/{day}"] and B.locator("#home-daily-board .pl.me").count() == 0)
    c3.close()
    check("page errors: none", not errors, errors[:3])
    b.close()
print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
