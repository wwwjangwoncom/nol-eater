"""Independent @R 1 reference acceptance, including one-level graph reference.
Format roundtrip preserves references/aliases without flattening or source copies.
"""
import hashlib
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import statistics
import shutil
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import nol
from src.cli import repo_dag as dag

HEADER = "@R 1 selfhost"
PIN = "6aa69f38935a9b09adc6a5231168c26742b43686346af13979ec064fbc95a3dc"
IX = f"node ix={dag.INDEX}@1.0.0#{PIN}"
WIRE = "$prior>ix.files"
EMIT = "emit index=ix.graph_sha256"
BODY = ("in prior:array", IX, WIRE, EMIT, "emit state=ix.status")
EXPECTED = {"state": "READY", "index": "868aabc246c307d7ee695e889333ce5b16651785d463e698bd1b25af30f4f786"}


def source(*lines):
    return "\n".join((HEADER, *lines, ""))


SOURCE = source(*BODY)


def files(value=7):
    return [{"path": "a.py", "source": dag.make_source("python", value, [])}]


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def measure(label, value, tokenizer=None):
    raw = value.encode("utf-8")
    print(label, "chars", len(value), "bytes", len(raw), "sha256", hashlib.sha256(raw).hexdigest(),
          "tokens", len(tokenizer.encode(value)) if tokenizer else "unmeasured")


def offline_tokenizer():
    try:
        import tiktoken
    except ImportError:
        return None
    directory = os.getenv("TIKTOKEN_CACHE_DIR", os.getenv("DATA_GYM_CACHE", tempfile.gettempdir() + "/data-gym-cache"))
    cache = Path(directory) / "fb374d419588a4632f3f557e76b4b70aebbca790"
    if directory and cache.is_file() and hashlib.sha256(cache.read_bytes()).hexdigest() == (
        "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
    ):
        return tiktoken.get_encoding("o200k_base")


class Fixture(unittest.TestCase):
    def test_actual_pinned_source_drift(self):
        # Exercise the real automation registry in a fresh synthetic temp copy,
        # never edit the source checkout. Even one harmless source byte rejects.
        original=nol.ROOT
        with tempfile.TemporaryDirectory(prefix="nol-pin-negative-") as td:
            base=Path(td).resolve(strict=True)
            dest=base/"src"/"cli"
            dest.mkdir(parents=True)
            for name in nol.AUTOMATION_PINS:
                shutil.copyfile(original/"src"/"cli"/name,dest/name)
            nol.ROOT=base
            try:
                self.assertIn(dag.INDEX,nol.automation_registry())
                source=dest/"repo_dag.py"
                with source.open("ab") as f:f.write(b" ")
                with self.assertRaises(nol.CLIError) as caught:nol.automation_registry()
                self.assertEqual(caught.exception.code,"INTEGRITY")
            finally:
                nol.ROOT=original

    def test_real_index(self):
        receipt = nol.run(dag.INDEX, {"files": files()})
        result = receipt["result"]["value"]
        self.assertEqual(receipt["extra_llm_calls"], 0)
        self.assertEqual({"state": result["status"], "index": result["graph_sha256"]}, EXPECTED)
        with self.assertRaises(ValueError):
            dag.index([])
        enc = offline_tokenizer()
        measure("source", SOURCE, enc)
        measure("outputs", canonical(EXPECTED), enc)


