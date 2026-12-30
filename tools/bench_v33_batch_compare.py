#!/usr/bin/env python3
"""V3.3 same-machine whole verified 1K batch comparison; benchmark not a release gate."""
import argparse
import hashlib
import importlib.util
import json
import math
import pathlib
import platform
import statistics
import subprocess
import sys
import time
import tracemalloc
from contextlib import ExitStack
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE_SHA = "94d3d510599e05e7284f246d32aab0e5eca494cc"
FIXTURE_SHA = "172d82114a9623e3a09ba9e298c83ba85354ec70c28fad9aa70beecfce60d570"
GOLD_SHA = "ede1a70e7d35a30b5665225cf6bf860687f70a566ee65dd9c0e99884be536726"
NODE = "p_bench.patec_3way.v1"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf8")


def load_module(folder, name):
    spec = importlib.util.spec_from_file_location(name, folder / "nol.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def repo_sha(folder):
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=folder, text=True).strip()


def fixture(folder):
    data = (folder / "fixtures/patec_1000.jsonl").read_bytes()
    truth = (folder / "fixtures/gold.jsonl").read_bytes()
    if sha(data) != FIXTURE_SHA or sha(truth) != GOLD_SHA:
        raise ValueError("Synthetic fixture or gold checksum mismatch")
    cases = [json.loads(x) for x in data.splitlines()]
    gs = [json.loads(x) for x in truth.splitlines()]
    if len(cases) != 1000 or len(gs) != 1000 or [x["id"] for x in cases] != [x["id"] for x in gs]:
        raise ValueError("Fixture IDs or fixed denominator mismatch")
    return [{"task": x["task"], "text": x["text"]} for x in cases], [x["label"] for x in gs]


def run(mod, backend, items, labels):
    start = time.perf_counter_ns()
    result = mod.run_patec_batch(NODE, items, backend)
    expected_backend = "rust-ffi" if backend == "rust" else "python-automation"
    assert result["backend"] == expected_backend and result["extra_llm_calls"] == 0
    assert result["count"] == len(result["rows"]) == len(labels)
    aggregate = hashlib.sha256()
    for row, label in zip(result["rows"], labels):
        raw = canonical({"label": label})
        assert row["result"]["value"] == {"label": label}
        assert row["result_sha256"] == sha(raw)
        aggregate.update(raw + b"\n")
    digest = aggregate.hexdigest()
    assert digest == result["result_sha256"]
    elapsed = (time.perf_counter_ns() - start) / 1e6
    return elapsed, digest, result["native_receipt"]


def stats(samples):
    s = sorted(samples)
    return {"mean_ms": statistics.mean(s), "median_ms": statistics.median(s),
            "p95_ms": s[math.ceil(len(s) * .95)-1],
            "p99_ms": s[math.ceil(len(s) * .99)-1],
            "min_ms": s[0], "max_ms": s[-1], "spread_ms": s[-1]-s[0]}


