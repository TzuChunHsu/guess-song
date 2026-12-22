"""Look every song up on Apple Music in advance and save its preview link in previews.json.

Run by .github/workflows/previews.yml (weekly, and for new songs when the bank changes). It opens the
built game (index.html?debug) in headless Chromium and uses the game's own search and matching code,
so a saved link is exactly what the game would have found by itself.

    python3 tools/previews.py harvest PART PARTS OUT [all|missing]   # one slice of the bank
    python3 tools/previews.py merge OUT part-*.json                  # parts + the old file -> previews.json

previews-audio.json: the same with the sound links only in a short form (the game reads it first, the rest in the background)
previews.json: { "v": 1, "ts": ms, "pre": {prefixes}, "p": { "title|artist": [preview, artwork, trackId, store if not tw] } }
"""
import base64, hashlib, json, os, re, sys, time, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRE = {"u": "https://audio-ssl.itunes.apple.com/itunes-assets/", "a": "https://is1-ssl.mzstatic.com/image/thumb/"}
GAP = 3.3                     # seconds between Apple searches: ~18 a minute, under Apple's ~20


def load_old():
    f = ROOT / "previews.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {"p": {}}


def short(url, pre):
    return url[len(pre):] if url.startswith(pre) else url


def pack(link):
    """AudioPreview211/v4/ff/d9/7d/ffd97df5-…/mzaf_607….plus.aac.p.m4a -> 211~ and its 24 random bytes in base64
    (unpackLink in template.html turns it back). Links of any other shape stay as they are."""
    m = re.fullmatch(r"AudioPreview(\d+)/v4/(..)/(..)/(..)/(\2\3\4[0-9a-f]{2}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/mzaf_([1-9]\d*)\.plus\.aac\.p\.m4a", link)
    if not m or int(m[6]) >= 1 << 64:
        return link
    return m[1] + "~" + base64.b64encode(bytes.fromhex(m[5].replace("-", "")) + int(m[6]).to_bytes(8, "big")).decode()


