"""Each site talks only to its own backend, and a backend that is down doesn't break the page.

    python3 cloudflare/test/hosts.py            (from the repository's top folder, after src/build.py)

The real site addresses are served from the built index.html inside the browser (no network); every other
request is recorded and refused, or answered as a broken Worker, so this needs no Worker and no Firebase.
"""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

INDEX = Path(__file__).resolve().parents[2] / "index.html"
SITES = {
    "https://songla-event.pages.dev/": "https://guess-song-event.xuzijun0201.workers.dev",
    "https://cloudflare-migration.songla.pages.dev/": "https://guess-song-cf-preview.xuzijun0201.workers.dev",
    "https://cloudflare-preview.songla.pages.dev/": "https://guess-song-cf-preview.xuzijun0201.workers.dev",
    # every deployment also gets its own hash address: it must stay in its environment
    "https://3f2a9c1e.songla-event.pages.dev/": "https://guess-song-event.xuzijun0201.workers.dev",
    "https://3f2a9c1e.songla.pages.dev/": "https://guess-song-cf-preview.xuzijun0201.workers.dev",
    "https://some-branch.songla.pages.dev/": "https://guess-song-cf-preview.xuzijun0201.workers.dev",
    # an address nobody listed (a new custom domain, another project): no backend at all
    "https://event.codegi.org/": None,
    "https://songla-copy.pages.dev/": None,
    "https://songla.codegi.org/": "https://guess-song-f9971-default-rtdb.firebaseio.com",   # until CF_PRODUCTION
    "https://songla.pages.dev/": "https://guess-song-f9971-default-rtdb.firebaseio.com",
}
WORKERS = ("workers.dev", "firebaseio.com")
# the production switch (CF_PRODUCTION = true) moves both production addresses to their Worker
PROD = Path("/tmp/index-cf-production.html")
PROD.write_text(INDEX.read_text(encoding="utf-8").replace("const CF_PRODUCTION = false;", "const CF_PRODUCTION = true;", 1), encoding="utf-8")
CASES = [(site, want, INDEX) for site, want in SITES.items()] + [
    ("https://songla.codegi.org/", "https://guess-song-production.xuzijun0201.workers.dev", PROD),
    ("https://songla.pages.dev/", "https://guess-song-production.xuzijun0201.workers.dev", PROD)]
results = []
def check(name, ok, info=""):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info and not ok else ""))

with sync_playwright() as p:
    b = p.chromium.launch()
    for site, want, page in CASES:
        for broken in (False, True):
            ctx = b.new_context(viewport={"width": 390, "height": 844}, permissions=["clipboard-read", "clipboard-write"])
            calls, errors = [], []
            def make(site, broken, page=page):
              def route(r):                    # (one argument: Playwright passes the request to a second one)
                u = r.request.url
                if u.split("?")[0] == site:
                    return r.fulfill(path=str(page), content_type="text/html")
                if any(w in (urlsplit(u).hostname or "") for w in WORKERS):
                    calls.append(u)
                    if broken: return r.fulfill(status=500, body="boom", headers={"Access-Control-Allow-Origin": "*"})
                    if u.endswith("/health"): return r.fulfill(json={"service": "x", "maxRoomPlayers": 30}, headers={"Access-Control-Allow-Origin": site.rstrip("/")})
                    if "/api/daily/" in u: return r.fulfill(json={"list": [], "n": 0, "me": None, "above": 0, "closed": False}, headers={"Access-Control-Allow-Origin": site.rstrip("/")})
                    if "firebaseio" in u: return r.fulfill(json=None, headers={"Access-Control-Allow-Origin": "*"})
                return r.abort()
              return route
            ctx.route("**/*", make(site, broken))
            pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(site); pg.wait_for_timeout(600)
            pg.evaluate("(() => { const d = document.querySelector('#more-opts'); if (d && !d.open){ d.open = true; d.dispatchEvent(new Event('toggle')); } })()")
            pg.click('.mode[data-mode="battle"]'); pg.wait_for_timeout(800)
            pg.click('.mode[data-mode="daily"]')
            if pg.locator("#btn-home-daily-refresh").is_visible(): pg.click("#btn-home-daily-refresh")
            pg.wait_for_timeout(1200)
            hosts = {urlsplit(u).scheme + "://" + urlsplit(u).hostname for u in calls}
            tag = f"{urlsplit(site).hostname}{' [CF_PRODUCTION]' if page == PROD else ''}{' (backend down)' if broken else ''}"
            if want is None:
                check(f"{tag}: no backend at all (never Firebase or another Worker)", not calls, calls)
                check(f"{tag}: the daily board stays hidden, nothing crashes",
                      pg.locator("#home-daily-wrap").is_hidden() and not errors, errors)
                pg.click('.mode[data-mode="classic"]'); pg.click("#btn-start"); pg.wait_for_timeout(800)
                check(f"{tag}: a solo game still starts", pg.evaluate("document.querySelector('.screen.active').id") == "game")
                ctx.close(); continue
            check(f"{tag}: talks to {urlsplit(want).hostname} only", hosts == {want}, hosts)
            board = pg.inner_text("#home-daily-board")
            if broken:
                check(f"{tag}: the board says it can't be read, nothing crashes", "讀不到" in board and not errors, (board, errors))
                pg.click('.mode[data-mode="classic"]'); pg.click("#btn-start"); pg.wait_for_timeout(800)
                check(f"{tag}: a solo game still starts", pg.evaluate("document.querySelector('.screen.active').id") == "game")
            else:
                check(f"{tag}: the board shows, no errors", "今日排行榜" in board and not errors, (board, errors))
                if "workers.dev" in want:
                    check(f"{tag}: asks its Worker for its settings (room limit)", any(u.endswith("/health") for u in calls), calls)
            ctx.close()
    b.close()
print(f"\n{sum(results)}/{len(results)} checks passed")
raise SystemExit(0 if all(results) else 1)