def profile(mod, backend, items, labels):
    """Instrument calls (separate from timing; nested phases overlap, don't sum)."""
    groups = {}
    def wrap(obj, name, key):
        original = getattr(obj, name)
        def wrapped(*args, **kwargs):
            start = time.perf_counter_ns()
            value = original(*args, **kwargs)
            elapsed = time.perf_counter_ns() - start
            g = groups.setdefault(key, {"calls": 0, "elapsed_ns": 0})
            g["calls"] += 1
            g["elapsed_ns"] += elapsed
            if key == "file_read":
                g["bytes"] = g.get("bytes", 0) + len(value)
            return value
        return wrapped

    adapter = mod._patec_adapter
    with ExitStack() as exits:
        def patch(obj, name, key):
            exits.enter_context(mock.patch.object(obj, name, wrap(obj, name, key)))
        for name, key in [("_validate_patec_batch_items", "input_validation"), ("_snapshot_raw_pins", "automation_pin_snapshot"), ("_recheck_raw_pins", "automation_pin_recheck"), ("_load_patec_ref", "reference_compile"), ("_patec_batch_envelope", "output_envelope_json_sha")]:
            patch(mod, name, key)
        patch(pathlib.Path, "read_bytes", "file_read")
        patch(json, "loads", "json_loads")
        patch(json, "dumps", "json_dumps")
        patch(hashlib, "sha256", "sha256_constructor_and_initial_data")
        if backend == "rust":
            for name in ("_load_and_verify_pins", "_verify_engine_identity", "snapshot_native_pins", "recheck_native_pins"):
                patch(adapter, name, name)
            patch(adapter.VerifiedNativeBatch, "_recheck_snapshot", "native_batch_recheck")
            if adapter._engine is not None:
                patch(adapter._engine, "label", "label_validation_encoding_ffi")
                patch(adapter._engine, "f", "ctypes_ffi_call_inclusive")
        # Separate instrumented samples (overheads excluded from benchmark).
        for _ in range(3):
            run(mod, backend, items, labels)
    for g in groups.values():
        g["elapsed_ms"] = g.pop("elapsed_ns") / 1e6
        g["mean_ms_per_batch"] = g["elapsed_ms"] / 3
    tracemalloc.start()
    try:
        run(mod, backend, items, labels)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {"rounds": 3, "nested_phase_timings": groups,
            "python_tracemalloc_peak_bytes_one_batch": peak,
            "ipc_processes_warm": 0, "native_allocations_unmeasured": True}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--baseline", type=pathlib.Path, required=True)
    p.add_argument("--output", type=pathlib.Path, required=True)
    p.add_argument("--rounds", type=int, default=30)
    a = p.parse_args()
    baseline = a.baseline.resolve()
    if baseline == ROOT or repo_sha(baseline) != BASE_SHA:
        raise ValueError("Separate exact baseline 94d3d51 required")
    if subprocess.check_output(["git","--no-optional-locks","status","--porcelain"],cwd=baseline,text=True).strip():
        raise ValueError("Baseline must be clean")
    if a.rounds != 30:
        raise ValueError("Fixed repeats are 30")
    items, labels = fixture(ROOT)
    assert fixture(baseline) == (items, labels)
    mods = {"before": load_module(baseline, "nol_v33_baseline"),
            "after": load_module(ROOT, "nol_v33_candidate")}
    names = [(v,b) for v in mods for b in ("python","rust")]
    raw = []
    try:
        # Identical work and warm startup. Interleave all four arms; rotate
        # order so consistent temporal drift doesn't favor a single arm.
        for v, b in names:
            run(mods[v], b, items, labels)
        for i in range(a.rounds):
            ordered = names[i % 4:] + names[:i % 4]
            if i % 2:
                ordered = list(reversed(ordered))
            for version, backend in ordered:
                elapsed, digest, rec = run(mods[version], backend, items, labels)
                raw.append({"version":version,"backend":backend,"repeat":i,"n":1000,
                            "wall_ms":elapsed,"sha256":digest,"execution_ms":rec.get("execution_ms")})
        assert len({r["sha256"] for r in raw}) == 1
        summaries = {v+"_"+b:stats([r["wall_ms"] for r in raw
                    if (r["version"],r["backend"])==(v,b)]) for v,b in names}
        profiles = {v+"_"+b:profile(mods[v],b,items,labels) for v,b in names}
        receipt = {"schema":"nol.v33.verified-batch-bench.v1","baseline_commit":BASE_SHA,
            "candidate_base_commit":repo_sha(ROOT),
            "candidate_nol_sha256":sha((ROOT/"nol.py").read_bytes()),
            "candidate_native_adapter_sha256":sha((ROOT/"src/cli/patec_native_dispatch.py").read_bytes()),
            "fixture_sha256":FIXTURE_SHA,"gold_sha256":GOLD_SHA,"fixture_seed":20261229,
            "records_per_round":len(items),"rounds":a.rounds,
            "python":platform.python_version(),"os":platform.system(),"machine_arch":platform.machine(),
            "cpu":platform.processor(),"result_sha256":raw[0]["sha256"],
            "verified_result_count":len(raw)*len(items),"silent_corruption":0,
            "runtime_llm_calls":0,"summary":summaries,"raw_warm_rounds":raw,
            "profiles":profiles,
            "limitations":"Synthetic Case0 only. Warm public API whole wall includes verification against gold and exact hashes; not historical 5-run or cold-process timing. Phase measurements are separately instrumented and overlapping. File reads include OS cache. Tracemalloc is Python allocations only, not Rust allocator telemetry; warm Rust execution is in-process ctypes FFI, not IPC. Concurrent workload and disk state affect observed time."}
        if a.output.exists(): raise FileExistsError("Refusing overwrite")
        a.output.parent.mkdir(parents=True,exist_ok=True)
        a.output.write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
        print(json.dumps({"summary":summaries,"result_sha256":receipt["result_sha256"],
                          "verified_result_count":receipt["verified_result_count"]},indent=2))
    finally:
        for mod in mods.values():
            if hasattr(mod, "_patec_adapter"):
                mod._patec_adapter.close()


if __name__ == "__main__":
    main()
