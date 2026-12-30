"""Repeatable, loopback-only V3.3 I/O proof (no LLM or external endpoints)."""
import argparse
import hashlib
import json
import os
import platform
import socket
import statistics
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from v2.host import raw, parse, read, write
from v3.engine import Graph
from v3.replay import snapshot, replay
from v3.cli import execute

GOOD = {"schema": 1, "value": "synthetic"}
BODY = raw(GOOD)
CASES = ("timeout", "http_429", "http_500", "malformed_json",
         "partial_http", "schema_drift", "partial_file", "unknown_effect")


def ensure(ok, message):
    if not ok:
        raise AssertionError(message)


def digest(obj):
    return hashlib.sha256(raw(obj)).hexdigest()


def ns_ms(ns):
    return ns / 1e6


@contextmanager
def loopback():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            route = self.path
            if route == "/timeout":
                time.sleep(0.30)
            if route in ("/http_429", "/http_500"):
                self.send_error(int(route[-3:]))
                return
            data = {"/malformed_json": b'{"schema":',
                    "/partial_http": BODY[:8],
                    "/schema_drift": raw({"schema": 2, "value": "synthetic"})}.get(route, BODY)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(BODY) if route == "/partial_http" else len(data)))
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass  # Expected after a bounded client timeout.

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.daemon_threads = False  # server_close waits for the bounded timeout handler.
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        worker.start()
        try:
            yield "http://127.0.0.1:" + str(server.server_port)
        finally:
            server.shutdown()
            worker.join(timeout=2)
            ensure(not worker.is_alive(), "HTTP_SERVER_SHUTDOWN")


def contract(payload):
    """Harness adapter policy, not a claim of generic NOL schema inference."""
    value = parse(payload)
    if (not isinstance(value, dict) or set(value) != {"schema", "value"}
            or type(value["schema"]) is not int or value["schema"] != 1
            or type(value["value"]) is not str):
        raise ValueError("SCHEMA_DRIFT")
    return value


def get(url, route):
    # Disable proxy discovery: this fixture must never contact an external host.
    opener = build_opener(ProxyHandler({}))
    with opener.open(url + "/" + route, timeout=.08 if route == "timeout" else 3) as response:
        length = int(response.headers['Content-Length'])
        ensure(0 <= length <= 4096, 'BODY_LIMIT')
        return response.read()  # HTTPResponse detects premature EOF with declared length.


def accept(url, route, dest):
    obj = contract(get(url, route))
    write(dest, obj)  # Existing atomic NOL writer; reached only after contract validation.
    return read(dest)


def graph_doc(source_name):
    return {"hash_version": "framed-v1", "nodes": [
        {"id": "source", "op": "join", "value": "", "deps": [], "file": source_name},
        {"id": "validate", "op": "check", "value": BODY.decode("utf8"), "deps": ["source"]},
        {"id": "downstream", "op": "sha", "value": "validated", "deps": ["validate"]},
        {"id": "independent", "op": "sha", "value": "unrelated", "deps": []}]}


