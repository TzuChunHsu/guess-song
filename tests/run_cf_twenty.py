"""A full Cloudflare room, each player in their own browser, at whatever limit the Worker says (production: 20):
the lobby shows that limit, that many pages join by the invitation link, one more is turned away with the
limit, and all of them play a five-song game to the end with the same ranking on every device. All pages share one address, as a family or a class would,
so the Worker's per-address request limit is in the test too.

    (cd cloudflare && npx wrangler dev --local --env production --var MAX_ROOM_PLAYERS:20)
    ERG_CF=http://127.0.0.1:8787 python3 tests/run_cf_twenty.py index.html src/bank.txt
"""
import json, os, re, sys, time, urllib.request
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_battle.py"), encoding="utf-8").read().split("with sync_playwright() as p:")[0])
assert CF, "set ERG_CF to a local Worker started with MAX_ROOM_PLAYERS:20"
with urllib.request.urlopen(CF + "/health", timeout=10) as r: health = json.loads(r.read())
N = int(health.get("maxRoomPlayers") or 0)    # the page must follow the Worker, not a number of its own
check(f"the Worker takes {N} players a room", N >= 2, health)

statuses = []
def watch(pg):
    pg.on("response", lambda r: statuses.append((r.status, r.request.method, r.url.split("?")[0])) if "/api/rooms/" in r.url else None)

def answer_round(pages, idx):
    """every page answers (two in three right), then waits until every device shows the round as over"""
    for pg in pages:
        pg.wait_for_function(f"__erg.mp.room && +__erg.mp.room.cur === {idx} && __erg.mp.room.at", timeout=120000)
        pg.wait_for_function(f"__erg.R && __erg.R.mpIdx === {idx}", timeout=60000)
    title = cur_title(pages[0])
    for i, pg in enumerate(pages):
        try: pg.wait_for_selector("#options:not(.locked)", timeout=20000)
        except Exception:
            pg.click("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=15000)    # autoplay refused: tap
        opts = pg.locator("#options .opt .t").all_inner_texts()
        right = (i + idx) % 3 != 0
        k = opts.index(title) if right else next(j for j, t in enumerate(opts) if t != title)
        pg.locator("#options .opt").nth(k).click()
    for pg in pages:
        pg.wait_for_function("document.querySelector('#mp-board') && !document.querySelector('#mp-board').hidden && /結束/.test(document.querySelector('#mp-board .mp-head').textContent)", timeout=120000)

with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=user-gesture-required"])
    t0 = time.time()
    ch, H = player(b); watch(H)
    H.click('.mode[data-mode="battle"]'); H.fill("#mp-name", "房主"); H.click("#btn-start")
    H.wait_for_selector("#lb-players .pl", timeout=20000)
    code = H.inner_text("#lb-code").strip()
    check(f"the host's lobby shows the limit of {N}", f"上限 {N} 人" in H.inner_text("#lb-count"), H.inner_text("#lb-count"))
    pages = [H]
    for i in range(1, N):
        c, pg = player(b, URL + f"&room={code}"); watch(pg)
        pg.fill("#invite-name", f"玩家{i:02d}"); pg.click("#invite-join")
        pg.wait_for_selector("#lb-players .pl", timeout=30000)
        pages.append(pg)
    H.wait_for_function(f"document.querySelectorAll('#lb-players .pl').length === {N}", timeout=30000)
    check(f"{N} players in the lobby, joined in {time.time() - t0:.0f} s", cf_room(code) and len(cf_room(code)["p"]) == N)
    for pg in pages: pg.wait_for_function(f"document.querySelectorAll('#lb-players .pl').length === {N}", timeout=30000)
    counts = [pg.inner_text("#lb-count") for pg in pages]
    check(f"every device lists all {N} and the limit of {N}", all(f"{N} 人" in c and f"上限 {N} 人" in c for c in counts), counts[0])
    socks = [pg.evaluate("window.__socks.filter(s => s.readyState === 1).length") for pg in pages]
    check(f"every device has its live connection open", all(s == 1 for s in socks), socks)

    cx, X = player(b, URL + f"&room={code}")
    X.fill("#invite-name", f"第{N + 1}人"); X.click("#invite-join")
    X.wait_for_selector("#invite-error:not([hidden])", timeout=20000)
    check(f"player {N + 1} is turned away with the limit", f"最多 {N} 人" in X.inner_text("#invite-error"), X.inner_text("#invite-error"))
    cx.close()
    check(f"the room still has {N} players", len(cf_room(code)["p"]) == N)

    H.click('#lb-rounds button[data-r="5"]')
    H.wait_for_function("__erg.G && __erg.G.queue.length >= 2", timeout=90000)
    H.click("#lb-start")
    for pg in pages: pg.wait_for_selector("#game.active", timeout=30000)
    check(f"all {N} move to the game", True)
    t1 = time.time()
    for k in range(5): answer_round(pages, k)
    for pg in pages: pg.wait_for_selector("#result.active", timeout=60000)
    check(f"all {N} play five songs to the final ranking ({time.time() - t1:.0f} s)", True)
    # the public room read leaves answers out (no peeking), so count them on the host's page, and check that
    # each player's number of right answers in the room is the one they picked
    answered = H.evaluate("[0,1,2,3,4].map(k => Object.keys((__erg.mp.room.a || {})['n' + k] || {}).length)")
    check("every answer of every player reached the room", answered == [N] * 5, answered)
    room = cf_room(code)
    want = {("房主" if i == 0 else f"玩家{i:02d}"): sum((i + k) % 3 != 0 for k in range(5)) for i in range(N)}
    got = {p["n"]: p.get("c", 0) for p in room["p"].values()}
    check("each player's right answers are counted in the room", got == want, {k: (got.get(k), v) for k, v in want.items() if got.get(k) != v})
    ranks = [[n.replace("你", "").strip() for n in pg.locator("#res-board .pl .pl-name").all_inner_texts()] for pg in pages]
    check(f"all devices agree on the ranking of {N}", all(r == ranks[0] for r in ranks) and len(ranks[0]) == N, ranks[0][:5])
    totals = [pg.locator("#res-board .pl .pl-total").all_inner_texts() for pg in pages]
    check("all devices agree on the scores", all(t == totals[0] for t in totals), totals[0][:5])
    limited = [s for s in statuses if s[0] == 429]
    check(f"no request refused by the per-address limit ({len(statuses)} room requests from one address)", not limited, limited[:3])
    failed = [s for s in statuses if s[0] >= 500]
    check("no server errors", not failed, failed[:3])
    check("no page errors", not errors, errors[:3])
    b.close()
print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
