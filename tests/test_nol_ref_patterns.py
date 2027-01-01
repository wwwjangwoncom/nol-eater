import hashlib, json, random, statistics, subprocess, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import nol
from src.cli.nol_ref_artifact import pack_graph

m = nol.ref_modules()
p = m["nol_ref_parser"]
loaded = nol.automation_registry()
cat = m["nol_ref_catalog"].catalog(loaded)
runner, verify = nol.ref_session_runner(loaded, cat)
registry = m["nol_ref_registry"].GraphRegistry(cat, runner, verify_sources=verify)

PIN = "repo.graph_index.v1@1.0.0#6aa69f38935a9b09adc6a5231168c26742b43686346af13979ec064fbc95a3dc"
FAKE_PIN = "fake.pipe.v1@1.0.0#" + ("0" * 64)
FAKE_CAT = {
    "fake.pipe.v1": {
        "id": "fake.pipe.v1", "version": "1.0.0", "source_sha256": "0" * 64, "effect": "pure_det",
        "inputs": {"in": "array"},
        "outputs": {"out": "array"},
    }
}

def expanded_src(n: int) -> str:
    nodes = [f"node n{i}={PIN}" for i in range(n)]
    edges = [f"$prior>n{i}.files" for i in range(n)]
    return "\n".join(["@R 1 many", "in prior:array", *nodes, *edges, "emit graph=n0.graph_sha256"])

def pattern_src(n: int) -> str:
    return "\n".join(["@R 1 many", "in prior:array", f"node n[0:{n}]={PIN}", f"$prior>n[0:{n}].files", "emit graph=n0.graph_sha256"])

