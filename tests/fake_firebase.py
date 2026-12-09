"""A small stand-in for the Firebase Realtime Database REST API, for tests.

Supports GET / PUT / PATCH (multi-path keys) / DELETE on /<path>.json, {".sv": "timestamp"},
queries (orderBy "$key" or a child, startAt / endAt, limitToFirst / limitToLast, shallow),
server-sent-event streaming (put / patch / keep-alive / cancel), CORS, the security rules of
database.rules.json written out by hand (room fields and sizes, the daily board read only through its
top-10 / places-above queries, write-once entries, the player count raised by exactly one), and serves
the game's static files from a folder so the page and the database share one origin.

    python3 fake_firebase.py <static-dir> [port]
"""
import hashlib, json, os, queue, re, sys, threading, time, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

TREE = {}
LOCK = threading.RLock()
LISTENERS = []                     # (path parts, queue)
LOG = []                           # (method, path) for tests
READS = []                         # every plain read: {path, query, bytes, st (the room's state, for reads in a room), full (the room's size then)}
DELAY = {"ms": 0}                  # artificial latency for writes
NO_STREAM = {"on": False}          # pretend event streams are blocked on this network
KEEPALIVE = {"s": 10}              # seconds between keep-alives (a stream that was closed is noticed at the next one)
ROOM = re.compile(r"^[A-Z2-9]{4}$")


def parts(path):
    return [p for p in path.strip("/").split("/") if p]


def get_at(parts_):
    node = TREE
    for p in parts_:
        if not isinstance(node, dict) or p not in node:
            return None
        node = node[p]
    return node


def etag(value):
    if value is None:
        return 'null_etag'
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    return '"' + hashlib.sha256(payload).hexdigest() + '"'


