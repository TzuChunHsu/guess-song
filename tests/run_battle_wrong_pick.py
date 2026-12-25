"""Online battle: after a song everyone sees which wrong title each player picked, also on a narrow phone.

    python3 tests/run_battle_wrong_pick.py index.html src/bank.txt
"""
import os
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_battle.py"), encoding="utf-8").read().split("with sync_playwright() as p:")[0])
LONG = "你不是真正的快樂因為愛所以愛我們都被忘了那些年錯過的大雨"
# names, picks and scores of the longest kind, on top of a real finished round
FILL = """long => { const mp = __erg.mp, r = mp.room, i = __erg.R.mpIdx, q = r.q['n' + i], A = r.a['n' + i] = r.a['n' + i] || {};
  q.op = q.op.concat([[900001, long, 'x', 2000], [900002, 'Supercalifragilisticexpialidocious (Remastered)', 'x', 2000], [900003, '晴天', 'x', 2000]]);
  const add = (id, n, s, a) => { r.p[id] = { n, s, c: 3, j: 1 }; if (r.online && !r.online.includes(id)) r.online.push(id); r.p[id].hb = __erg.srvNow() + 1e7; if (a) A[id] = a; };
  add('uv3t00000001', '名字很長很長的玩家十二字', 24680, { k: 900001, t: 3, p: -200 });
  add('uv3t00000002', 'LongEnglishName', 23450, { k: 900002, t: 3, p: 0 });
  add('uv3t00000003', '小美', 12340, { k: 900003, t: 3, p: 0 });
  add('uv3t00000004', '阿傑', 9870, { k: -3, t: 3, p: 0 });
  add('uv3t00000005', '打字的人', 8760, { k: -3, t: 3, p: -200, g: '<b>打錯的歌名很長很長很長很長很' });
  add('uv3t00000006', '小華', 7650, { k: -1, t: 0, p: 0 });
  add('uv3t00000007', '答對的人', 6540, { k: q.s, t: 1.2, p: 990 }); }"""
MEASURE = """() => { const W = document.documentElement.clientWidth, rows = [...document.querySelectorAll('#mp-board .pl')];
  const box = e => e.getBoundingClientRect();
  return { page: document.documentElement.scrollWidth <= W, rows: rows.map(li => { const n = li.querySelector('.pl-name'), x = li.querySelector('.pl-round'), t = li.querySelector('.pl-total'), k = li.querySelector('.pl-pick');
    return { text: (k ? k.innerText + ' ' : '') + (x ? x.innerText : ''), name: box(n).width, inside: box(li).right <= W + 1 && box(t).right <= box(li).right + 1, apart: (!x || box(n).right <= box(x).left + 1 && box(x).right <= box(t).left + 1) && (!k || box(k).right <= box(x || t).left + 1 && box(k).top >= box(n).bottom - 1),
      full: li.scrollWidth <= li.clientWidth + 1 && (!k || k.scrollWidth <= k.clientWidth + 1), lines: k ? Math.round(box(k).height / parseFloat(getComputedStyle(k).lineHeight)) : 0, font: k ? parseFloat(getComputedStyle(k).fontSize) : 0 } }) } }"""
with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
    for tv in (False, True):
        c, H = player(b); H.click('.mode[data-mode="battle"]'); H.fill("#mp-name", "房主")
        if tv: H.set_viewport_size({"width": 1280, "height": 720}); H.click('#seg-mpm button[data-m="tv"]')
        H.click("#btn-start"); H.wait_for_selector("#lb-players .pl", timeout=20000)
        H.wait_for_function("__erg.G && __erg.G.queue.length >= 2 && !document.querySelector('#lb-start').disabled", timeout=60000)
        H.click("#lb-start"); H.wait_for_function("__erg.R && __erg.R.mpStarted", timeout=60000)
        H.wait_for_selector("#options:not(.locked)", timeout=20000)
        title = cur_title(H); opts = H.locator("#options .opt .t").all_inner_texts()
        # hold the game on this round: nothing more is written and the room's own updates don't undo the filling
        H.evaluate("__erg.mp.room.cfg.r = 1; __erg.mp.patching = 1e6")
        H.locator("#options .opt").nth(next(i for i, t in enumerate(opts) if t != title)).click()
        H.wait_for_function("__erg.R.mpOver", timeout=40000)
        H.evaluate("__erg.mp.sub.close()"); H.evaluate(FILL, LONG)
        H.wait_for_function("document.querySelectorAll('#mp-board .pl').length >= 7 && document.querySelector('#mp-board').textContent.includes('晴天')", timeout=8000)
        for w in ([1280] if tv else [280, 320, 360, 390, 768]):
            if not tv: H.set_viewport_size({"width": w, "height": 844})
            H.wait_for_timeout(500); m = H.evaluate(MEASURE); label = "TV" if tv else f"{w}px"
            texts = " ".join(r["text"] for r in m["rows"]).replace("\u00a0", " ")
            check(f"{label}: the wrong titles are shown, never a bare 答錯", "✗ 晴天" in texts and "✗ 不知道" in texts and "「<b>打錯" in texts and "答錯" not in texts and "時間到" in texts, texts.replace("\n", " ")[:150])
            check(f"{label}: nothing runs off the screen or into its neighbour", m["page"] and all(r["inside"] and r["apart"] and r["full"] for r in m["rows"]), [r for r in m["rows"] if not (r["inside"] and r["apart"] and r["full"])][:2])
            check(f"{label}: names keep room, long titles take two lines at most", all(r["name"] >= (40 if label == "280px" else 60) and (not r["font"] or r["font"] >= 12) and r["lines"] <= 2 for r in m["rows"]), [(round(r["name"]), r["lines"], r["font"]) for r in m["rows"]])
            if os.environ.get("SHOTS"): H.locator("#mp-board").screenshot(path=f"{os.environ['SHOTS']}/{label}.png") if not tv else H.screenshot(path=f"{os.environ['SHOTS']}/{label}.png")
        c.close()
    check("page errors: none", not errors, errors[:3])
    b.close()
print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
