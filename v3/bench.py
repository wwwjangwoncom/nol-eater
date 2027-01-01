import math, time, psutil, csv
from v2.host import raw, read, write, call, sha, check
from .engine import Graph, encode_graph
import hashlib
from collections import OrderedDict
# Trusted in-process anchor; persistent JSON is not self-authenticating.
_CACHE_ANCHORS = OrderedDict()
_MAX_ANCHORS = 128


def dataset(n):
    return dict(
        nodes=[
            dict(
                id=str(i), op="sha", value=str(i), deps=[] if i < 10 else [str(i % 10)]
            )
            for i in range(n)
        ]
    )


def cache_key(doc, g):
    from .envfp import fingerprint
    h = hashlib.sha256()
    h.update(b"nol-bench-cache-v2\0")
    h.update(bytes.fromhex(fingerprint()["sha256"]))
    h.update(encode_graph(doc)[:-1])
    for k in sorted(g.files):
        raw_bytes = g.sources[k]
        h.update(b"\x00")
        h.update(k.encode("utf-8"))
        h.update(b"\x00")
        h.update(str(len(raw_bytes)).encode("ascii"))
        h.update(b":")
        h.update(raw_bytes)
    return h.hexdigest()


def execute(doc, path):
    g = Graph(doc, path.parent)
    key = cache_key(doc, g)
    anchor_key = str(path.resolve())
    anchor = _CACHE_ANCHORS.get(anchor_key)
    if path.exists() and anchor is not None:
        try:
            data = read(path)
            if (key == data["key"] and hashlib.sha256(raw(data)).hexdigest() == anchor
                    and data["digest"] == call("lock", manifest=data["values"])):
                _CACHE_ANCHORS.move_to_end(anchor_key)
                return data["digest"]
        except (ValueError, KeyError, TypeError, OSError):
            pass
    # Unanchored or changed disk record is never accepted as a cache hit.
    g.execute()
    digest = call("lock", manifest=g.values)
    record = dict(key=key, digest=digest, values=g.values, environment_sha256=g.last_execution_receipt["environment_sha256"])
    write(path, record)
    _CACHE_ANCHORS[anchor_key] = hashlib.sha256(raw(record)).hexdigest()
    _CACHE_ANCHORS.move_to_end(anchor_key)
    while len(_CACHE_ANCHORS) > _MAX_ANCHORS:
        _CACHE_ANCHORS.popitem(last=False)
    return digest


def bench(d, proof):
    proc = psutil.Process()
    rows = []
    summary = []
    for n in [100, 1000, 10000, 50000]:
        doc = dataset(n)
        path = d / "cache"
        for i in range(30):
            path.unlink(missing_ok=True)
            for state in ["cold", "warm"]:
                start = time.perf_counter_ns()
                h = execute(doc, path)
                ns = time.perf_counter_ns() - start
                if state == "cold":
                    expected = h
                check(h == expected)
                rows.append(
                    dict(
                        nodes=n,
                        run=i,
                        state=state,
                        ns=ns,
                        rss=proc.memory_info().rss,
                        disk=path.stat().st_size,
                        sha256=h,
                    )
                )
        for state in ["cold", "warm"]:
            subset = [r for r in rows if r["nodes"] == n and r["state"] == state]
            vals = sorted(r["ns"] for r in subset)
            summary.append(
                dict(
                    nodes=n,
                    state=state,
                    **{
                        "p" + str(p): vals[math.ceil(0.3 * p) - 1] for p in (50, 95, 99)
                    },
                    rss=max(r["rss"] for r in subset),
                    disk=subset[0]["disk"]
                )
            )
        print(n, flush=True)
    with (proof / "bench.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    write(proof / "bench.json", rows)
    return summary
