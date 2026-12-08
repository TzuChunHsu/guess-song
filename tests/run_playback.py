"""Starting a clip when the phone plays the sound but play()'s promise never settles (seen on iPhone
Safari on a slow connection): the question used to sit on 「音樂載入較慢」 with the answers locked
while the whole 30 s preview played.

    python3 tests/run_playback.py index.html src/bank.txt

A  play()'s promise never settles: the clip still starts — answers open, the timer runs — and stops at its length
B  play()'s promise settles late: the clip starts when the sound does, and only once
C  the browser refuses to play (no sound at all): still asks for another tap, as before
"""
import re, sys, os, time
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness12.py"), encoding="utf-8").read())
results = []
def check(name, cond, info=""):
    results.append((name, bool(cond), info)); print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)

PLAY = """
const op = HTMLMediaElement.prototype.play;
HTMLMediaElement.prototype.play = function(){
  const mock = this.src.indexOf('mock') > 0;
  if (mock) window.__last = this;
  const how = mock ? window.__how : '';
  if (how === 'refuse') return Promise.reject(new DOMException('blocked', 'NotAllowedError'));
  const p = op.call(this);
  if (how === 'stuck'){ p.catch(() => {}); return new Promise(() => {}); }                       // sound plays, promise never settles
  if (how === 'late'){ return new Promise((res, rej) => p.then(() => setTimeout(res, 7000), rej)); }
  return p;
};"""

def ctx(b):
    c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1, is_mobile=True, has_touch=True)
    c.route("https://itunes.apple.com/**", apple); c.route("https://api.deezer.com/**", deezer)
    c.route(re.compile(r"https://(audio|dz)\.mock/.*"), media); c.route(re.compile(r"https://fonts\..*"), lambda r: r.abort())
    c.add_init_script(PLAY)
    pg = c.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(GAME.as_uri() + "?debug"); pg.wait_for_selector("#home.active")
    return c, pg

def question(pg, how):
    pg.click("#btn-start"); pg.wait_for_selector("#game.active"); ready(pg); close_modal(pg); ready(pg)
    pg.evaluate("h => window.__how = h", how)
    t = time.time(); pg.tap("#record"); return t

with sync_playwright() as p:
    b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])

    # ---- A ----
    c, pg = ctx(b); t = question(pg, "stuck")
    pg.wait_for_selector("#options:not(.locked)", timeout=8000)
    took = time.time() - t
    st = pg.inner_text("#status-text")
    check("A: the answers open although play() never settles", took < 4, f"{took:.1f}s")
    check("A: the status says it's playing, not loading", st.startswith("播放中") and "較慢" not in st, st)
    check("A: the timer runs", pg.evaluate("__erg.R.t0 > 0"))
    pg.wait_for_timeout(5500)
    info = pg.evaluate("[__last.paused, __last.currentTime, __erg.R.start, __erg.R.lens[0]]")
    check("A: the clip stops at its length instead of playing all 30 s", info[0] and info[1] <= info[2] + info[3] + .8, str(info))
    check("A: then replay is offered", not pg.is_disabled("#btn-replay") and "重播" in pg.inner_text("#status-text"), pg.inner_text("#status-text"))
    pg.locator("#options .opt").first.tap(); pg.wait_for_selector("#btn-next:not([hidden])", timeout=5000)
    pg.click("#btn-next"); ready(pg); close_modal(pg); ready(pg)
    pg.tap("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)
    check("A: the next question works the same way", pg.inner_text("#status-text").startswith("播放中"))
    c.close()

    # ---- B ----
    c, pg = ctx(b); t = question(pg, "late")
    pg.wait_for_selector("#options:not(.locked)", timeout=8000)
    took = time.time() - t; t0 = pg.evaluate("__erg.R.t0")
    check("B: the clip starts when the sound does, not when play() finally settles", took < 4, f"{took:.1f}s")
    pg.wait_for_timeout(7500)
    check("B: play() settling later doesn't start it a second time", pg.evaluate("__erg.R.t0") == t0 and pg.evaluate("__last.paused") and "較慢" not in pg.inner_text("#status-text"), pg.inner_text("#status-text"))
    c.close()

    # ---- C ----
    c, pg = ctx(b); question(pg, "refuse"); pg.wait_for_timeout(1500)
    check("C: a refused play still asks for another tap", "再點一次唱片" in pg.inner_text("#status-text") and pg.locator("#options.locked").count() == 1, pg.inner_text("#status-text"))
    pg.evaluate("window.__how = ''"); pg.tap("#record"); pg.wait_for_selector("#options:not(.locked)", timeout=8000)
    check("C: ...and the next tap plays", pg.inner_text("#status-text").startswith("播放中"))
    c.close()
    b.close()

print(f"\n{sum(r[1] for r in results)}/{len(results)} checks passed")
print("page errors:", errors or "none")