def fault_probe(root):
    source = root / "source.json"
    graphpath = root / "graph.json"
    out = root / "locked"
    write(source, GOOD)
    doc = graph_doc(source.name)
    write(graphpath, doc)
    graph = Graph(doc, root)
    graph.execute()
    baseline = graph.values.copy()
    locked = snapshot(graphpath, out)
    pinned_path = out / (locked["sha256"] + ".json")
    pinned_bytes = pinned_path.read_bytes()

    def unchanged():
        ensure(graph.values == baseline, "DOWNSTREAM_CHANGED")
        ensure(graph.sources["source"] == BODY, "VERIFIED_SOURCE_CHANGED")
        ensure(pinned_path.read_bytes() == pinned_bytes, "SNAPSHOT_CHANGED")
        ensure(replay(pinned_path, "source")["values"] == baseline, "PINNED_REPLAY_CHANGED")

    rows = []
    observed = []
    with loopback() as url:
        for name in CASES[:6]:
            t = time.perf_counter_ns()
            reason = None
            try:
                accept(url, name, source)
            except HTTPError as exc:
                ensure(name in ("http_429", "http_500") and exc.code == int(name[-3:]), "WRONG_HTTP_ERROR")
                reason = name
            except (TimeoutError, socket.timeout, URLError) as exc:
                ensure(name == "timeout" and (isinstance(exc, TimeoutError)
                       or isinstance(getattr(exc, "reason", None), TimeoutError)), "WRONG_TIMEOUT")
                reason = "timeout"
            except IncompleteRead:
                ensure(name == "partial_http", "WRONG_TRUNCATION")
                reason = "partial_http"
            except (ValueError, KeyError) as exc:
                ensure(name in ("malformed_json", "schema_drift"), "WRONG_PAYLOAD_ERROR")
                if name == "schema_drift":
                    ensure(str(exc) == "SCHEMA_DRIFT", "WRONG_SCHEMA_GUARD")
                reason = name
            ensure(reason is not None, "SILENT_ACCEPTANCE:" + name)
            ensure(source.read_bytes() == BODY, "REJECTED_INPUT_PUBLISHED")
            ensure(graph.poll() == [], "REJECTED_INPUT_REEXECUTED")
            unchanged()
            elapsed = ns_ms(time.perf_counter_ns() - t)
            ensure(accept(url, "good", source) == GOOD, "READ_RECOVERY_FAILED")
            ensure(graph.poll() == [], "RECOVERY_CHANGED_VALIDATED_RESULT")
            unchanged()
            rows.append({"fault": name, "isolated": True, "recovery": "corrected original read verified", "silent_corruption": 0})
            observed.append({"fault": name, "detect_and_verify_ms": elapsed})

    t = time.perf_counter_ns()
    # A genuinely partial producer write (not the NOL atomic writer).
    source.write_bytes(BODY[:8])
    try:
        read(source)
    except ValueError:
        pass
    else:
        raise AssertionError("PARTIAL_FILE_READ_ACCEPTED")
    try:
        graph.poll()
    except ValueError as exc:
        ensure(str(exc) == "FAULT", "WRONG_GRAPH_FAULT")
    else:
        raise AssertionError("PARTIAL_FILE_PUBLISHED")
    unchanged()
    elapsed = ns_ms(time.perf_counter_ns() - t)
    write(source, GOOD)
    ensure(read(source) == GOOD and graph.poll() == [], "PARTIAL_FILE_RECOVERY_FAILED")
    unchanged()
    rows.append({"fault": "partial_file", "isolated": True, "recovery": "corrected original file verified",
                 "silent_corruption": 0})
    observed.append({"fault": "partial_file", "detect_and_verify_ms": elapsed})

    # The finite effect actually writes a local snapshot, then fails before
    # outcome journaling. A duplicate ID must never dispatch a second effect.
    txid = "a" * 32
    count = []
    effect_dir = root / "effect"
    args = [str(graphpath), str(effect_dir)]

    def failed(op, path, folder):
        count.append(1)
        snapshot(Path(path), Path(folder))
        raise OSError("synthetic interruption after local effect")

    def forbidden(*_):
        count.append(1)
        raise AssertionError("DUPLICATE_DISPATCH")

    t = time.perf_counter_ns()
    with patch.dict(os.environ, {"NOL_AUDIT_ROOT": str(root)}):
        os.environ.pop("NOL_AUDIT_EXPECTED_HEAD", None)
        first, code = execute("snapshot", args, failed, transaction_id=txid)
        dup, duplicate_code = execute("snapshot", args, forbidden, transaction_id=txid)
        ensure((code, duplicate_code) == (4, 4), "INCORRECT_UNKNOWN_EXIT")
        ensure(first["transaction_status"] == dup["transaction_status"] == "UNKNOWN", "UNKNOWN_LOST")
        ensure(not first["retry_safe"] and not dup["retry_safe"] and dup["duplicate"], "UNSAFE_RETRY")
        ensure(len(count) == 1, "DUPLICATE_EFFECT")
        ensure(replay(effect_dir / pinned_path.name)["values"] == baseline, "EFFECT_PROOF_CHANGED")
    unchanged()
    rows.append({"fault": "unknown_effect", "isolated": True, "recovery": "HOLD, operator reconciliation required",
                 "silent_corruption": 0, "transaction_exit_codes": [code, duplicate_code],
                 "effect_count": len(count)})
    observed.append({"fault": "unknown_effect", "detect_and_verify_ms": ns_ms(time.perf_counter_ns() - t)})
    ensure(tuple(row["fault"] for row in rows) == CASES, "INCOMPLETE_FAULT_COVERAGE")
    return rows, observed, locked["sha256"], digest(baseline)