def resolve(v):
    if isinstance(v, dict):
        if v == {".sv": "timestamp"}:
            return int(time.time() * 1000)
        return {k: resolve(x) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        return {str(i): resolve(x) for i, x in enumerate(v) if x is not None}
    return v


def prune(v):
    if isinstance(v, dict):
        out = {k: prune(x) for k, x in v.items()}
        out = {k: x for k, x in out.items() if x is not None and x != {}}
        return out or None
    return v


def set_at(parts_, value):
    global TREE
    if not parts_:
        TREE = prune(value) or {}
        return
    node = TREE
    for p in parts_[:-1]:
        if not isinstance(node.get(p), dict):
            node[p] = {}
        node = node[p]
    value = prune(value)
    if value is None:
        node.pop(parts_[-1], None)
    else:
        node[parts_[-1]] = value
    TREE = prune(TREE) or {}


def out(v):
    """Firebase hands objects with keys 0..n back as arrays."""
    if isinstance(v, dict):
        keys = list(v.keys())
        if keys and all(k.isdigit() for k in keys):
            n = max(int(k) for k in keys)
            if len(keys) * 2 > n:
                return [out(v.get(str(i))) for i in range(n + 1)]
        return {k: out(x) for k, x in v.items()}
    return v


NUM = (int, float)
PID = re.compile(r"^u[a-z0-9]{6,16}$")
QN = re.compile(r"^n[0-9]{1,2}$")
DAY = re.compile(r"^20[0-9]{6}$")
DEV = re.compile(r"^d[a-z0-9]{8,20}$")
IDX1, IDX2 = re.compile(r"^[0-9]$"), re.compile(r"^[0-9]{1,2}$")


def is_num(v):
    return isinstance(v, NUM) and not isinstance(v, bool)


def is_str(v, n):
    return isinstance(v, str) and len(v.encode("utf-16-le")) // 2 <= n


def kids(v, key_re, ok):
    """an object whose keys all match key_re and whose values all pass ok"""
    if isinstance(v, list):
        v = {str(i): x for i, x in enumerate(v) if x is not None}
    return isinstance(v, dict) and all(key_re.match(k) and ok(x) for k, x in v.items())


def valid_room(r):
    if not isinstance(r, dict):
        return False
    cfg_k = re.compile(r"^(by|y0|y1|diff|n|t|clip|r|m|ans|hp)$")
    def cfg(c):
        if not isinstance(c, dict):
            return False
        for k, x in c.items():
            if k in ("cats", "themes", "singers"):
                if not kids(x, IDX2, lambda y, n={"cats": 8, "themes": 32, "singers": 60}[k]: is_str(y, n)):
                    return False
            elif not (cfg_k.match(k) and (is_num(x) or isinstance(x, bool) or is_str(x, 16))):
                return False
        return True
    def question(q):
        if not isinstance(q, dict) or "s" not in q or "u" not in q:
            return False
        checks = {"s": is_num, "u": lambda x: is_str(x, 800), "st": is_num,
                  "o": lambda x: kids(x, IDX1, is_num),
                  "op": lambda x: kids(x, IDX1, lambda o: kids(o, re.compile(r"^[0-3]$"), lambda y: is_num(y) or is_str(y, 200))),
                  "src": lambda x: is_str(x, 40), "art": lambda x: is_str(x, 800), "th": lambda x: is_str(x, 800),
                  "lk": lambda x: is_str(x, 800), "alt": lambda x: kids(x, IDX1, lambda y: is_str(y, 800)), "ch": is_num, "ce": is_num}
        return all(k in checks and checks[k](x) for k, x in q.items())
    def answer(a):
        checks = {"k": is_num, "t": is_num, "p": is_num, "g": lambda x: is_str(x, 40)}
        return isinstance(a, dict) and "k" in a and all(k in checks and checks[k](x) for k, x in a.items())
    def player(p):
        checks = {"n": lambda x: is_str(x, 30), "j": is_num, "hb": is_num, "s": is_num, "c": is_num, "tt": is_num}
        return isinstance(p, dict) and all(k in checks and checks[k](x) for k, x in p.items())
    checks = {"v": is_num, "bv": lambda x: is_str(x, 16), "host": lambda x: is_str(x, 24), "nm": lambda x: is_str(x, 40),
              "ts": is_num, "st": lambda x: x in ("lobby", "play", "end"), "gk": lambda x: is_str(x, 32),
              "cur": lambda x: is_num(x) and 0 <= x < 100, "at": is_num, "cfg": cfg,
              "q": lambda x: kids(x, QN, question), "a": lambda x: kids(x, QN, lambda y: kids(y, PID, answer)),
              "bad": lambda x: kids(x, QN, lambda y: kids(y, PID, lambda z: is_str(z, 12))),
              "ext": lambda x: kids(x, QN, lambda y: kids(y, re.compile(r"^e[0-9]{1,2}$"), is_num)),
              "p": lambda x: kids(x, PID, player)}
    return all(k in checks and checks[k](x) for k, x in r.items())


def valid_daily(e):
    if not isinstance(e, dict) or not all(k in e for k in ("n", "s", "c", "k", "ts")):
        return False
    ok = {"n": lambda x: is_str(x, 30) and len(x) >= 1, "s": lambda x: is_num(x) and 0 <= x <= 20000,
          "c": lambda x: is_num(x) and 0 <= x <= 5, "k": lambda x: is_num(x) and x == e["s"] * 10 + e["c"],
          "g": lambda x: is_str(x, 40), "ts": lambda x: is_num(x) and x <= time.time() * 1000 + 1000}
    return all(k in ok and ok[k](x) for k, x in e.items())


def valid_board(e):
    ok = {"n": lambda x: is_str(x, 20), "s": is_num, "c": is_num, "g": lambda x: is_str(x, 40), "ts": is_num}
    return isinstance(e, dict) and all(k in e for k in ("n", "s", "ts")) and all(k in ok and ok[k](x) for k, x in e.items())


def can_read(p, qs=None):
    qs = qs or {}
    q = lambda k: json.loads(qs[k][0]) if k in qs else None
    if len(p) >= 2 and p[0] == "rooms":
        return bool(ROOM.match(p[1]))
    if len(p) == 3 and p[0] == "daily":
        return True
    if len(p) == 2 and p[0] == "daily":
        return q("orderBy") == "k" and ((q("limitToLast") is not None and q("limitToLast") <= 10) or (q("limitToFirst") is not None and q("limitToFirst") <= 100))
    if len(p) == 2 and p[0] == "dailyN":
        return True
    if p == ["board"]:
        a, b = q("startAt"), q("endAt")
        return q("orderBy") == "$key" and isinstance(a, str) and len(a) == 9 and b == a + "~"
    return False


def area(p):
    """the node whose rules decide a write at p: (its path, kind)"""
    if len(p) >= 2 and p[0] == "rooms" and ROOM.match(p[1]):
        return p[:2], "room"
    if len(p) >= 3 and p[0] == "daily":
        return p[:3], "daily"
    if len(p) == 2 and p[0] == "dailyN":
        return p[:2], "count"
    if len(p) >= 2 and p[0] == "board":
        return p[:2], "board"
    return None, None


def can_write(writes):
    """writes: [(path, resolved value)] applied together; checks them against the rules before any is applied"""
    import copy
    global TREE
    old = TREE
    for p, _ in writes:
        a, kind = area(p)
        if a is None:
            return False
        if kind == "daily" and (len(p) != 3 or get_at(p) is not None or not DAY.match(p[1]) or not DEV.match(p[2])):
            return False
        if kind == "count" and (p != a or not DAY.match(p[1])):
            return False
        if kind == "board" and (len(p) != 2 or get_at(p) is not None):
            return False
    new = copy.deepcopy(old)
    TREE = new
    try:
        for p, v in writes:
            set_at(p, v)
        new = TREE                                  # set_at may have replaced the tree object
        for p, v in writes:
            a, kind = area(p)
            after = get_at(a)
            if kind == "room" and after is not None and not valid_room(after):
                return False
            if kind == "daily" and not valid_daily(after):
                return False
            if kind == "board" and not valid_board(after):
                return False
            if kind == "count":
                TREE = old
                before = get_at(a)
                TREE = new
                if not (is_num(after) and after == (before or 0) + 1):
                    return False
        return True
    finally:
        TREE = old


def notify(write_parts, patch_obj=None):
    for lp, q in list(LISTENERS):
        if write_parts[:len(lp)] == lp:                     # the write is at or below the listener
            rel = "/" + "/".join(write_parts[len(lp):])
            if patch_obj is not None:
                q.put(("patch", {"path": rel, "data": out(patch_obj)}))
            else:
                q.put(("put", {"path": rel, "data": out(get_at(write_parts))}))
        elif lp[:len(write_parts)] == write_parts:          # the write replaced something above the listener
            q.put(("put", {"path": "/", "data": out(get_at(lp))}))


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    static = "."

    def log_message(self, *a):
        pass

    def cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, PUT, PATCH, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Firebase-ETag, If-Match")
        self.send_header("Access-Control-Expose-Headers", "ETag")

    def reply(self, code, obj, ctype="application/json", headers=None):
        body = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.cors()
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def dbpath(self):
        u = urllib.parse.urlparse(self.path)
        if not u.path.endswith(".json"):
            return None, None
        return parts(urllib.parse.unquote(u.path[:-5])), urllib.parse.parse_qs(u.query)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"null")

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        p, qs = self.dbpath()
        if p is None:
            f = os.path.join(self.static, urllib.parse.urlparse(self.path).path.lstrip("/") or "index.html")
            if os.path.isfile(f):
                ctype = "text/html; charset=utf-8" if f.endswith(".html") else "application/octet-stream"
                return self.reply(200, open(f, "rb").read(), ctype)
            return self.reply(404, {"error": "not found"})
        LOG.append(("GET", "/".join(p)))
        if "text/event-stream" in (self.headers.get("Accept") or ""):
            if NO_STREAM["on"]:
                return self.reply(503, {"error": "streams blocked"})
            return self.stream(p)
        if not can_read(p, qs):
            return self.reply(401, {"error": "Permission denied"})
        with LOCK:
            v = get_at(p)
            ob = json.loads(qs["orderBy"][0]) if "orderBy" in qs else None
            if ob and isinstance(v, dict):
                arg = lambda k: json.loads(qs[k][0]) if k in qs else None
                key = (lambda kv: kv[0]) if ob == "$key" else (lambda kv: (kv[1].get(ob) if isinstance(kv[1], dict) else None, kv[0]))
                val = (lambda kv: kv[0]) if ob == "$key" else (lambda kv: kv[1].get(ob) if isinstance(kv[1], dict) else None)
                items = sorted(v.items(), key=key)
                if arg("startAt") is not None:
                    items = [kv for kv in items if val(kv) is not None and val(kv) >= arg("startAt")]
                if arg("startAfter") is not None:
                    items = [kv for kv in items if val(kv) is not None and val(kv) > arg("startAfter")]
                if arg("endAt") is not None:
                    items = [kv for kv in items if val(kv) is not None and val(kv) <= arg("endAt")]
                if arg("limitToFirst") is not None:
                    items = items[:arg("limitToFirst")]
                if arg("limitToLast") is not None:
                    items = items[-arg("limitToLast"):]
                v = dict(items)
            if qs.get("shallow", [""])[0] == "true" and isinstance(v, dict):
                v = {k: True for k in v}
            body = json.dumps(out(v), ensure_ascii=False).encode()
            room = get_at(p[:2]) if len(p) >= 2 and p[0] == "rooms" else None
            READS.append({"path": "/".join(p), "query": urllib.parse.urlparse(self.path).query, "bytes": len(body),
                          "st": room.get("st") if isinstance(room, dict) else None,
                          "full": len(json.dumps(out(room), ensure_ascii=False).encode()) if isinstance(room, dict) else 0})
            headers = {"ETag": etag(v)} if self.headers.get("X-Firebase-ETag") == "true" else None
            return self.reply(200, body, headers=headers)

    def stream(self, p):
        self.send_response(200)
        self.cors()
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        q = queue.Queue()

        def send(ev, data):
            self.wfile.write(f"event: {ev}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()

        try:
            if not can_read(p, {}):
                send("cancel", None)
                return
            with LOCK:
                LISTENERS.append((p, q))
                send("put", {"path": "/", "data": out(get_at(p))})
            while True:
                try:
                    ev, data = q.get(timeout=KEEPALIVE["s"])
                except queue.Empty:
                    ev, data = "keep-alive", None
                if ev == "close":
                    return
                send(ev, data)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with LOCK:
                LISTENERS[:] = [x for x in LISTENERS if x[1] is not q]
            self.close_connection = True

    def write(self, method):
        p, qs = self.dbpath()
        if p is None:
            return self.reply(404, {"error": "not found"})
        silent = qs.get("print") == ["silent"] and method in ("PUT", "PATCH")
        if DELAY["ms"]:
            time.sleep(DELAY["ms"] / 1000)
        LOG.append((method, "/".join(p)))
        val = None if method == "DELETE" else self.body()
        with LOCK:
            match = self.headers.get("If-Match")
            if match is not None and match != etag(get_at(p)):
                current = get_at(p)
                return self.reply(412, out(current), headers={"ETag": etag(current)})
            if method == "PATCH":
                if not isinstance(val, dict):
                    return self.reply(400, {"error": "Invalid data"})
                keys = list(val.keys())
                for a in keys:
                    for b in keys:
                        if a != b and (b + "/").startswith(a.rstrip("/") + "/"):
                            return self.reply(400, {"error": "Invalid data; path overlap"})
                res = {k: resolve(v) for k, v in val.items()}
                if not can_write([(p + parts(k), v) for k, v in res.items()]):
                    return self.reply(401, {"error": "Permission denied"})
                for k, v in res.items():
                    set_at(p + parts(k), v)
                notify(p, res)
                return self.reply(204, b"") if silent else self.reply(200, out(res))
            rv = resolve(val)
            if not can_write([(p, rv)]):
                return self.reply(401, {"error": "Permission denied"})
            set_at(p, rv)
            notify(p)
            return self.reply(204, b"") if silent else self.reply(200, out(rv))

    def do_PUT(self):
        self.write("PUT")

    def do_PATCH(self):
        self.write("PATCH")

    def do_DELETE(self):
        self.write("DELETE")


def start(static, port=0):
    H.static = static
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def drop_streams():
    """Simulate a network blip: every open stream is closed."""
    with LOCK:
        for _, q in LISTENERS:
            q.put(("close", None))


if __name__ == "__main__":
    s = start(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 8765)
    print("listening on", s.server_address)
    threading.Event().wait()
