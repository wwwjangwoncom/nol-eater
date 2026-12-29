from v2.host import call, safe, read, raw, check
import hashlib, time, sys, os, orjson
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
        if err.winerror == 2:
            raise FileNotFoundError(str(path)) from err
        if err.winerror in (5, 32):
            raise PermissionError(str(path)) from err
        raise
    with os.fdopen(
        msvcrt.open_osfhandle(handle.Detach(), os.O_RDONLY | os.O_BINARY), "rb"
    ) as f:
        return f.read()


def decode_source(data):
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as err:
        raise ValueError("HOLD:SOURCE_INVALID_UTF8") from err


class Graph:
    def __init__(self, doc, root):
        if "hash_version" in doc:
            check(doc["hash_version"] == "framed-v1", "INVALID")
            self.hash_version = "framed-v1"
        else:
            self.hash_version = None
        self.layers = call("plan", nodes=doc["nodes"])
        self.nodes = {n["id"]: n.copy() for n in doc["nodes"]}
        self.files = {
            k: safe(root, n["file"]) for k, n in self.nodes.items() if "file" in n
        }
        self.values = {}
        self.sources = {}
        for k, p in self.files.items():
            raw_bytes = source_bytes(p)
            self.sources[k] = raw_bytes
            self.nodes[k]["value"] = decode_source(raw_bytes)

    def task(self, k):
        n = self.nodes[k]
        t = dict(
            kind=n["op"], inputs=[self.values[j] for j in n["deps"]], value=n["value"]
        )
        if self.hash_version is not None:
            t["hash_version"] = self.hash_version
        return t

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
                        if self.hash_version == "framed-v1":
                            val = n["value"]
                            inputs = [self.values[j] for j in deps]
                            check(
                                type(val) is str
                                and all(type(x) is str for x in inputs),
                                "INVALID",
                            )
                            vb = val.encode("utf-8")
                            parts = [
                                b"NOL-EVAL-SHA-FRAME-V1:",
                                f"{len(vb)}:".encode("ascii"),
                                vb,
                                f"{len(inputs)}:".encode("ascii"),
                            ]
                            for x in inputs:
                                xb = x.encode("utf-8")
                                parts.append(f"{len(xb)}:".encode("ascii"))
                                parts.append(xb)
                            self.values[k] = hashlib.sha256(b"".join(parts)).hexdigest()
                        else:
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
        snapshot = {}
        for k, p in self.files.items():
            raw_bytes = source_bytes(p)
            snapshot[k] = (raw_bytes, decode_source(raw_bytes))
        changed = set()
        for k, (raw_bytes, value) in snapshot.items():
            if value != self.nodes[k]["value"]:
                self.sources[k] = raw_bytes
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