def discovery(root, size=10000):
    # Actual graph construction + exact address lookup, compared to a linear scan.
    # This is not a semantic search or a real network/remote registry benchmark.
    nodes = [{"id": "node-%05d" % i, "op": "sha", "value": str(i), "deps": []}
             for i in range(size)]
    target = [nodes[(i * 997 + size - 1) % size]["id"] for i in range(100)]
    t = time.perf_counter_ns()
    graph = Graph({"nodes": nodes}, root)
    build_ms = ns_ms(time.perf_counter_ns() - t)
    graph.execute()
    timings = {"indexed_exact_100_lookup_ms": [], "linear_exact_100_lookup_ms": []}
    def indexed():
        return [graph.nodes[key]["id"] for key in target]
    def linear():
        return [next(n["id"] for n in nodes if n["id"] == key) for key in target]
    for turn in range(10):
        funcs = [("indexed_exact_100_lookup_ms", indexed), ("linear_exact_100_lookup_ms", linear)]
        if turn % 2:
            funcs.reverse()
        for name, f in funcs:
            t = time.perf_counter_ns()
            result = f()
            timings[name].append(ns_ms(time.perf_counter_ns() - t))
            ensure(result == target, "DISCOVERY_DIVERGENCE")
    key = target[-1]
    t = time.perf_counter_ns()
    ensure(graph.execute([key]) == [key], "COLD_SELECTIVE_WRONG")
    cold = ns_ms(time.perf_counter_ns() - t)
    t = time.perf_counter_ns()
    ensure(graph.execute([key]) == [key], "WARM_SELECTIVE_WRONG")
    warm = ns_ms(time.perf_counter_ns() - t)
    return {"node_count": size, "queries_per_round": len(target), "rounds": 10,
            "result_sha256": digest(target), "selected_execution_count": 1}, {
            "graph_build_ms": build_ms, "first_selective_after_full_ms": cold, "warm_selective_ms": warm,
            "raw_ms": timings, "median_ms": {k: statistics.median(v) for k, v in timings.items()}}


def run():
    start = time.perf_counter_ns()
    with tempfile.TemporaryDirectory(prefix="nol-v33-io-") as folder:
        with patch.dict(os.environ, {"NOL_BACKEND": "python"}):
            rows, times, pinned, values = fault_probe(Path(folder))
            discovery_result, stats = discovery(Path(folder))
    deterministic = {"fault_cases": rows, "silent_corruption": sum(row["silent_corruption"] for row in rows),
                     "pinned_snapshot_sha256": pinned, "graph_values_sha256": values,
                     "discovery": discovery_result, "runtime_llm_calls": 0}
    return {"verdict": "PASS", "result_sha256": digest(deterministic),
            "deterministic": deterministic, "measurements": {"fault_timings": times,
            "discovery": stats, "wall_ms": ns_ms(time.perf_counter_ns() - start),
            "os": platform.system(), "python": platform.python_version()},
            "limitations": ["Synthetic loopback HTTP and temporary local files only.",
                            "Schema/HTTP validation is an explicit fixture adapter; not generic platform interception.",
                            "UNKNOWN transaction is intentionally not automatically repaired; other retries restore the original validated fixture, not a changed payload.",
                            "Discovery measures exact graph IDs on generated 10K graph, not semantic search.",
                            "Timings vary by CPU, filesystem, scheduler and environment."]}


def markdown(receipt):
    if receipt["verdict"] != "PASS":
        return "# V3.3 I/O proof - FAIL\n\n" + receipt["reason"] + "\n"
    d = receipt["deterministic"]
    m = receipt["measurements"]
    lines = ["# V3.3 local I/O proof", "", "Verdict: PASS",
             "", "Result SHA-256: " + receipt["result_sha256"], "",
             "| Fault | Isolated | Recovery | Silent corruption |", "|---|---|---|---:|"]
    for row in d["fault_cases"]:
        lines.append("| %s | yes | %s | %d |" % (row["fault"], row["recovery"], row["silent_corruption"]))
    stats = m["discovery"]
    lines.extend(["", "## Discovery Tax (exact ID lookup)", "",
                  "N=%d; %d queries x %d rounds." % (d["discovery"]["node_count"], d["discovery"]["queries_per_round"], d["discovery"]["rounds"]),
                  "- Graph build: %.6f ms" % stats["graph_build_ms"],
                  "- First selective execution after priming: %.6f ms" % stats["first_selective_after_full_ms"],
                  "- Warm selective execution: %.6f ms" % stats["warm_selective_ms"]])
    lines.extend("- %s median: %.6f ms" % (name, value) for name, value in stats["median_ms"].items())
    lines.extend(["- Full actual wall time: %.3f ms" % m["wall_ms"],
                  "- Runtime LLM calls: 0", "", "## Limits", ""])
    lines.extend("- " + line for line in receipt["limitations"])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, help="Write JSON receipt to this file")
    parser.add_argument("--md", type=Path, help="Write Markdown receipt to this file")
    parser.add_argument("--format", choices=("json", "md"), default="json")
    args = parser.parse_args()
    try:
        result = run()
        code = 0
    except Exception as exc:
        result = {"verdict": "FAIL", "reason": type(exc).__name__ + (": " + str(exc) if str(exc).replace(":", "").replace("_", "").isalnum() and str(exc).isupper() and len(str(exc)) < 128 else "")}
        code = 1
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf8")
    if args.md:
        args.md.parent.mkdir(parents=True, exist_ok=True)
        args.md.write_text(markdown(result), encoding="utf8")
    print(markdown(result) if args.format == "md" else json.dumps(result, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
