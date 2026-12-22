"""Songs with a saved link go first, and the sound links load ahead of the covers.

    python3 tests/run_saved_first.py index.html src/bank.txt

A  one singer, half of the songs just added (no saved link yet): a game never waits for a live search
B  the page reads previews-audio.json first and previews.json afterwards; covers and Apple Music links are there at the answer
C  no previews-audio.json: the full list is used instead
E  the short form of the links in previews-audio.json unpacks to the original
D  deep (album songs) only come up in the singer's own category
"""
import json, re, sys, os, pathlib, threading, http.server, functools, tempfile, shutil
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
bad = 0
def check(name, cond, info=""):
    global bad; bad += not cond; print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info != "" else ""))
WHO = "孫燕姿"
mine = [b for b in bank if b["key"].split("|")[1] == WHO]
saved = mine[: len(mine) // 2]                                   # the later half: just added
PREFIX = {"u": "https://audio.mock/", "a": "https://is1-ssl.mzstatic.com/image/thumb/"}
full = {b["key"]: [f"{b['id']}-pre.m4a", f"Music1/{b['id']}.jpg", str(9000 + b["id"])] for b in saved}
def site(with_audio):
    d = pathlib.Path(tempfile.mkdtemp()); shutil.copy(GAME, d / "index.html")
    (d / "previews.json").write_text(json.dumps({"v": 1, "pre": PREFIX, "p": full}))
    if with_audio: (d / "previews-audio.json").write_text(json.dumps({"v": 2, "pre": PREFIX, "s": {WHO: {k.split("|")[0]: v[0] for k, v in full.items()}}}))
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(d)))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_port}/index.html?debug"
with sync_playwright() as p:
    b = p.chromium.launch()
    for name, with_audio in [("A/B", True), ("C", False)]:
        calls, order = [], []
        c = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        def search(r): calls.append(r.request.url); r.abort()
        c.route(re.compile(r"https://(itunes\.apple|api\.deezer)\.com/.*"), search)
        c.route(re.compile(r"https://audio\.mock/.*"), media)
        c.route(re.compile(r"https://(fonts|is1-ssl)\..*"), lambda r: r.abort())
        pg = c.new_page(); pg.on("request", lambda r: order.append(r.url.split("/")[-1]) if "previews" in r.url else None)
        pg.goto(site(with_audio)); pg.wait_for_selector("#home.active")
        pg.evaluate("s => localStorage.setItem('erg_settings', JSON.stringify(s))", {"mode": "classic", "by": "singer", "singers": [WHO], "cats": ["zh"], "pickDef": 1})
        order.clear(); pg.reload(); pg.wait_for_selector("#home.active")
        pg.click("#btn-start"); pg.wait_for_selector("#game.active")
        got = []
        for i in range(len(saved) - 3):
            if i >= 7: break
            pg.wait_for_function("document.querySelector('#status-text').textContent.startsWith('點唱片')", timeout=30000)
            pg.tap("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)
            pg.locator("#options .opt").first.tap(); pg.wait_for_selector("#btn-next:not([hidden])")
            got.append(pg.evaluate("({ pre: !!__erg.R.info.pre, art: __erg.R.info.art, thumb: __erg.R.info.thumb, link: __erg.R.info.link })"))
            pg.click("#btn-next")
        check(f"{name}: every song played from a saved link", len(got) >= 7 and all(g["pre"] for g in got), len(got))
        if with_audio: check("A: no live search while saved songs remain", not calls, len(calls))
        check(f"{name}: covers and Apple Music links are in place", all(re.search(r"/Music1/\d+\.jpg/600x600bb\.jpg$", g["art"]) and "/100x100bb" in g["thumb"] and re.search(r"/song/9\d+$", g["link"]) for g in got), got[0])
        check(f"{name}: load order", order[:2] == ["previews-audio.json", "previews.json"], order)
        if with_audio:
            r = pg.evaluate("""() => { const E = __erg, deep = E.BANK.filter(s => s.tags.includes('deep'));
              const inThemes = E.THEMES.reduce((n, t) => n + E.poolSel({ by: 'theme', themes: [t[0]], cats: [], singers: [] }, 0, 9999).filter(s => s.tags.includes('deep')).length, 0);
              const inLang = E.poolSel({ by: 'lang', cats: ['zh','tw','yue','en','kr','jp','ot'], themes: [], singers: [] }, 0, 9999).filter(s => s.tags.includes('deep')).length;
              const one = deep[0], own = E.poolSel({ by: 'singer', singers: [one.artists[0]], cats: [], themes: [] }, 0, 9999).some(s => s.id === one.id);
              return { deep: deep.length, inThemes, inLang, own, singers: E.SINGERS.length }; }""")
            check("D: deep songs only under their singer", r["deep"] and not r["inThemes"] and not r["inLang"] and r["own"], r)
        c.close()
    b.close()
# E: every saved link comes back from its short form exactly
root = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root / "tools")); from previews import pack
links = [v[0] for v in json.loads((root / "previews.json").read_text(encoding="utf-8"))["p"].values()]
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(); pg.route(re.compile("^https"), lambda r: r.abort()); pg.goto(GAME.as_uri() + "?debug", wait_until="domcontentloaded")
    back = pg.evaluate("a => a.map(__erg.unpackLink)", [pack(u) for u in links])
    check("E: short links unpack to the original", back == links, len(links)); b.close()
sys.exit(bool(bad))
