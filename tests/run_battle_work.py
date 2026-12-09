"""猜劇名 in a battle: the host picks 猜劇名, everyone in the room gets films / dramas as the choices,
scoring works as usual, and the reveal and the result name the work and the song.

    python3 tests/run_battle_work.py index.html src/bank.txt
"""
import os, sys, time
_tv = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_tv.py"), encoding="utf-8").read()
exec(_tv[:_tv.index("\nwith sync_playwright() as p:")])         # run_battle's room server and checks, plus run_tv's device helpers

def right_work(pg):
    return pg.evaluate("(() => { const r = __erg.mp.room, q = r.q['n' + r.cur], s = __erg.BANK[+q.s]; return s && s.work ? s.work.name : null })()")

with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    ca, A = device(b, "host", URL + "&theme=zh-idol,zh-cdrama&ans=work")
    A.click('.mode[data-mode="battle"]'); A.click('#seg-mpm button[data-m="online"]')
    check("home: a battle offers all three ways to answer", A.locator("#seg-ans button:visible").count() == 3)
    check("home: 猜劇名 stays picked in a battle", "on" in (A.get_attribute('#seg-ans button[data-ans="work"]', "class") or ""))
    A.fill("#mp-name", "阿明"); A.click("#btn-start"); A.wait_for_selector("#lb-players .pl", timeout=15000)
    code = A.inner_text("#lb-code").strip()
    A.wait_for_function("__erg.mp.room && __erg.mp.room.cfg && __erg.mp.room.cfg.ans === 'work'", timeout=10000)
    check("lobby: the room is set to 猜劇名", "猜劇名" in A.inner_text("#lb-cfg"), A.inner_text("#lb-cfg"))
    A.click('#lb-rounds button[data-r="5"]')
    cb, B = device(b, "guest", URL + f"&room={code}")
    B.wait_for_timeout(500); B.fill("#mp-name", "小美"); B.click("#mp-join"); B.wait_for_selector("#lb-players .pl", timeout=15000)
    B.wait_for_function("/猜劇名/.test(document.querySelector('#lb-cfg').textContent)", timeout=10000)
    check("lobby: the friend sees it's 猜劇名", True)
    A.wait_for_function("document.querySelectorAll('#lb-players .pl').length === 2", timeout=15000)
    A.wait_for_function("!document.querySelector('#lb-start').disabled", timeout=60000)
    A.wait_for_function("__erg.G.queue.length > 0", timeout=30000)
    # The mock plays the same audio for all tracks. Start with a song that has the same name as its drama.
    A.evaluate("""() => {
        const g = __erg.G;
        const song = g.poolArr.find(s => s.track === '青青河邊草');
        const queued = g.queue.findIndex(q => q.song.id === song.id);
        if (queued >= 0) g.queue.unshift(...g.queue.splice(queued, 1));
        else g.queue[0].song = song;
        g.bag = g.bag.filter(s => s.id !== song.id);
    }""")
    A.click("#lb-start")
    for pg in (A, B): pg.wait_for_selector("#game.active", timeout=20000)
    check("game: both phones play 猜劇名", A.evaluate("__erg.G.sel.ask") == "work" and B.evaluate("__erg.G.sel.ask") == "work")

    all_works, kinds_ok, picks = [], True, []
    for i in range(5):
        for pg in (A, B): at_round(pg, i)
        title = cur_title(B)
        work = right_work(B)
        if i == 0:
            check("a song named after its drama still gets the drama reveal", work == '青青河邊草' and B.evaluate("__erg.R.song.asWork === true"))
        for pg in (A, B): pg.wait_for_selector("#options:not(.locked) .opt", timeout=12000)
        optsA, optsB = A.locator("#options .opt .t").all_inner_texts(), B.locator("#options .opt .t").all_inner_texts()
        works = B.evaluate("__erg.R.options.map(s => s.work ? s.work.name : null)")
        check(f"round {i+1}: the answer is the work, not the song", title == work and work in optsB, f"{title} / {work}")
        check(f"round {i+1}: every choice is a different work, the same on both phones", optsA == optsB and len(set(optsB)) == len(optsB) and all(w == t for w, t in zip(works, optsB)), str(optsB))
        all_works.append(work)
        answer_choice(B, title, True); time.sleep(.3); answer_choice(A, title, False)
        for pg in (A, B): round_over(pg)
        B.wait_for_timeout(300)
        kinds_ok = kinds_ok and work in B.inner_text("#rv-title") and B.locator("#rv-title .rv-kind").count() == 1 and "歌曲" in B.inner_text("#rv-src")
        if i == 0: B.screenshot(path="/tmp/battle-work.png")
    check("reveal: the big title is the work with its kind, the song is named under it", kinds_ok, B.inner_text("#rv-src"))
    check("game: one song per work", len(set(all_works)) == len(all_works), str(all_works))
    sc = scores(A)
    check("scores: right answers score, wrong ones don't", sc["小美"]["c"] == 5 and sc["小美"]["s"] > 0 and sc["阿明"]["c"] == 0, str(sc))
    for pg in (A, B): pg.wait_for_selector("#result.active", timeout=60000)
    check("result: says 猜劇名", "猜劇名" in B.inner_text("#res-kicker"), B.inner_text("#res-kicker"))
    lst = B.inner_text("#res-list")
    check("result: the list names each work", all(w in lst for w in all_works), lst[:200])
    check("result: the share link carries 猜劇名", "&ans=work&q=" in B.evaluate("__erg.shareUrl(__erg.G)"), B.evaluate("__erg.shareUrl(__erg.G)"))
    b.close()

fails = [r for r in results if not r]
print(f"\n{len(results) - len(fails)}/{len(results)} checks passed")
print("page errors:", errors or "none")
srv.shutdown()
sys.exit(1 if fails or errors else 0)