class Reference(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from src.cli.nol_ref_parser import compile_source, format_graph, NolDiagnostic
        from src.cli.nol_ref_catalog import catalog
        from src.cli.nol_ref_runtime import run_graph, RefCache
        cls.compile = staticmethod(compile_source)
        cls.format = staticmethod(format_graph)
        cls.diagnostic = NolDiagnostic
        cls.run_graph = staticmethod(run_graph)
        cls.cache = RefCache
        cls.catalog = catalog(nol.automation_registry())

    def execute(self, graph, **inputs):
        return self.run_graph(graph, inputs, self.catalog, nol.run, cache=self.cache())

    def test_cold_runs_and_permutations(self):
        baseline = self.compile(SOURCE, self.catalog)
        frozen = canonical(baseline)
        sha = baseline["graph_sha256"]
        self.assertRegex(sha, r"^[0-9a-f]{64}$")
        formatted = self.format(baseline)
        self.assertIn(IX, formatted.splitlines())
        self.assertEqual(canonical(self.compile(formatted, self.catalog)), frozen)
        output_sha = hashlib.sha256(canonical(EXPECTED).encode("utf-8")).hexdigest()
        timings = []
        for i in range(100):
            with self.subTest(cold=i):
                start = time.perf_counter()
                graph = self.compile(SOURCE, self.catalog)
                self.assertEqual(canonical(graph), frozen)
                result = self.execute(graph, prior=files())
                timings.append((time.perf_counter()-start)*1000)
                self.assertEqual(result["outputs"], EXPECTED)
                self.assertEqual(result["graph_sha256"], sha)
                self.assertEqual(result["output_sha256"], output_sha)
                self.assertEqual(result["runtime_llm_calls"], 0)
                self.assertEqual(result["executed_aliases"], ["ix"])
                self.assertEqual(result["cached_aliases"], [])
                self.assertEqual(canonical(graph), frozen)
        for i, lines in enumerate(itertools.permutations(BODY)):
            with self.subTest(permutation=i):
                graph = self.compile(source(*lines), self.catalog)
                self.assertEqual(canonical(graph), frozen)
                self.assertEqual(self.format(graph), formatted)
        print("cold_runs=100, declaration_and_wire_permutations=120, graph_sha256="+sha+", output_sha256="+output_sha)
        print("scope=actual_python_source_compile_and_locked_leaf_run, p50_ms=%.3f, p95_ms=%.3f" % (statistics.median(timings),sorted(timings)[94]))
        self.assertEqual(baseline["nodes"]["ix"], {"node_id":dag.INDEX,"version":"1.0.0","source_sha256":PIN})

    def test_actual_graph_size(self):
        graph = canonical(self.compile(SOURCE, self.catalog))
        enc = offline_tokenizer()
        measure("source", SOURCE, enc)
        measure("compiler JSON", graph, enc)
        self.assertEqual(json.loads(graph), self.compile(SOURCE, self.catalog))

    def test_snapshot_pin_and_alias(self):
        delta = "node snap=repo.snapshot_delta.v1@1.0.0#e8516ce0f6c62f40633f3f5edb973ddaf8254db82e354db735eac8fb55b6035c"
        text = source(BODY[0], "in digest:sha256", "in state:string", "in events:array",
                      delta, "$prior>snap.prior", "$digest>snap.prior_sha256",
                      "$state>snap.event_status", "$events>snap.events", "emit out=snap.snapshot_sha256")
        graph = self.compile(text, self.catalog)
        formatted = self.format(graph)
        self.assertIn(delta, formatted.splitlines())
        self.assertEqual(self.compile(formatted, self.catalog), graph)

    def test_dead_and_guarded_nodes(self):
        other = IX.replace("node ix=", "node alt=")
        base = (*BODY[:3], "in other:array", other, "$other>alt.files")
        dead = self.compile(source(*base, EMIT), self.catalog)
        receipt = self.execute(dead, prior=files(), other=[])
        self.assertEqual(receipt["outputs"], {"index": EXPECTED["index"]})
        self.assertEqual(receipt["executed_aliases"], ["ix"])
        self.assertEqual(receipt["dormant_aliases"], ["alt"])
        self.assertEqual(set(dead["nodes"]), {"ix", "alt"})
        self.assertEqual(dead["nodes"]["ix"], dead["nodes"]["alt"])
        self.assertEqual(receipt["runtime_llm_calls"], 0)
        guarded = self.compile(source(BODY[0], "in other:array", "in choose:bool", f"node build={dag.BUILD}@1.0.0#{PIN}",
            "$prior>build.before?$choose", "$other>build.before?!$choose",
            "$prior>build.after?$choose", "$other>build.after?!$choose",
            "emit ok=build.parity", "emit built=build.fresh"), self.catalog)
        for choose in (True, False):
            live = files(7 if choose else 9)
            result = self.execute(guarded, choose=choose, prior=live if choose else [], other=[] if choose else live)
            self.assertIs(result["outputs"]["ok"], True)
            self.assertEqual(result["outputs"]["built"], nol.run(dag.BUILD, {"before": live, "after": live})["result"]["value"]["fresh"])

    def test_guarded_producers(self):
        # Compile only. READY is not a valid snapshot event status.
        text = source(BODY[0], "in other:array", "in choose:bool", IX,
                      IX.replace("node ix=", "node alt="), WIRE, "$other>alt.files",
                      "node snap=repo.snapshot_delta.v1@1.0.0#e8516ce0f6c62f40633f3f5edb973ddaf8254db82e354db735eac8fb55b6035c",
                      "in events:array", "in digest:sha256", "in history:array",
                      "$history>snap.prior", "$digest>snap.prior_sha256", "$events>snap.events",
                      "ix.status>snap.event_status?$choose", "alt.status>snap.event_status?!$choose",
                      "emit state=snap.status")
        graph = self.compile(text, self.catalog)
        self.assertEqual(self.compile(self.format(graph), self.catalog), graph)

    def test_selective_cache_and_tamper(self):
        source_text = source("in prior:array", "in other:array", IX, IX.replace("node ix=", "node alt="),
            WIRE, "$other>alt.files", EMIT, "emit second=alt.graph_sha256")
        graph = self.compile(source_text, self.catalog)
        cache = self.cache()
        first = self.run_graph(graph, {"prior":files(7), "other":files(11)}, self.catalog, nol.run, cache=cache)
        self.assertEqual(first["executed_aliases"], ["alt", "ix"])
        same = self.run_graph(graph, {"prior":files(7), "other":files(11)}, self.catalog, nol.run, cache=cache)
        self.assertEqual(same["cached_aliases"], ["alt", "ix"])
        self.assertEqual(same["executed_aliases"], [])
        self.assertEqual(same["output_sha256"], first["output_sha256"])
        changed = self.run_graph(graph, {"prior":files(19), "other":files(11)}, self.catalog, nol.run, cache=cache)
        self.assertEqual(changed["executed_aliases"], ["ix"])
        self.assertEqual(changed["cached_aliases"], ["alt"])
        cold = self.execute(graph, prior=files(19), other=files(11))
        self.assertEqual(changed["output_sha256"], cold["output_sha256"])
        self.assertNotEqual(changed["output_sha256"], first["output_sha256"])
        altered = json.loads(canonical(graph))
        altered["nodes"]["ix"]["source_sha256"] = "0"*64
        with self.assertRaises(self.diagnostic):
            self.execute(altered, prior=files(7), other=files(11))
        # Attacker can rehash metadata. Catalog lock must independently reject.
        altered["graph_sha256"]=hashlib.sha256(canonical({k:v for k,v in altered.items() if k!="graph_sha256"}).encode()).hexdigest()
        with self.assertRaises(self.diagnostic):
            self.execute(altered,prior=files(7),other=files(11))
        altered_catalog=json.loads(canonical(self.catalog))
        altered_catalog[dag.INDEX]["effect"]="network"
        with self.assertRaises(self.diagnostic) as caught:
            self.compile(source_text,altered_catalog)
        self.assertEqual(caught.exception.code,"E_EFFECT")
        # A statically invalid dormant wire must still be rejected.
        with self.assertRaises(self.diagnostic) as caught:
            self.compile(source_text.replace("$other>alt.files", "$other>alt.nope").replace("emit second=alt.graph_sha256\n", ""),self.catalog)
        self.assertEqual(caught.exception.code, "E_UNKNOWN_PORT")

    def test_nested_graph_reference_attach_reuse_detach(self):
        from src.cli.nol_ref_registry import GraphRegistry
        child = self.compile(SOURCE, self.catalog)
        frozen = canonical(child)
        reg = GraphRegistry(self.catalog, nol.run)
        ref = reg.attach(child, version="1.0.0")
        self.assertEqual(ref["node_id"], "graph.selfhost.v1")
        self.assertEqual(ref["source_sha256"], child["graph_sha256"])
        text = "\n".join(("@R 1 parent", "in prior:array",
            "node nested="+ref["node_id"]+"@1.0.0#"+ref["source_sha256"],
            "$prior>nested.prior", "emit result=nested.index", ""))
        parent = self.compile(text,reg.catalog())
        self.assertEqual(set(parent["nodes"]), {"nested"})
        self.assertEqual(parent["nodes"]["nested"]["source_sha256"], child["graph_sha256"])
        first = self.run_graph(parent,{"prior":files()},reg.catalog(),reg.execute)
        second = self.run_graph(parent,{"prior":files()},reg.catalog(),reg.execute)
        self.assertEqual(first["outputs"], {"result":EXPECTED["index"]})
        self.assertEqual(first["output_sha256"],second["output_sha256"])
        r1 = first["nested_graph_receipts"]["nested"]
        r2 = second["nested_graph_receipts"]["nested"]
        self.assertEqual(r1["executed_aliases"], ["ix"])
        self.assertEqual(r2["cached_aliases"], ["ix"])
        self.assertEqual(r1["node_receipts"],r2["node_receipts"])
        self.assertEqual(r1["node_receipts"]["ix"]["source_sha256"],PIN)
        self.assertEqual(first["runtime_llm_calls"],0)
        self.assertEqual(second["runtime_llm_calls"],0)
        reg.detach(ref["node_id"])
        with self.assertRaises(self.diagnostic):
            self.run_graph(parent,{"prior":files()},reg.catalog(),reg.execute)
        self.assertEqual(canonical(child),frozen)
        self.assertEqual(self.execute(child,prior=files())["outputs"],EXPECTED)

    def test_actual_six_node_developer_workflow_and_guard(self):
        sample_text=(ROOT/"examples/nol-ref/selfhost.nol").read_text(encoding="utf8")
        inputs=json.loads((ROOT/"examples/nol-ref/selfhost-input.synthetic.json").read_text(encoding="utf8"))
        graph=self.compile(sample_text,self.catalog)
        result=self.run_graph(graph,inputs,self.catalog,nol.run,cache=self.cache())
        self.assertEqual(set(result["executed_aliases"]),{"catalog","index","delta","build","select","qa"})
        self.assertIs(result["outputs"]["parity"],True)
        self.assertEqual(result["runtime_llm_calls"],0)
        self.assertEqual(result["external_actions"],0)
        # The delta has an intentionally bad prior pin. It must never run when
        # its only downstream guarded edge is inactive. The same bad input
        # must fail when selected: a negative control, not an accidental no-op.
        pruned_text="\n".join(line for line in sample_text.splitlines() if not line.startswith("emit snapshot="))+"\n"
        pruned=self.compile(pruned_text,self.catalog)
        bad={**inputs,"prior_sha":"0"*64,"apply_change":False}
        dormant=self.run_graph(pruned,bad,self.catalog,nol.run,cache=self.cache())
        self.assertIn("delta",dormant["dormant_aliases"])
        self.assertNotIn("delta",dormant["executed_aliases"])
        self.assertIs(dormant["outputs"]["parity"],True)
        with self.assertRaises(self.diagnostic):
            self.run_graph(pruned,{**bad,"apply_change":True},self.catalog,nol.run,cache=self.cache())
        measure("six-node source",sample_text,offline_tokenizer())
        measure("six-node compiler JSON",canonical(graph),offline_tokenizer())
        print("six_node_output_sha256="+result["output_sha256"]+", graph_sha256="+result["graph_sha256"])

    def test_diagnostics(self):
        refresh = "node cat=agent.catalog_refresh_diff.v1@1.0.0#8ceff9249bc94d3eb46e9d4ec56f8ffef8eeee8ce82e8fdcfdad4ee2a3ea02e3"
        cases = [
            ("E_UNKNOWN_PORT", 4, 11, SOURCE.replace("ix.files", "ix.typo")),
            ("E_SHA", 3, IX.index("#") + 2, SOURCE.replace(PIN, "0" * 64)),
            ("E_TYPE_MISMATCH", 4, 1, SOURCE.replace(":array", ":string")),
            ("E_TYPE_MISMATCH", 5, 1, source("in now:number", BODY[0], refresh, "$now>cat.as_of",
                                  "$prior>cat.prior", "$prior>cat.current", "emit out=cat.providers")),
            ("E_CYCLE", 4, 1, SOURCE.replace(WIRE, "ix.files>ix.files")),
            ("E_DUPLICATE_TARGET", 5, 9, source(*BODY[:3], "$second>ix.files", "in second:array", EMIT)),
            ("E_MISSING_INPUT", 3, 6, source(BODY[0], IX, EMIT)),
            ("E_VERSION", 3, IX.index("@") + 2, SOURCE.replace("@1.0.0", "@1.0.1")),
            ("E_DUPLICATE", 4, 6, source(BODY[0], IX, IX, WIRE, EMIT)),
        ]
        for code, line, column, text in cases:
            with self.subTest(code=code):
                with self.assertRaises(self.diagnostic) as caught:
                    self.compile(text, self.catalog)
                error = caught.exception
                self.assertEqual((error.code, error.line, error.column), (code, line, column))


class CLI(unittest.TestCase):
    def test_real_commands(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp).resolve(strict=True) / "fixture.nol"
            path.write_bytes(SOURCE.encode())
            for command in ("compile", "format", "run"):
                with self.subTest(command=command):
                    args = [sys.executable, "-B", "nol.py", "ref", command, "--source", str(path)]
                    data = b""
                    if command == "run":
                        args.extend(["--input", "-"])
                        data = canonical({"prior": files()}).encode()
                    p = subprocess.run(args, cwd=ROOT, input=data, capture_output=True, timeout=30)
                    self.assertEqual(p.returncode, 0, p.stderr.decode(errors="replace"))
                    measure(command, p.stdout.decode())
                    from src.cli.nol_ref_parser import compile_source, format_graph
                    from src.cli.nol_ref_catalog import catalog
                    graph = compile_source(SOURCE, catalog(nol.automation_registry()))
                    payload = json.loads(p.stdout)
                    self.assertEqual(payload["graph_sha256"], graph["graph_sha256"])
                    if command == "format":
                        self.assertEqual(payload["formatted_source"], format_graph(graph))
                    elif command == "compile":
                        self.assertEqual(payload["graph"],graph)
                        self.assertEqual(payload["status"],"COMPILED")
                    else:
                        self.assertEqual(payload["outputs"], EXPECTED)
                        self.assertEqual(payload["runtime_llm_calls"], 0)
                        self.assertEqual(payload["output_sha256"], hashlib.sha256(canonical(EXPECTED).encode()).hexdigest())
                        self.assertEqual(payload["status"],"EXECUTED_DETERMINISTIC")
            path.write_bytes(SOURCE.replace(PIN,"0"*64).encode())
            reject=subprocess.run([sys.executable,"-B","nol.py","ref","compile","--source",str(path)],cwd=ROOT,capture_output=True,timeout=30)
            self.assertEqual(reject.returncode,2)
            error=json.loads(reject.stdout)
            self.assertEqual(error["status"],"HOLD")
            self.assertEqual(error["error"]["code"],"E_SHA")
            self.assertEqual(error["error"]["line"],3)
            self.assertEqual(error["error"]["column"],IX.index("#")+2)

    def test_actual_nested_cli(self):
        samples=ROOT/"examples/nol-ref"
        p=subprocess.run([sys.executable,"-B","nol.py","ref","run","--source",str(samples/"parent.nol"),"--attach",str(samples/"selfhost.nol"),"--input","-"],
            cwd=ROOT,input=(samples/"selfhost-input.synthetic.json").read_bytes(),capture_output=True,timeout=30)
        self.assertEqual(p.returncode,0,p.stderr.decode(errors="replace"))
        result=json.loads(p.stdout)
        self.assertEqual(result["status"],"EXECUTED_DETERMINISTIC")
        self.assertEqual(result["runtime_llm_calls"],0)
        self.assertEqual(len(result["nested_graph_receipts"]),1)
        child=next(iter(result["nested_graph_receipts"].values()))
        # Intentional v2 demand propagation: parent only emits parity, so
        # the same immutable child now evaluates delta+build, not all six.
        self.assertEqual(set(child["executed_aliases"]),{"delta","build"})
        self.assertEqual(set(child["dormant_aliases"]),{"catalog","index","select","qa"})
        self.assertEqual(child["requested_outputs"],["parity"])
        self.assertEqual(child["runtime_llm_calls"],0)
        self.assertEqual(set(child["node_receipts"]),{"delta","build"})
        self.assertEqual(child["graph_sha256"],"039eed11a9d134d0aa97e5eadd674a8242d4fedf3242b0a5b7fd2f80074eee38")
        self.assertEqual(result["output_sha256"],"f19427b4a5655c98a7cc755a56b552ea469cb0ccbdcd7d700b0c833d7bd520f7")
        print("nested_cli_output_sha256="+result["output_sha256"]+", child_graph_sha256="+child["graph_sha256"])


if __name__ == "__main__":
    unittest.main()
