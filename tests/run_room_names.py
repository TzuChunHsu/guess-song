"""Room names: 4-letter names like "test" become the room code; others are looked up by name.

    python3 tests/run_room_names.py index.html src/bank.txt
"""
import os, pathlib, re, shutil, sys, tempfile, time
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_battle.py"), encoding="utf-8").read().split("with sync_playwright() as p:")[0])
def host(b, name):
    c, pg = player(b); pg.click('.mode[data-mode="battle"]'); pg.fill("#mp-name", "房主"); pg.fill("#mp-room", name)
    pg.click("#btn-start"); pg.wait_for_selector("#lb-players .pl", timeout=15000); return c, pg
def join(b, text):
    c, pg = player(b); pg.click('.mode[data-mode="battle"]'); pg.fill("#mp-name", "朋友"); pg.fill("#mp-code", text); pg.click("#mp-join")
    try: pg.wait_for_selector("#lb-players .pl", timeout=8000); return c, pg.inner_text("#lb-code").strip()
    except Exception: return c, None

def ready_to_join(b, code, name):
    c, pg = player(b)
    pg.click('.mode[data-mode="battle"]'); pg.fill("#mp-name", name); pg.fill("#mp-code", code)
    return c, pg

with sync_playwright() as p:
    b = p.chromium.launch()
    for name, joins in [("test", ["test", "TEST", " Test "]), ("love", ["love", "LOVE"]), ("阿明的歌房", ["阿明的歌房", "阿明的歌房 "])]:
        ch, H = host(b, name)
        code = H.inner_text("#lb-code").strip()
        check(f"room named {name!r} opens", bool(re.fullmatch(r"[A-Z2-9]{4}", code)), code)
        check(f"lobby shows the name {name!r}", name in H.inner_text("#lb-name"))
        if name == "test": check("test becomes code TEST", code == "TEST")
        for j in joins:
            cj, got = join(b, j)
            check(f"join {name!r} by typing {j!r}", got == code, got); cj.close()
        cj, got = join(b, code)
        check(f"join {name!r} by its code", got == code); cj.close()
        c2, H2 = player(b); H2.click('.mode[data-mode="battle"]'); H2.fill("#mp-name", "別人"); H2.fill("#mp-room", name); H2.click("#btn-start"); H2.wait_for_timeout(1500)
        check(f"second room named {name!r} is refused while in use", H2.locator("#lobby").is_hidden()); c2.close()
        ch.close()

    ch, H = host(b, "容量測試")
    code = H.inner_text("#lb-code").strip()
    roster = ["rooms", code, "p"]
    H.click('#lb-mpm button[data-m="tv"]'); H.uncheck('#lb-hp')
    now = int(time.time() * 1000)
    with FF.LOCK:
        for i in range(10):
            FF.set_at(roster + [f"uv3{i:012d}"], {"n": f"玩家{i}", "j": now, "hb": now, "s": 0, "c": 0})
        FF.notify(roster)
    H.wait_for_function("__erg.mp.room.cfg.hp === 0 && Object.keys(__erg.mp.room.p).length === 11")
    c1, J1 = ready_to_join(b, code, "候補甲")
    c2, J2 = ready_to_join(b, code, "候補乙")
    statuses = []
    for pg in (J1, J2):
        pg.on('response', lambda r: statuses.append(r.status) if r.url.endswith(f'/rooms/{code}/p.json') and r.request.method == 'PUT' else None)
    FF.DELAY['ms'] = 320
    try:
        J1.evaluate("document.querySelector('#mp-join').click()")
        J2.evaluate("document.querySelector('#mp-join').click()")
        for pg in (J1, J2):
            pg.wait_for_function("__erg.mp.code || document.querySelector('#toast').textContent.includes('這個房間已滿')", timeout=15000)
    finally:
        FF.DELAY['ms'] = 0
    joined = [pg for pg in (J1, J2) if pg.evaluate("!!__erg.mp.code")]
    check("only one of two simultaneous guests takes the last place", len(joined) == 1 and len(FF.get_at(roster)) == 12 and 412 in statuses, statuses)
    assert len(joined) == 1
    winner = joined[0]
    visitor = J2 if winner == J1 else J1
    check("the other guest sees the room-full explanation", "包含房主" in visitor.inner_text('#toast'))
    H.wait_for_function("document.querySelector('#lb-count').textContent.includes('11 人 ＋ 主持人')")
    check("a watching TV host still counts toward the room limit", "上限 12 人" in H.inner_text('#lb-count'))
    extra, X = player(b, URL + f'&room={code}')
    X.fill('#invite-name', '進不去'); X.click('#invite-join')
    X.wait_for_selector('#invite-error:not([hidden])')
    check("a full room explains the limit on the invitation itself", "最多 12 人" in X.inner_text('#invite-error') and X.locator('#invite').is_visible())
    X.click('#invite-home'); X.wait_for_selector('#home.active')
    check("returning home from a full room does not leave a player row", len(FF.get_at(roster)) == 12 and 'room=' not in X.url)
    X.goto(URL + '&room=ZZZZ'); X.fill('#invite-name', '訪客'); X.click('#invite-join')
    X.wait_for_selector('#invite-error:not([hidden])')
    check("a closed or missing room has an inline error", '找不到這個房間' in X.inner_text('#invite-error'))
    extra.close()
    pid = winner.evaluate('__erg.mp.pid')
    with FF.LOCK:
        FF.set_at(roster + [pid, 's'], 1234)
        FF.notify(roster + [pid, 's'])
    winner.reload(); winner.click('#invite-join'); winner.wait_for_selector('#lb-players .pl')
    check("an existing player can rejoin a full room and keep their score", winner.evaluate('__erg.mp.pid') == pid and len(FF.get_at(roster)) == 12 and FF.get_at(roster + [pid, 's']) == 1234)
    winner.evaluate('history.back()'); winner.wait_for_selector('#modal-actions button:not(.primary)')
    winner.click('#modal-actions button:not(.primary)')
    check("staying in the room after Back keeps the invitation URL", f'room={code}' in winner.url and winner.locator('#lobby').is_visible())
    winner.click('#lb-leave'); H.wait_for_function("id => !__erg.mp.room.p[id]", arg=pid)
    winner.wait_for_function("!new URL(location.href).searchParams.has('room')")
    visitor.click('#mp-join'); visitor.wait_for_selector('#lb-players .pl')
    check("a guest can take the place after someone leaves", len(FF.get_at(roster)) == 12)
    offline = 'uv3000000000000'
    with FF.LOCK:
        FF.set_at(roster + [offline, 'hb'], int(time.time() * 1000) - 45000)
        FF.notify(roster + [offline, 'hb'])
    winner.click('.mode[data-mode="battle"]')
    winner.click('#mp-join'); winner.wait_for_selector('#lb-players .pl')
    check("a full lobby releases a place held by an offline guest", len(FF.get_at(roster)) == 12 and not FF.get_at(roster + [offline]))
    for c in (c1, c2, ch): c.close()
    check("page errors: none", not errors, errors[:3])
    b.close()
print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
