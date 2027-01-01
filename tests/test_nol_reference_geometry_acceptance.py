"""Prospective acceptance tests for real NOL demand and worker execution."""

import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "examples" / "nol-ref"
SELFHOST = FIXTURES / "selfhost.nol"
PARENT = FIXTURES / "parent.nol"
INPUT = FIXTURES / "selfhost-input.synthetic.json"

sys.path.insert(0, str(ROOT))
import nol
from src.cli.nol_ref_catalog import catalog
from src.cli.nol_ref_parser import compile_source
from src.cli.nol_ref_registry import GraphRegistry
from src.cli.nol_ref_runtime import RefCache, run_graph
from src.cli.repo_dag import make_source


def cli(source, payload, *options):
    result = subprocess.run(
        [sys.executable, "-B", str(ROOT / "nol.py"), "ref", "run",
         "--source", str(source), "--input", "-", *options],
        input=json.dumps(payload), encoding="utf-8", capture_output=True, timeout=60,
    )
    try:
        return result.returncode, json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"CLI exit {result.returncode}: {result.stderr}") from exc


class ReferenceGeometryAcceptance(unittest.TestCase):
    def setUp(self):
        self.catalog = catalog(nol.automation_registry())

    def test_parent_demands_execute_real_child_subsets(self):
        data = json.loads(INPUT.read_bytes())
        child = compile_source(SELFHOST.read_text(encoding="utf-8"), self.catalog)
        calls = []
        dispatches = []

        def leaf(node_id, payload):
            calls.append(node_id)
            return nol.run(node_id, payload)

        registry = GraphRegistry(self.catalog, leaf)
        pin = registry.attach(child)
        parent_catalog = registry.catalog()
        parent_source = PARENT.read_text(encoding="utf-8").rstrip()
        parent_source += "\nemit roster=selfhost.roster\n"
        parent = compile_source(parent_source, parent_catalog)
        sha = parent["graph_sha256"]

        def dispatch(node_id, payload, **kwargs):
            dispatches.append(node_id)
            return registry.execute(node_id, payload, **kwargs)

        def demand(labels, expected_calls):
            calls.clear()
            result = run_graph(parent, data, parent_catalog, dispatch, requested_outputs=labels)
            self.assertEqual(result["graph_sha256"], sha)
            self.assertEqual(result["runtime_llm_calls"], 0)
            self.assertEqual(list(result["outputs"]), sorted(labels))
            self.assertCountEqual(calls, [child["nodes"][a]["node_id"] for a in expected_calls])
            direct = run_graph(child, data, self.catalog, nol.run, requested_outputs=labels)
            self.assertEqual(result["outputs"], direct["outputs"])
            self.assertEqual(result["output_sha256"], direct["output_sha256"])
            return result

        parity = demand(["parity"], ["delta", "build"])
        repeat = demand(["parity"], [])
        roster = demand(["roster"], ["catalog"])
        combined = demand(["roster", "parity"], [])
        reverse = demand(["parity", "roster"], [])
        self.assertEqual(combined["output_sha256"], reverse["output_sha256"])

        def requests(result):
            entries = result["nested_graph_receipts"]["selfhost"]["requests"]
            self.assertTrue(entries)
            for entry in entries:
                self.assertRegex(entry["demand_key"], r"^[0-9a-f]{64}$")
            return entries

        first, = requests(parity)
        hit, = requests(repeat)
        roster_request, = requests(roster)
        self.assertEqual(first["requested_outputs"], ["parity"])
        self.assertEqual(roster_request["requested_outputs"], ["roster"])
        self.assertIs(first["request_cache_hit"], False)
        self.assertIs(hit["request_cache_hit"], True)
        self.assertEqual(first["demand_key"], hit["demand_key"])
        self.assertNotEqual(first["demand_key"], roster_request["demand_key"])
        self.assertEqual(
            [(r["requested_outputs"], r["demand_key"]) for r in requests(combined)],
            [(r["requested_outputs"], r["demand_key"]) for r in requests(reverse)],
        )
        nested = combined["nested_graph_receipts"]["selfhost"]
        self.assertEqual(nested["graph_sha256"], child["graph_sha256"])
        self.assertEqual(combined["executed_aliases"], [])
        self.assertEqual(combined["cached_aliases"], ["selfhost"])
        for field in ("node_id", "version", "source_sha256"):
            self.assertEqual(combined["node_receipts"]["selfhost"][field], pin[field])
        self.assertEqual(set(nested["node_receipts"]), {"catalog", "delta", "build"})
        for alias, receipt in nested["node_receipts"].items():
            for field in ("node_id", "version", "source_sha256"):
                self.assertEqual(receipt[field], child["nodes"][alias][field])
            self.assertRegex(receipt["result_sha256"], r"^[0-9a-f]{64}$")

        direct = registry.execute(pin["node_id"], data, requested_outputs=["roster"])
        self.assertEqual(direct["node_id"], pin["node_id"])
        self.assertEqual(direct["result"]["value"], roster["outputs"])
        for labels in (["parity", "absent"], ["parity", "parity"]):
            with self.subTest(labels=labels):
                calls.clear()
                dispatches.clear()
                with self.assertRaises(ValueError):
                    run_graph(parent, data, parent_catalog, dispatch, requested_outputs=labels)
                self.assertEqual(dispatches, [])
                with self.assertRaises(ValueError):
                    registry.execute(pin["node_id"], data, requested_outputs=labels)
                self.assertEqual(calls, [])

    def independent_graph(self):
        node_id = "repo.graph_index.v1"
        spec = self.catalog[node_id]
        pin = f"{node_id}@{spec['version']}#{spec['source_sha256']}"
        source = (
            "@R 1 independent\nin left:array\nin right:array\n"
            f"node a={pin}\nnode b={pin}\n"
            "$left>a.files\n$right>b.files\nemit left_hash=a.graph_sha256\n"
            "emit right_hash=b.graph_sha256\n"
        )
        data = {
            "left": [{"path": "left.py", "source": make_source("python", 1, [])}],
            "right": [{"path": "right.py", "source": make_source("python", 2, [])}],
        }
        return source, compile_source(source, self.catalog), data

    def test_static_parallel_real_processes_overlap_and_match_serial(self):
        _, graph, data = self.independent_graph()
        intervals = {}
        lock = threading.Lock()

        def execute(node_id, payload):
            path = payload["files"][0]["path"]
            start = time.perf_counter()
            try:
                return nol.ref_parallel_execute_node(node_id, payload)
            finally:
                end = time.perf_counter()
                with lock:
                    intervals[path] = (start, end)

        start = time.perf_counter()
        parallel = run_graph(graph, data, self.catalog, execute, parallel_workers=2, parallel_safe=True)
        parallel_wall = time.perf_counter() - start
        self.assertEqual(set(intervals), {"left.py", "right.py"})
        self.assertLess(max(a for a, _ in intervals.values()), min(b for _, b in intervals.values()))
        start = time.perf_counter()
        serial = run_graph(graph, data, self.catalog, nol.ref_parallel_execute_node, parallel_workers=1)
        print(f"NOL wall time parallel={parallel_wall:.3f}s serial={time.perf_counter()-start:.3f}s")
        self.assertEqual(parallel["parallel_schedule"]["status"], "PARALLEL_STATIC_PURE")
        self.assertEqual(parallel["graph_sha256"], graph["graph_sha256"])
        self.assertEqual(parallel["runtime_llm_calls"], 0)
        self.assertEqual(parallel["executed_aliases"], ["a", "b"])
        self.assertEqual(set(parallel["outputs"]), {"left_hash", "right_hash"})
        for key in ("outputs", "output_sha256", "graph_sha256", "node_receipts"):
            self.assertEqual(parallel[key], serial[key])

        intervals.clear()
        with self.assertRaises(ValueError):
            run_graph(graph,data,self.catalog,execute,parallel_workers=2,parallel_safe=False)
        self.assertEqual(intervals,{})
        subset = run_graph(
            graph, data, self.catalog, execute, requested_outputs=["right_hash"], parallel_workers=2, parallel_safe=True,
        )
        self.assertEqual(set(intervals), {"right.py"})
        self.assertEqual(subset["outputs"], {"right_hash": serial["outputs"]["right_hash"]})
        self.assertEqual(subset["node_receipts"], {"b": serial["node_receipts"]["b"]})
        self.assertEqual(subset["graph_sha256"], graph["graph_sha256"])
        self.assertEqual(subset["runtime_llm_calls"], 0)

    def test_real_ready_layers_respect_dependency_order(self):
        # Existing deterministic source fixtures; remove guard by selecting the
        # positive branch in the test graph (not a product rewrite).
        sample = SELFHOST.read_text(encoding="utf-8")
        data = json.loads(INPUT.read_bytes())
        lines = [line for line in sample.splitlines() if not line.startswith("emit ")]
        lines = [line for line in lines if line != "$prior>build.after?!$apply_change"]
        lines = [line.replace("delta.snapshot>build.after?$apply_change", "delta.snapshot>build.after") for line in lines]
        graph = compile_source("\n".join(lines+["emit parity=build.parity", "emit graph=index.graph_sha256", ""]),self.catalog)
        intervals={};lock=threading.Lock()
        def execute(node,payload):
            start=time.perf_counter()
            try:return nol.ref_parallel_execute_node(node,payload)
            finally:
                with lock:intervals[node]=(start,time.perf_counter())
        result=run_graph(graph,data,self.catalog,execute,parallel_workers=2,parallel_safe=True)
        self.assertEqual(result["parallel_schedule"]["status"],"PARALLEL_STATIC_PURE")
        self.assertEqual(result["executed_aliases"],["build","delta","index"])
        self.assertEqual(set(result["dormant_aliases"]),{"catalog","select","qa"})
        self.assertEqual(result["runtime_llm_calls"],0)
        self.assertEqual(set(intervals),{"repo.graph_index.v1","repo.snapshot_delta.v1","build.incremental_dag.v1"})
        i=intervals["repo.graph_index.v1"];d=intervals["repo.snapshot_delta.v1"];b=intervals["build.incremental_dag.v1"]
        self.assertLess(max(i[0],d[0]),min(i[1],d[1]))
        self.assertLessEqual(d[1],b[0])  # actual dependency cannot execute early
        sequential=run_graph(graph,data,self.catalog,nol.ref_parallel_execute_node)
        self.assertEqual(result["output_sha256"],sequential["output_sha256"])
        self.assertEqual(result["node_receipts"],sequential["node_receipts"])

    def test_failed_parallel_run_does_not_cache_successful_sibling(self):
        _, graph, data = self.independent_graph()
        cache = RefCache()
        completed = []
        attempted = []
        lock = threading.Lock()
        left_done = threading.Event()

        def execute(node_id, payload):
            files = payload["files"]
            if not files and not left_done.wait(timeout=30):
                raise AssertionError("valid sibling did not finish before failure")
            with lock:
                attempted.append(files[0]["path"] if files else None)
            result = nol.ref_parallel_execute_node(node_id, payload)
            with lock:
                completed.append(files[0]["path"] if files else None)
            if files and files == data["left"]:
                left_done.set()
            return result

        with self.assertRaises(ValueError):
            run_graph(graph, {**data, "right": []}, self.catalog, execute, cache=cache,
                      parallel_workers=2, parallel_safe=True)
        self.assertEqual(completed, ["left.py"])
        self.assertCountEqual(attempted, ["left.py", None])
        completed.clear()
        repaired = run_graph(graph, data, self.catalog, execute, cache=cache, parallel_workers=2, parallel_safe=True)
        self.assertCountEqual(completed, ["left.py", "right.py"])
        self.assertEqual(repaired["cached_aliases"], [])
        self.assertEqual(repaired["executed_aliases"], ["a", "b"])

    def test_verified_boundary_detects_source_drift_before_warm_cache(self):
        _,graph,data=self.independent_graph()
        original=nol.ROOT
        with tempfile.TemporaryDirectory(prefix="nol-geometry-pin-") as td:
            base=Path(td).resolve(strict=True);dest=base/"src"/"cli";dest.mkdir(parents=True)
            for name in nol.AUTOMATION_PINS:
                shutil.copyfile(original/"src"/"cli"/name,dest/name)
            nol.ROOT=base
            try:
                loaded=nol.automation_registry();local_catalog=catalog(loaded)
                runner,verify=nol.ref_session_runner(loaded,local_catalog)
                registry=GraphRegistry(local_catalog,runner,verify_sources=verify)
                first=registry.run(graph,data)
                self.assertEqual(first["executed_aliases"],["a","b"])
                warm=registry.run(graph,data)
                self.assertEqual(warm["cached_aliases"],["a","b"])
                self.assertEqual(first["output_sha256"],warm["output_sha256"])
                path=dest/"repo_dag.py";raw=path.read_bytes();path.write_bytes(raw+b" ")
                with self.assertRaises(nol.CLIError) as caught:registry.run(graph,data)
                self.assertEqual(caught.exception.code,"INTEGRITY")
                path.write_bytes(raw)
                restored=registry.run(graph,data)
                self.assertEqual(restored["cached_aliases"],["a","b"])
                self.assertEqual(restored["output_sha256"],first["output_sha256"])
            finally:nol.ROOT=original

    def test_cli_workers_and_honest_fallback(self):
        source, graph, data = self.independent_graph()
        with tempfile.TemporaryDirectory() as directory:
            # Test-owned temporary roots may have a platform alias (Windows junction).
            fixture = Path(directory).resolve(strict=True) / "fixture.nol"
            fixture.write_text(source, encoding="utf-8")
            # Noncanonical input must still fail under the production guard.
            sub = fixture.parent / "sub"
            sub.mkdir()
            code, rejected = cli(sub / ".." / fixture.name, data, "--workers", "2")
            self.assertNotEqual(code, 0, rejected)
            self.assertEqual(rejected["error"]["code"], "SCHEMA")
            code, parallel = cli(fixture, data, "--workers", "2")
            self.assertEqual(code, 0, parallel)
            self.assertEqual(parallel["status"], "EXECUTED_DETERMINISTIC")
            self.assertEqual(parallel["parallel_schedule"]["status"], "PARALLEL_STATIC_PURE")
            self.assertEqual(parallel["graph_sha256"], graph["graph_sha256"])
            self.assertEqual(parallel["runtime_llm_calls"], 0)
            for invalid in ("0", "-1", "2.0", "abc"):
                with self.subTest(workers=invalid):
                    code, error = cli(fixture, data, "--workers", invalid)
                    self.assertNotEqual(code, 0, error)
                    self.assertIn("error", error)

        data = json.loads(INPUT.read_bytes())
        for source, extra in ((SELFHOST, ()), (PARENT, ("--attach", str(SELFHOST)))):
            with self.subTest(source=source.name):
                code, fallback = cli(source, data, *extra, "--workers", "2")
                self.assertEqual(code, 0, fallback)
                self.assertEqual(fallback["status"], "EXECUTED_DETERMINISTIC")
                self.assertEqual(fallback["parallel_schedule"]["status"], "SEQUENTIAL_GUARD_OR_NESTED")
                self.assertEqual(fallback["runtime_llm_calls"], 0)
                code, serial = cli(source, data, *extra)
                self.assertEqual(code, 0, serial)
                for key in ("outputs", "output_sha256", "graph_sha256", "node_receipts"):
                    self.assertEqual(fallback[key], serial[key])


if __name__ == "__main__":
    unittest.main()
