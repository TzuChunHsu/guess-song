"""Theme songs show where they come from; the 電影旋律 theme asks for the film.

    python3 tests/run_source.py index.html src/bank.txt

A  電影旋律: the choices are films, the reveal names the film and, under it, 「電影配樂〈曲名〉」
B  the result list carries the same line for every film
C  an anime song (動漫 theme): the reveal shows 「動畫《作品》」; a plain pop song shows nothing
D  猜劇名: every song comes from a drama/film, the choices are different works of the same kind, the reveal names the work and the song
E  猜劇名 is offered in a battle room too, but not in the daily challenge (tests/run_battle_work.py plays one)
F  the daily challenge uses Taiwan's date wherever the phone is
"""
import re, sys, os
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
results = []
def check(name, cond, info=""):
    results.append((name, bool(cond), info)); print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)

def setup(pg, s):
    pg.evaluate("s => localStorage.setItem('erg_settings', JSON.stringify(s))", s)
    pg.reload(); pg.wait_for_selector("#home.active")
    if s.get("mode") and s["mode"] != "classic": pg.click(f'.mode[data-mode="{s["mode"]}"]')     # every visit opens on 經典十題

def play(pg, n=3, right=True):
    seen = []
    pg.click("#btn-start"); pg.wait_for_selector("#game.active")
    for _ in range(n):
        pg.wait_for_function("document.querySelector('#status-text').textContent.startsWith('點唱片') || document.querySelector('#result.active')", timeout=60000)
        if pg.locator("#result.active").count(): break
        pg.tap("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)
        song = pg.evaluate("({ title: __erg.R.song.title, track: __erg.R.song.track, score: __erg.R.song.score, work: __erg.R.song.work, opts: __erg.R.options.map(o => [o.title, !!o.score]) })")
        opt = pg.locator("#options .opt").nth(pg.evaluate("__erg.R.options.findIndex(o => o.id === __erg.R.song.id)") if right else 0)
        opt.tap(); pg.wait_for_selector("#reveal:not([hidden])")
        song["rv"] = [pg.inner_text("#rv-title"), pg.inner_text("#rv-src")]
        seen.append(song)
        pg.click("#btn-next")
    return seen

with sync_playwright() as p:
    b = p.chromium.launch()
    c, pg = new_page(b)
    pg.goto(GAME.as_uri() + "?debug"); pg.wait_for_selector("#home.active")

    # A + B: 電影旋律, every year
    setup(pg, {"mode": "classic", "by": "theme", "themes": ["score"], "y0": 1950, "y1": 2030, "more": True})
    seen = play(pg, 12)            # a classic game: 10 films
    check("A: every question is a film melody", len(seen) >= 3 and all(s["score"] for s in seen), [s["title"] for s in seen])
    check("A: the choices are films", all(all(o[1] for o in s["opts"]) for s in seen), seen[0]["opts"])
    check("A: the reveal names the film, then 「電影配樂〈曲名〉」", all(s["rv"][0].replace("\n", "").replace(" ", "") == (s["work"]["kind"] + "《" + s["title"] + "》").replace(" ", "") and s["rv"][1].replace("\n", "") == "配樂〈" + s["track"] + "〉" for s in seen), [s["rv"] for s in seen])
    pg.wait_for_selector("#result.active", timeout=60000)
    rows = pg.locator("#result .info small").all_inner_texts()
    check("B: the result list shows 「配樂〈曲名〉」 under each film", rows and all("配樂〈" in r for r in rows), rows[:3])

    # C: anime songs, then a plain pop song
    setup(pg, {"mode": "classic", "by": "theme", "themes": ["jp-anime"], "y0": 1950, "y1": 2030, "more": True})
    seen = play(pg, 2)
    ok = all((s["work"] and s["rv"][1].replace("\n", "") == "出自" + s["work"]["kind"] + "《" + s["work"]["name"] + "》") or (not s["work"] and s["rv"][1] == "") for s in seen)
    check("C: an anime song's reveal shows 「動畫《作品》」", ok and any(s["work"] for s in seen), [s["rv"] for s in seen])
    pg.evaluate("document.querySelector('#btn-quit') && document.querySelector('#btn-quit').click()")
    setup(pg, {"mode": "classic", "by": "singer", "singers": ["周杰倫"], "y0": 1950, "y1": 2030, "more": True})
    seen = play(pg, 2)
    plain = [s for s in seen if not s["work"]]
    check("C: a song from no film or drama shows no source line", plain and all(s["rv"][1] == "" for s in plain), [s["rv"] for s in seen])
    # D: 猜劇名 (華語影視, every year)
    setup(pg, {"mode": "classic", "by": "theme", "themes": ["zh-idol", "zh-film", "zh-cdrama"], "answer": "work", "y0": 1950, "y1": 2030, "more": True})
    n = int(re.search(r"共 (\d+) 首", pg.inner_text("#pick-sum")).group(1))
    check("D: 猜劇名 is picked and the summary says so", pg.locator('#seg-ans button.on[data-ans="work"]').count() == 1 and "猜劇名" in pg.inner_text("#pick-sum") and n >= 150, pg.inner_text("#pick-sum"))
    seen = play(pg, 12)
    check("D: every question asks for a work; the choices are all different works", len(seen) >= 8 and all(s["work"] and s["title"] == s["work"]["name"] and len(set(o[0] for o in s["opts"])) == len(s["opts"]) for s in seen), [s["title"] for s in seen])
    check("D: the reveal says 「偶像劇《劇名》」 then 「歌曲〈歌名〉」", all(s["rv"][0].replace("\n", "").replace(" ", "") == (s["work"]["kind"] + "《" + s["work"]["name"] + "》").replace(" ", "") and s["rv"][1].replace("\n", "") == "歌曲〈" + s["track"] + "〉" for s in seen), [s["rv"] for s in seen][:3])
    pg.wait_for_selector("#result.active", timeout=60000)
    rows = pg.locator("#result .info small").all_inner_texts()
    check("D: the result list names each song", rows and all("〈" in r for r in rows), rows[:3])
    same = pg.evaluate("""() => { const p = __erg.poolSel({ by: 'lang', cats: ['zh', 'tw'], ask: 'work' }, 1950, 2030);
      let ok = 0, all = 0; for (let i = 0; i < 40; i++){ const s = p[i * 3 % p.length]; const o = __erg.buildOptions(s, 6, 'normal', Math.random, null, p); all++; if (o.filter(x => x.id !== s.id).every(x => x.work.kind === s.work.kind)) ok++; } return [ok, all, p.length, p.every(x => x.work)]; }""")
    check("D: wrong choices are works of the same kind (偶像劇 with 偶像劇)", same[0] >= same[1] * 0.8 and same[2] >= 150 and same[3], same)

    fb = pg.evaluate("""() => { const p = __erg.poolSel({ by: 'singer', singers: ['周杰倫'], ask: 'work' }, 1950, 2030);
      const o = __erg.buildOptions(p[0], 9, 'normal', Math.random, null, p); return [p.length, o.length, o.every(x => x.work && (x.asWork || x.score)), new Set(o.map(x => x.title)).size]; }""")
    check("D: a small 猜劇名 pool (周杰倫) still gets 9 different works as choices, no song names", fb[0] < 12 and fb[1] == 9 and fb[2] and fb[3] == 9, fb)
    # every 猜劇名 song, 4 / 6 / 9 choices: the right count, all different works, the answer among them
    bad = pg.evaluate("""() => { const bad = [];
      for (const sel of [{ by: 'lang', cats: ['zh', 'tw'] }, { by: 'lang', cats: ['jp'] }, { by: 'lang', cats: ['kr'] }, { by: 'theme', themes: ['kr-ost'] }, { by: 'theme', themes: ['zh-cdrama'] }, { by: 'singer', singers: ['周杰倫'] }]){
        const p = __erg.poolSel(Object.assign({ ask: 'work' }, sel), 2015, 2017);         // a narrow year range: few works
        for (const s of p) for (const n of [4, 6, 9]){
          const o = __erg.buildOptions(s, n, 'hard', Math.random, null, p);
          if (o.length !== n || new Set(o.map(x => x.title)).size !== n || !o.includes(s) || !o.every(x => x.asWork || x.score)) bad.push([s.title, n, o.map(x => x.title)]);
        } }
      return bad; }""")
    check("D: every 猜劇名 song gets exactly 4 / 6 / 9 different works (even in a narrow year range)", not bad, bad[:3])
    ids = pg.evaluate("""() => { const B = __erg.BANK.filter(s => s.work && s.work.name === '想見你').map(__erg.asWork);
      const order = __erg.diverseOrder(B, Math.random); return [new Set(B.map(__erg.workId)).size, new Set(order.map(__erg.workId)).size, order.length]; }""")
    check("D: 《想見你》 the series and the film are two works (one song each per game)", ids[0] == 2 and ids[1] == 2 and ids[2] == 2, ids)
    alt = pg.evaluate("""() => { const p = __erg.BANK.filter(s => s.work && s.work.name === '流星花園').map(__erg.asWork);
      const g = { poolArr: p, bag: [], failed: new Set(), played: new Set() }; __erg.failSong(g, p[0]);
      return [p.length, g.bag.length, g.bag[0] && g.bag[0].title, g.failed.has(p[0].id)]; }""")
    check("D: a 流星花園 song that won't play hands its turn to another 流星花園 song", alt[0] >= 2 and alt[1] == 1 and alt[2] == "流星花園" and alt[3], alt)

    # E: 猜劇名 in a battle, never in the daily challenge
    setup(pg, {"mode": "battle", "by": "lang", "cats": ["zh"], "answer": "work"})
    check("E: a battle offers 猜劇名 and asks the works", pg.locator('#seg-ans button[data-ans="work"]').is_visible() and pg.evaluate("__erg.poolSel(__erg.selNow(), 1950, 2030)[0].asWork === true"), pg.inner_text("#pick-sum"))
    setup(pg, {"mode": "daily", "by": "lang", "cats": ["zh"], "answer": "work"})
    check("E: the daily challenge stays songs", pg.evaluate("!__erg.selNow().ask"))
    # the daily challenge's day is Taiwan's day, on a phone anywhere
    import datetime, zoneinfo
    for tz in ("America/Los_Angeles", "Asia/Taipei", "Europe/London"):
        cx = b.new_context(timezone_id=tz); px = cx.new_page(); px.goto(GAME.as_uri() + "?debug"); px.wait_for_selector("#home.active")
        k = px.evaluate("__erg.todayKey()"); cx.close()
        check(f"F: daily challenge date in {tz} is Taiwan's date", k == datetime.datetime.now(zoneinfo.ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d"), k)
    b.close()

print(f"\n{sum(r[1] for r in results)}/{len(results)} checks passed")
print("page errors:", errors or "none")
