from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.client import HTTPConnection
from contextlib import contextmanager
from threading import Thread
from v2.host import check, parse, call, raw, read
from .engine import Graph


def evaluate(task):
    return call("eval", **task)


@contextmanager
def worker(port=0):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            try:
                check(self.path == "/eval")
                n = int(self.headers["Content-Length"])
                check(0 < n <= 2000000)
                result = raw(evaluate(parse(self.rfile.read(n))))
            except Exception:
                return self.send_error(400)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(result)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as s:
        t = Thread(target=s.serve_forever, daemon=True)
        t.start()
        try:
            yield s.server_port
        finally:
            s.shutdown()
            t.join()


def remote(port, q):
    c = HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        c.request("POST", "/eval", raw(q))
        r = c.getresponse()
        check(r.status == 200)
        return parse(r.read())
    finally:
        c.close()


def schedule(path, *ports):
    g = Graph(read(path), path.parent)
    with ThreadPoolExecutor(len(ports)) if ports else ProcessPoolExecutor(2) as pool:
        for layer in g.layers:
            jobs = {
                k: (
                    pool.submit(remote, int(ports[i % len(ports)]), g.task(k))
                    if ports
                    else pool.submit(evaluate, g.task(k))
                )
                for i, k in enumerate(layer)
            }
            g.values.update({k: f.result() for k, f in jobs.items()})
    return g.values
