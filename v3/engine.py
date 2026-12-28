from v2.host import call, safe, read, raw, check
import time, sys, os, orjson
from v2.host import batch, sha


def encode_graph(doc):
    return orjson.dumps(doc, option=orjson.OPT_SORT_KEYS | orjson.OPT_APPEND_NEWLINE)


def source_bytes(path):
    if os.name != "nt":
        return path.read_bytes()
    # Allow a publisher to atomically replace the monitored version while it is open.
    import win32file, win32con, pywintypes, msvcrt

    try:
        handle = win32file.CreateFile(
            str(path),
            win32con.GENERIC_READ,
            win32con.FILE_SHARE_READ
            | win32con.FILE_SHARE_WRITE
            | win32con.FILE_SHARE_DELETE,
            None,
            win32con.OPEN_EXISTING,
            win32con.FILE_ATTRIBUTE_NORMAL,
            None,
        )
    except pywintypes.error as err:
        if err.winerror in (2, 5, 32):
            raise PermissionError(str(path)) from err
        raise
    with os.fdopen(
        msvcrt.open_osfhandle(handle.Detach(), os.O_RDONLY | os.O_BINARY), "rb"
    ) as f:
        return f.read()


class Graph:
    def __init__(self, doc, root):
        self.layers = call("plan", nodes=doc["nodes"])
        self.nodes = {n["id"]: n.copy() for n in doc["nodes"]}
        self.files = {
            k: safe(root, n["file"]) for k, n in self.nodes.items() if "file" in n
        }
        self.values = {}
        for k, p in self.files.items():
            self.nodes[k]["value"] = source_bytes(p).decode()

    def task(self, k):
        n = self.nodes[k]
        return dict(
            kind=n["op"], inputs=[self.values[j] for j in n["deps"]], value=n["value"]
        )

    def execute(self, dirty=None):
        full = dirty is None
        changed = set(dirty or ())
        if not full and not changed:
            return []
        python = os.getenv("NOL_BACKEND", "python") == "python"
        done = []
        for layer in self.layers:
            keys = (
                layer
                if full
                else [
                    k
                    for k in layer
                    if k in changed or not changed.isdisjoint(self.nodes[k]["deps"])
                ]
            )
            if not keys:
                continue
            if python:
                for k in keys:
                    n = self.nodes[k]
                    if n["op"] == "sha":
                        deps = n["deps"]
                        suffix = (
                            self.values[deps[0]]
                            if len(deps) == 1
                            else "".join(map(self.values.__getitem__, deps))
                        )
                        self.values[k] = sha(n["value"] + suffix)
                    else:
                        self.values[k] = call("eval", **self.task(k))
            else:
                values = getattr(self, "submit", batch)(
                    [dict(op="eval", **self.task(k)) for k in keys]
                )
                self.values.update(zip(keys, values))
            if not full:
                changed.update(keys)
            done.extend(keys)
        return done

    def poll(self):
        changed = set()
        for k, p in self.files.items():
            try:
                value = source_bytes(p).decode()
            except (PermissionError, FileNotFoundError):
                continue
            if value != self.nodes[k]["value"]:
                self.nodes[k]["value"] = value
                changed.add(k)
        return self.execute(changed) if changed else []


def watch(path, events=None):
    import subprocess, contextlib
    from .audit import record
    from v2.host import commands, parse

    g = Graph(read(path), path.parent)
    with contextlib.ExitStack() as stack:
        lang = os.getenv("NOL_BACKEND", "python")
        if lang != "python":
            proc = stack.enter_context(
                subprocess.Popen(
                    commands()[lang], stdin=subprocess.PIPE, stdout=subprocess.PIPE
                )
            )
            stack.callback(proc.stdin.close)

            def submit(tasks):
                results = []
                for task in tasks:
                    proc.stdin.write(raw(task))
                    proc.stdin.flush()
                    row = parse(proc.stdout.readline())
                    check(row["ok"], row.get("error", "FAULT"))
                    results.append(row["value"])
                return results

            g.submit = submit

        def emit(ids):
            result = {k: g.values[k] for k in ids}
            sys.stdout.buffer.write(raw(result))
            sys.stdout.buffer.flush()
            record("watch", result)

        emit(g.execute())
        while events is None or events > 0:
            time.sleep(0.001)
            ids = g.poll()
            if ids:
                emit(ids)
                if events is not None:
                    events -= 1