def sha_obj(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

def run_sha(graph) -> str:
    fresh=m["nol_ref_registry"].GraphRegistry(cat,runner,verify_sources=verify)
    receipt=fresh.run(graph,{"prior":[{"path":"leaf.py","source":"# NOL-DEPS: []\ndef build(deps):\n    return (3+sum(deps)) % 1000000007\n"}]})
    assert len(receipt["executed_aliases"])==1 and len(receipt["dormant_aliases"])==len(graph["nodes"])-1 and receipt["runtime_llm_calls"]==0
    return receipt["output_sha256"]

class TestCompactPattern(unittest.TestCase):
    def test_sizes_10_100_1000(self):
        for n in (10, 100, 1000):
            pat, exp = pattern_src(n), expanded_src(n)
            g_pat = p.compile_source(pat, cat)
            g_exp = p.compile_source(exp, cat)
            self.assertEqual(g_pat, g_exp)
            self.assertEqual(p.compile_source(p.format_pattern_graph(g_exp),cat),g_exp)
            for ver in (1, 2):
                self.assertEqual(pack_graph(g_pat, cat, p.compile_source, p.format_graph, artifact_version=ver), pack_graph(g_exp, cat, p.compile_source, p.format_graph, artifact_version=ver))
            self.assertEqual(run_sha(g_pat), run_sha(g_exp))
        times = []
        src = pattern_src(100)
        for _ in range(5):
            t0 = time.perf_counter()
            g = p.compile_source(src, cat)
            times.append((time.perf_counter() - t0) * 1000.0)
        b1, b2 = pack_graph(g, cat, p.compile_source, p.format_graph, artifact_version=1), pack_graph(g, cat, p.compile_source, p.format_graph, artifact_version=2)
        print(f"median_ms={statistics.median(times):.3f} v1_bytes={len(b1)} v2_bytes={len(b2)} out_sha={run_sha(g)}")

    def test_zip_fake_catalog(self):
        pat = "\n".join([
            "@R 1 many", "in prior:array",
            f"node n[0:2]={FAKE_PIN}", f"node m[0:2]={FAKE_PIN}",
            "$prior>n[0:2].in", "n[0:2].out>m[0:2].in", "emit result=m0.out",
        ])
        exp = "\n".join([
            "@R 1 many", "in prior:array",
            f"node n0={FAKE_PIN}", f"node n1={FAKE_PIN}",
            f"node m0={FAKE_PIN}", f"node m1={FAKE_PIN}",
            "$prior>n0.in", "$prior>n1.in", "n0.out>m0.in", "n1.out>m1.in", "emit result=m0.out",
        ])
        g_pat, g_exp = p.compile_source(pat, FAKE_CAT), p.compile_source(exp, FAKE_CAT)
        self.assertEqual(g_pat, g_exp)

    def test_100_permutations(self):
        base_g = p.compile_source(expanded_src(10), cat)
        base_sha = run_sha(base_g)
        base_v1, base_v2 = pack_graph(base_g, cat, p.compile_source, p.format_graph, artifact_version=1), pack_graph(base_g, cat, p.compile_source, p.format_graph, artifact_version=2)
        rng = random.Random(42)
        for _ in range(100):
            nodes = [f"node n{i}={PIN}" for i in range(10)]
            edges = [f"$prior>n{i}.files" for i in range(10)]
            rng.shuffle(nodes)
            rng.shuffle(edges)
            src = "\n".join(["@R 1 many", "in prior:array", *nodes, *edges, "emit graph=n0.graph_sha256"])
            g = p.compile_source(src, cat)
            self.assertEqual(g, base_g)
            self.assertEqual(pack_graph(g, cat, p.compile_source, p.format_graph, artifact_version=1), base_v1)
            self.assertEqual(pack_graph(g, cat, p.compile_source, p.format_graph, artifact_version=2), base_v2)
            self.assertEqual(run_sha(g), base_sha)

    def test_negative_exact_error_line(self):
        bad_zip = "\n".join([
            "@R 1 many", "in prior:array",
            f"node n[0:2]={FAKE_PIN}", f"node m[0:3]={FAKE_PIN}",
            "$prior>n[0:2].in", "n[0:2].out>m[0:3].in", "emit result=m0.out",
        ])
        with self.assertRaises(p.NolDiagnostic) as ctx:
            p.compile_source(bad_zip, FAKE_CAT)
        self.assertEqual((ctx.exception.code,ctx.exception.line),("E_RANGE",6))
        bad_range = "\n".join(["@R 1 many", "in prior:array", f"node n[5:2]={PIN}", "emit graph=n0.graph_sha256"])
        with self.assertRaises(p.NolDiagnostic) as ctx2:
            p.compile_source(bad_range, cat)
        self.assertEqual((ctx2.exception.code,ctx2.exception.line),("E_UNKNOWN_ALIAS",4))

    def test_cli_format_pattern(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_root = Path(td).resolve()
            src_file = tmp_root / "many.nol"
            src_file.write_text(expanded_src(10) + "\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable,"-B",str(ROOT/"nol.py"),"ref","format-pattern","--source",str(src_file)],
                cwd=str(ROOT), capture_output=True, text=True, check=True,
            )
            self.assertEqual(p.compile_source(json.loads(proc.stdout)["formatted_source"], cat), p.compile_source(expanded_src(10), cat))

    def test_invalid_ranges_and_original_lines(self):
        stem="@R 1 many\nin prior:array\n"
        for spec,code in [("n[00:2]","E_RANGE"),("n[0:0]","E_RANGE"),("n[2147483647:2]","E_RANGE"),("n[0:4097]","E_RANGE"),("n["+"9"*4500+":2]","E_RANGE"),("n[0:4096]","E_SIZE")]:
            with self.subTest(spec=spec[:30]),self.assertRaises(p.NolDiagnostic) as c:p.compile_source(stem+f"node {spec}={PIN}\nemit graph=n0.graph_sha256\n",cat)
            self.assertEqual((c.exception.code,c.exception.line),(code,3))
        cases=[
            (f"node n[0:2]={PIN}\nnode n1={PIN}\nemit graph=n0.graph_sha256","E_DUPLICATE",4),
            (f"node n[0:2]={PIN}\n$prior>n[0:2].missing\nemit graph=n0.graph_sha256","E_UNKNOWN_PORT",4),
            (f"node n[0:2]={PIN}\n$prior>n[0:2].files\n$prior>n[1:1].files\nemit graph=n0.graph_sha256","E_DUPLICATE_TARGET",5),
            (f"node n[0:2]={PIN}\n$prior>n[0:2].files\nn[0:2].graph_sha256>n0.files\nemit graph=n0.graph_sha256","E_RANGE",5),
            (f"node n[0:2]={PIN}\n$prior>n[0:2].files?$bad[0:2]\nemit graph=n0.graph_sha256","E_RANGE",4),
        ]
        for body,code,line in cases:
            with self.subTest(code=code),self.assertRaises(p.NolDiagnostic) as c:p.compile_source(stem+body,cat)
            self.assertEqual((c.exception.code,c.exception.line),(code,line))
        prefix=f"@R 1 many\nin prior:string\nnode n[0:2]={FAKE_PIN}\n$prior>n[0:2].in\nemit result=n0.out"
        with self.assertRaises(p.NolDiagnostic) as c:p.compile_source(prefix,FAKE_CAT)
        self.assertEqual((c.exception.code,c.exception.line),("E_TYPE_MISMATCH",4))
        cyclic=f"@R 1 many\nnode n[0:2]={FAKE_PIN}\nn[0:2].out>n[0:2].in\nemit result=n0.out"
        with self.assertRaises(p.NolDiagnostic) as c:p.compile_source(cyclic,FAKE_CAT)
        self.assertEqual((c.exception.code,c.exception.line),("E_CYCLE",3))

    def test_byte_budget_and_formatter_fallback(self):
        giant="fake."+("a"*5000)+".v1@1.0.0#"+("0"*64)
        with self.assertRaises(p.NolDiagnostic) as c:
            p.compile_source("@R 1 many\nnode n[0:100]="+giant+"\nemit result=n0.out",FAKE_CAT)
        self.assertEqual((c.exception.code,c.exception.line),("E_SIZE",2))
        ordinary=expanded_src(2).replace("n0","constructor0").replace("n1","constructor1")
        graph=p.compile_source(ordinary,cat)
        rendered=p.format_pattern_graph(graph)
        self.assertEqual(p.compile_source(rendered,cat),graph)
        wrong=pattern_src(2).replace(PIN,PIN[:-1]+"x")
        with self.assertRaises(p.NolDiagnostic) as c:p.compile_source(wrong,cat)
        self.assertEqual((c.exception.code,c.exception.line,c.exception.column),("E_SHA",3,wrong.splitlines()[2].index("#")+2))

if __name__ == "__main__":
    unittest.main()
