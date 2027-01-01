from v2.host import call, safe, read, raw, check
import hashlib, time, sys, os, orjson
from v2.host import batch, sha
from types import MappingProxyType
from .envfp import fingerprint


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


class _Node(dict):
    """Mutable operation/value state; topology is frozen for the graph lifetime."""

    __slots__ = ()

    def __setitem__(self, key, value):
        if key in ("id", "deps", "file"):
            raise TypeError("Graph topology is immutable; construct a new Graph")
        super().__setitem__(key, value)

    def __delitem__(self, key):
        if key in ("id", "deps", "file"):
            raise TypeError("Graph topology is immutable; construct a new Graph")
        super().__delitem__(key)

    def update(self, *args, **kwargs):
        values = dict(*args, **kwargs)
        if any(k in values for k in ("id", "deps", "file")):
            raise TypeError("Graph topology is immutable; construct a new Graph")
        super().update(values)

    def setdefault(self, key, default=None):
        if key in self:
            return self[key]
        self[key] = default
        return default

    def pop(self, key, *args):
        if key in ("id", "deps", "file"):
            raise TypeError("Graph topology is immutable; construct a new Graph")
        return super().pop(key, *args)

    def popitem(self):
        if not self:
            raise KeyError("popitem(): dictionary is empty")
        key = next(reversed(self))
        return key, self.pop(key)

    def clear(self):
        raise TypeError("Graph topology is immutable; construct a new Graph")

    def __ior__(self, other):
        self.update(other)
        return self


class Graph:
    def __init__(self, doc, root):
        if "hash_version" in doc:
            check(doc["hash_version"] == "framed-v1", "INVALID")
            self.hash_version = "framed-v1"
        else:
            self.hash_version = None
        self._layers = tuple(tuple(layer) for layer in call("plan", nodes=doc["nodes"]))
        nodes = {}
        for n in doc["nodes"]:
            node = n.copy()
            node["deps"] = tuple(n["deps"])
            nodes[node["id"]] = _Node(node)
        self.nodes = MappingProxyType(nodes)
        # Full/cold runs do not pay for the reverse index; construct once on a
        # relevant incremental request, since topology cannot change.
        self._dependents = None
        self._order = None
        self.files = {
            k: safe(root, n["file"]) for k, n in self.nodes.items() if "file" in n
        }
        self.values = {}
        self._execution_env = None
        self._verified_environment_nodes = set()
        self.last_execution_receipt = None
        self.sources = {}
        for k, p in self.files.items():
            raw_bytes = source_bytes(p)
            self.sources[k] = raw_bytes
            self.nodes[k]["value"] = decode_source(raw_bytes)

    @property
    def layers(self):
        # A caller can inspect the old list shape without mutating internal topology.
        return [list(layer) for layer in self._layers]

    def task(self, k, lookup=None):
        n = self.nodes[k]
        if lookup is None:
            lookup = self.values.__getitem__
        t = dict(
            kind=n["op"], inputs=[lookup(j) for j in n["deps"]], value=n["value"]
        )
        if self.hash_version is not None:
            t["hash_version"] = self.hash_version
        return t

    def _dirty_layers(self, dirty):
        seen = {k for k in dirty if k in self.nodes}
        if not seen:
            return []
        if len(seen) == len(self.nodes):
            return self._layers
        if self._dependents is None:
            dependents = {}
            for k, n in self.nodes.items():
                for d in dict.fromkeys(n["deps"]):
                    dependents.setdefault(d, []).append(k)
            self._dependents = {k: tuple(v) for k, v in dependents.items()}
            self._order = {
                k: li for li, layer in enumerate(self._layers) for k in layer
            }
        stack = list(seen)
        while stack:
            u = stack.pop()
            for v in self._dependents.get(u, ()):
                if v not in seen:
                    seen.add(v)
                    stack.append(v)
        if len(seen) == len(self.nodes):
            return self._layers
        by_layer = {}
        for k in seen:
            li = self._order[k]
            by_layer.setdefault(li, []).append(k)
        return [sorted(by_layer[li]) for li in sorted(by_layer)]

    def execute(self, dirty=None):
        environment_sha256 = fingerprint()["sha256"]
        env_changed = self._execution_env is not None and self._execution_env != environment_sha256
        full = dirty is None or env_changed
        if full:
            work_layers = self._layers
        else:
            if not dirty:
                return []
            work_layers = self._dirty_layers(dirty)
            if not work_layers:
                return []
        python = os.getenv("NOL_BACKEND", "python") == "python"
        done = []
        # Compute into a local write set. A failed node never publishes partial results.
        staged = {}
        if work_layers is self._layers:
            lookup = staged.__getitem__
        else:
            def lookup(k):
                return staged[k] if k in staged else self.values[k]
        for keys in work_layers:
            if not keys:
                continue
            if python:
                for k in keys:
                    n = self.nodes[k]
                    if n["op"] == "sha":
                        deps = n["deps"]
                        if self.hash_version == "framed-v1":
                            val = n["value"]
                            inputs = [lookup(j) for j in deps]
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
                            staged[k] = hashlib.sha256(b"".join(parts)).hexdigest()
                        else:
                            suffix = (
                                lookup(deps[0])
                                if len(deps) == 1
                                else "".join(map(lookup, deps))
                            )
                            staged[k] = sha(n["value"] + suffix)
                    else:
                        staged[k] = call("eval", **self.task(k, lookup))
            else:
                values = getattr(self, "submit", batch)(
                    [dict(op="eval", **self.task(k, lookup)) for k in keys]
                )
                staged.update(zip(keys, values))
            done.extend(keys)
        check(fingerprint()["sha256"] == environment_sha256, "ENVIRONMENT_CHANGED")
        self.values.update(staged)
        self._execution_env = environment_sha256
        if env_changed: self._verified_environment_nodes.clear()
        reused_verified=len(self._verified_environment_nodes.difference(done))
        self._verified_environment_nodes.difference_update(done)
        for k in done:
            if all(d in self._verified_environment_nodes for d in self.nodes[k]["deps"]): self._verified_environment_nodes.add(k)
        self.last_execution_receipt = dict(environment_sha256=environment_sha256, executed=len(done), reused=len(self.nodes)-len(done), environment_changed=env_changed, reused_current_environment=reused_verified, reused_unknown_environment=len(self.nodes)-len(done)-reused_verified, executed_with_unknown_dependencies=sum(k not in self._verified_environment_nodes for k in done), environment_scope="CURRENT_RUNTIME_NOT_RESTORED_PROVENANCE")
        return done

    def poll(self):
        snapshot = {}
        for k, p in self.files.items():
            raw_bytes = source_bytes(p)
            snapshot[k] = (raw_bytes, decode_source(raw_bytes))
        previous = {}
        for k, (raw_bytes, value) in snapshot.items():
            if value != self.nodes[k]["value"]:
                previous[k] = (self.sources[k], self.nodes[k]["value"])
                self.sources[k] = raw_bytes
                self.nodes[k]["value"] = value
        if not previous:
            return self.execute([])
        try:
            return self.execute(previous)
        except Exception:
            # A failed update stays pending and can be retried after correction.
            for k, (raw_bytes, value) in previous.items():
                self.sources[k] = raw_bytes
                self.nodes[k]["value"] = value
            raise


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
