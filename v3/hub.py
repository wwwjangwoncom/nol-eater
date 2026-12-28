import grpc, re, threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from v2.host import raw, parse, call, check
from v2.packs import verify


def validate(pack, key):
    m = pack["manifest"]
    check(key == pack["public"] and set(m) == {"name", "version", "nodes"})
    check(
        re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", m["version"])
    )
    check(re.fullmatch("[a-z][a-z0-9_-]{0,63}", m["name"]))
    check(
        m["nodes"]
        and all(
            set(n) == {"id", "op", "value", "deps"}
            and isinstance(n["value"], str)
            and isinstance(n["id"], str)
            and isinstance(n["deps"], list)
            and n["op"] in ("sha", "join", "check")
            for n in m["nodes"]
        )
    )
    call("plan", nodes=m["nodes"])
    return call("verify_pack", **pack)


@contextmanager
def hub(packs, key, http=0, rpc=0):
    db = {}
    for p in packs:
        validate(p, key)
        m = p["manifest"]
        pin = m["name"] + "@" + m["version"]
        check(pin not in db)
        db[pin] = raw(p)

    def request(method, q):
        if method == "Search":
            return raw(sorted(k for k in db if q.get("q", "") in k))
        check(method == "Download")
        return db[q["pin"]]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            u = urlsplit(self.path)
            try:
                b = request(
                    {"/search": "Search", "/download": "Download"}[u.path],
                    {k: v[0] for k, v in parse_qs(u.query).items()},
                )
            except Exception:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

    def route(method):
        def rpc_fn(data, ctx):
            try:
                return request(method, parse(data))
            except Exception:
                ctx.abort(grpc.StatusCode.NOT_FOUND, "unknown pin")

        return grpc.unary_unary_rpc_method_handler(rpc_fn)

    with ThreadingHTTPServer(("127.0.0.1", http), Handler) as srv, ThreadPoolExecutor(
        4
    ) as pool:
        g = grpc.server(pool)
        g.add_generic_rpc_handlers(
            (
                grpc.method_handlers_generic_handler(
                    "nol.Hub", {m: route(m) for m in ("Search", "Download")}
                ),
            )
        )
        port = g.add_insecure_port("127.0.0.1:" + str(rpc))
        g.start()
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            yield srv.server_port, port
        finally:
            srv.shutdown()
            t.join()
            g.stop(0).wait()