def harvest(part, parts, out, mode):
    from playwright.sync_api import sync_playwright
    old = load_old()["p"]
    res, log = {}, {"part": part, "ok": 0, "miss": 0, "error": 0, "errors": []}
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.route(re.compile(r"https://fonts\..*"), lambda r: r.abort())
        pg.goto((ROOT / "index.html").as_uri() + "?debug")
        pg.wait_for_function("window.__erg && __erg.BANK.length > 0")
        keys = sorted(pg.evaluate("__erg.BANK.map(s => s.title + '|' + s.artist)"))
        mine = [k for i, k in enumerate(keys) if i % parts == part and (mode == "all" or k not in old)]
        print(f"part {part}/{parts}: {len(mine)} songs", flush=True)
        for n, k in enumerate(mine):
            # Taiwan's store first; then the store of the song's own country (a few songs aren't sold in Taiwan,
            # their previews play anywhere all the same)
            terms = pg.evaluate("""k => { const s = __erg.BANK.find(x => x.title + '|' + x.artist === k); const t = __erg.appleTerm(s);
              const home = { en: 'US', jp: 'JP', kr: 'KR', yue: 'HK', ot: 'US' }[s.cat] || 'US';
              return [...new Set([t, __erg.toS(t), s.track])].map(x => [x, 'TW']).concat([[t, home]], home !== 'US' ? [[t, 'US']] : []); }""", k)
            # stop at the first plain studio match; a live, re-recorded or other named version (score under 10)
            # keeps looking in the other stores and the best one found wins: 宇多田ヒカル〈光〉 is only live in Taiwan's store
            hit, failed, store = None, 0, "TW"
            for t, st in terms:
                one = None
                for attempt in range(3):
                    time.sleep(GAP)
                    try:
                        one = pg.evaluate("async ([k, t, c]) => { const s = __erg.BANK.find(x => x.title + '|' + x.artist === k); const r = await __erg.searchItunes(s, t, c); return r.length ? r[0] : null; }", [k, t, st])
                        break
                    except Exception as e:                       # refused (rate limit) or timed out: rest, try again
                        failed += 1
                        log["errors"].append(f"{k} / {t}: {str(e).splitlines()[0][:120]}")
                        time.sleep(30 * (attempt + 1))
                if one and (not hit or one.get("sc", 0) > hit.get("sc", 0)):
                    hit, store = one, st
                if hit and hit.get("sc", 0) >= 10:
                    break
            if hit and hit.get("u"):
                tid = re.search(r"[?&]i=(\d+)", hit.get("link") or "")
                pic = re.sub(r"/\d+x\d+bb\.[a-z]+$", "", hit.get("thumb") or "")
                res[k] = [short(hit["u"], PRE["u"]), short(pic, PRE["a"]), tid.group(1) if tid else ""] + ([store.lower()] if store != "TW" else [])
                log["ok"] += 1
                log.setdefault("years", {})[k] = hit.get("y", "")     # Apple's release year, to check the bank's
            elif failed:
                log["error"] += 1
            else:
                log["miss"] += 1
                # what Apple did answer, to see why nothing matched (a different title or artist name)
                try:
                    time.sleep(GAP)
                    raw = pg.evaluate("""async t => { const d = await __erg.jsonp('https://itunes.apple.com/search?term=' + encodeURIComponent(t) + '&country=TW&media=music&entity=song&limit=5', 7000);
                      return ((d && d.results) || []).map(r => r.trackName + ' | ' + r.artistName); }""", terms[0][0])
                    log.setdefault("seen", {})[k] = raw
                except Exception:
                    pass
            if n % 25 == 0:
                print(f"  {n}/{len(mine)} ok {log['ok']} miss {log['miss']} error {log['error']}", flush=True)
        b.close()
    log["errors"] = log["errors"][:40]
    pathlib.Path(out).write_text(json.dumps({"p": res, "log": log}, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(log, ensure_ascii=False))


def merge(out, files):
    old = load_old()["p"]
    new, logs = {}, []
    for f in files:
        d = json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
        new.update(d["p"]); logs.append(d["log"])
    # every song still in the bank: the fresh link if found now, else the one saved before
    sys.path.insert(0, str(ROOT / "src"))
    bank = set()
    sec = None
    bank_text = (ROOT / "src" / "bank.txt").read_text(encoding="utf-8")
    for line in bank_text.splitlines():
        if not line.strip() or line.startswith("#") or line.startswith("@"):
            continue
        f = line.split("|")
        t, a = f[:2]
        score = len(f) > 4 and "score" in f[3].split(",")      # a film melody is filed under its film (the answer)
        bank.add((f[4].split(":", 1)[1] if score else t.split("/")[0]) + "|" + a)
    merged = {k: new.get(k) or old.get(k) for k in sorted(bank) if new.get(k) or old.get(k)}
    bank_hash = hashlib.sha1(bank_text.encode("utf-8")).hexdigest()[:12]      # which song list these links were saved for
    doc = {"v": 1, "ts": int(time.time() * 1000), "bank": bank_hash, "pre": PRE, "p": merged}
    pathlib.Path(out).write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    # the sound links alone: what a game needs to start, about half the download. Songs pinned to one recording keep their track id.
    pinned = set(re.findall(r"'([^']+)': \d+", re.search(r"PINNED_APPLE_TRACKS = \{(.*?)\}", (ROOT / "src" / "template.html").read_text(encoding="utf-8")).group(1)))
    audio = {"v": 2, "ts": doc["ts"], "pre": PRE, "s": {}}      # by singer: { artist: { title: link } }
    for k, v in merged.items():
        t, a = k.rsplit("|", 1)
        audio["s"].setdefault(a, {})[t] = [pack(v[0]), v[2]] if k in pinned else pack(v[0])
    pathlib.Path(out).with_name("previews-audio.json").write_text(json.dumps(audio, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    seen = {k: v for l in logs for k, v in l.pop("seen", {}).items() if k not in merged}
    years = {k: v for l in logs for k, v in l.pop("years", {}).items()}
    names = {pathlib.Path(f).name for f in files}
    parts_missing = [i for i in range(int(os.environ.get("PREVIEW_PARTS", "8"))) if f"part-{i}.json" not in names]
    summary = {"songs": len(bank), "bank": bank_hash, "parts_missing": parts_missing, "saved": len(merged), "found_now": len(new),
               "missing": sorted(bank - set(merged)), "apple_answered": seen, "apple_years": years, "parts": logs}
    (ROOT / "previews-log.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(merged)}/{len(bank)} songs have a saved link ({len(new)} found now)")


if __name__ == "__main__":
    if sys.argv[1] == "harvest":
        harvest(int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else "all")
    else:
        merge(sys.argv[2], sys.argv[3:])
