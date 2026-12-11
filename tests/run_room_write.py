"""Room writes: which failures are tried again, and that a retry never brings back an older value.

    python3 tests/run_room_write.py index.html
Calls the page's own fbTry / roomWrite with a stand-in for the request, so no database is needed.
"""
import pathlib, sys
from playwright.sync_api import sync_playwright

GAME = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "index.html").resolve()
results = []
def check(name, ok, info=""):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else "")); sys.stdout.flush()

JS = r"""
async () => {
  const out = {};
  // a request that fails with the given errors in turn, then succeeds; records what each try sent
  const { roomWrite } = __erg;
  const fake = (errors, log) => async (w) => { log.push(JSON.parse(JSON.stringify(w))); const e = errors.shift(); if (e) throw new Error(e); return 'ok'; };
  const run = async (errors) => { const log = []; let res, err = null;
    try { res = await roomWrite('ABCD', { 'p/u1/s': 1 }, fake(errors, log)); } catch(e){ err = e.message; }
    return { tries: log.length, res, err }; };
  out.network = await run(['Failed to fetch', 'Failed to fetch']);
  out.server = await run(['http 503']);
  out.refused = await run(['http 409']);
  out.forbidden = await run(['http 403']);
  out.tooMany = await run(['http 429']);
  out.gaveUp = await run(['Failed to fetch', 'Failed to fetch', 'Failed to fetch']);

  // an answer and a score fail; a newer score goes out before the retry: the retry keeps only the answer
  { const logA = [], logB = [];
    const a = roomWrite('ABCD', { 'a/n3/u1': { k: 5 }, 'p/u1/s': 300 }, fake(['Failed to fetch'], logA));
    await roomWrite('ABCD', { 'p/u1/s': 500 }, fake([], logB));
    await a;
    out.newerKey = { first: logA[0], retry: logA[1], newer: logB[0] }; }

  // an answer fails; the host starts a new game (clears a) before the retry: nothing is sent again
  { const logA = [];
    const a = roomWrite('ABCD', { 'a/n0/u1': { k: 7 } }, fake(['http 502'], logA));
    await roomWrite('ABCD', { a: null, q: null, st: 'play' }, fake([], []));
    out.cleared = { tries: logA.length, res: await a }; }

  // a whole player written later replaces a part of it written earlier, and the other way round
  { const logA = [], logB = [];
    const a = roomWrite('ABCD', { 'p/u2': { n: 'x', s: 0 } }, fake(['Failed to fetch'], logA));
    await roomWrite('ABCD', { 'p/u2/s': 900 }, fake([], []));
    await a;
    const b = roomWrite('ABCD', { 'p/u3/s': 10 }, fake(['Failed to fetch'], logB));
    await roomWrite('ABCD', { 'p/u3': null }, fake([], []));
    await b;
    out.parts = { whole: logA.length, part: logB.length }; }

  // keys that only share a beginning (p/u1 and p/u10) don't touch, and another room doesn't count
  { const logA = [], logB = [];
    const a = roomWrite('ABCD', { 'p/u1/s': 1 }, fake(['Failed to fetch'], logA));
    await roomWrite('ABCD', { 'p/u10/s': 2 }, fake([], []));
    await roomWrite('WXYZ', { 'p/u1/s': 3 }, fake([], []));
    await a;
    out.unrelated = logA.length; }
  return out;
}
"""

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    errors = []; pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.route("**/*", lambda r: r.abort() if not r.request.url.startswith("file:") else r.continue_())
    pg.goto(GAME.as_uri() + "?debug"); pg.wait_for_function("window.__erg && typeof __erg.roomWrite === 'function'")
    o = pg.evaluate(JS)
    check("network failures are tried again", o["network"] == {"tries": 3, "res": "ok", "err": None}, o["network"])
    check("server errors (5xx) are tried again", o["server"]["tries"] == 2 and o["server"]["res"] == "ok", o["server"])
    for k, code in (("refused", 409), ("forbidden", 403), ("tooMany", 429)):
        check(f"a refusal ({code}) is not tried again", o[k] == {"tries": 1, "res": None, "err": f"http {code}"}, o[k])
    check("at most three tries", o["gaveUp"]["tries"] == 3 and o["gaveUp"]["err"] == "Failed to fetch", o["gaveUp"])
    n = o["newerKey"]
    check("a retry leaves out a key written again since (no older score after a newer one)",
          n["first"] == {"a/n3/u1": {"k": 5}, "p/u1/s": 300} and n["retry"] == {"a/n3/u1": {"k": 5}} and n["newer"] == {"p/u1/s": 500}, n)
    check("a retry after a new game cleared the answers sends nothing", o["cleared"] == {"tries": 1, "res": None}, o["cleared"])
    check("a part written later, or the whole written later, both win", o["parts"] == {"whole": 1, "part": 1}, o["parts"])
    check("p/u10 doesn't touch p/u1, another room doesn't count", o["unrelated"] == 2, o["unrelated"])
    check("page errors: none", not errors, errors[:3])
    b.close()
print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
