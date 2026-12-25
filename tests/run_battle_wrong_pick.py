"""Online battle: after a song everyone sees which wrong title each player picked, in rows of one height
that fit phones, computers and a TV, also in a full room.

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
MORE = """n => { const mp = __erg.mp, r = mp.room, i = __erg.R.mpIdx, A = r.a['n' + i], q = r.q['n' + i];
  const P = [{ k: q.s, t: 2.4, p: 930 }, { k: 900003, t: 3, p: 0 }, { k: -1, t: 0, p: 0 }, { k: -2, t: 0, p: 0 }, null];
  for (let j = 0; j < n - 8; j++){ const id = 'uv3t000001' + String(j).padStart(2, '0'); r.p[id] = { n: '玩家' + j, s: Math.max(0, 6000 - j * 250), c: 2, j: 1, hb: __erg.srvNow() + 1e7 }; if (r.online && !r.online.includes(id)) r.online.push(id); if (P[j % 5]) A[id] = P[j % 5]; } }"""
MEASURE = """() => { const W = document.documentElement.clientWidth, H = innerHeight, rows = [...document.querySelectorAll('#mp-board .pl')], B = document.querySelector('#mp-board');
  const box = e => e.getBoundingClientRect(), hud = [...document.querySelectorAll('#hud-round, .hud-sub')].map(e => box(e).height);
  return { page: document.documentElement.scrollWidth <= W, hud: Math.max(...hud), whole: B.scrollHeight <= B.clientHeight + 1 && box(B).bottom <= H, rows: rows.map(li => { const f = s => li.querySelector(s), n = f('.pl-name'), k = f('.pl-how'), t = f('.pl-sum'), L = box(li);
    return { text: k.innerText + ' ' + t.innerText.split('\\n').slice(1).join(''), name: box(n).width, h: Math.round(L.height * 10) / 10, x: Math.round(L.left),
      inside: L.right <= W + 1 && box(t).right <= L.right + 1 && box(n).top >= L.top && box(k).bottom <= L.bottom + 1 && box(t).bottom <= L.bottom + 1,
      apart: box(n).right <= box(t).left + 1 && box(k).right <= box(t).left + 1 && box(k).top >= box(n).bottom - 1, font: parseFloat(getComputedStyle(k).fontSize) } }) } }"""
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
        for w in ([1280, 1920] if tv else [280, 320, 360, 390, 768, 1280, 1920]):
            H.set_viewport_size({"width": w, "height": w * 9 // 16 if tv else 844})
            H.wait_for_timeout(500); m = H.evaluate(MEASURE); label = f"TV {w}px" if tv else f"{w}px"
            texts = " ".join(r["text"] for r in m["rows"]).replace("\u00a0", " ")
            check(f"{label}: the wrong titles are shown, never a bare 答錯", "✗ 晴天" in texts and "✗ 不知道" in texts and "「<b>打錯" in texts and "答錯" not in texts and "時間到" in texts and "−200" in texts, texts[:150])
            for n in (8, 20):
                if n == 20: H.evaluate(MORE, 20); H.wait_for_function("document.querySelectorAll('#mp-board .pl').length === 20", timeout=8000); H.wait_for_timeout(300); m = H.evaluate(MEASURE)
                hs, cols = {r["h"] for r in m["rows"]}, len({r["x"] for r in m["rows"]})
                check(f"{label}, {n} players: every row has the same height", len(m["rows"]) == n and max(hs) - min(hs) < .5, hs)
                check(f"{label}, {n} players: {'two columns' if n == 20 and w >= 640 else 'one column'}", cols == (2 if n == 20 and w >= 640 else 1), cols)
                check(f"{label}, {n} players: nothing runs off the screen or into its neighbour", m["page"] and (tv or m["hud"] < 32) and all(r["inside"] and r["apart"] for r in m["rows"]), (m["page"], m["hud"], [r for r in m["rows"] if not (r["inside"] and r["apart"])][:2]))
                check(f"{label}, {n} players: names and results can be read", all(r["name"] >= 90 and r["font"] >= 12 for r in m["rows"]), min((r["name"], r["font"]) for r in m["rows"]))
                if tv: check(f"{label}, {n} players: all of them on the screen at once", m["whole"])
            H.evaluate("Object.keys(__erg.mp.room.p).filter(k => k.startsWith('uv3t000001')).forEach(k => { delete __erg.mp.room.p[k]; delete __erg.mp.room.a['n' + __erg.R.mpIdx][k]; })")
        c.close()
    check("page errors: none", not errors, errors[:3])
    b.close()
print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
