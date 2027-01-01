import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.cli.rust_import_host import RustImportSession
from src.cli.rust_module_graph import IMPACT_ID, graph as build_module_graph, run as run_module_graph
import nol, hashlib, json, copy
from src.cli import rust_module_graph as pure

LIVE_TOOL = None
if "--live" in sys.argv:
    idx = sys.argv.index("--live")
    if idx+1>=len(sys.argv):raise SystemExit("--live requires explicit pinned tool")
    LIVE_TOOL = Path(sys.argv.pop(idx + 1)).resolve(strict=True)
    sys.argv.pop(idx)


def _write_proj(root: Path, files: dict[str, str]) -> dict[Path, bytes]:
    (root / "Cargo.toml").write_text('[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n')
    raw = {}
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        raw[p] = p.read_bytes()
    return raw


class TestRustModuleImport(unittest.TestCase):
    def test_preimport_module_graph_pin_rejects_tamper(self):
        from unittest.mock import patch
        original = Path.read_bytes
        target = ROOT / "src/cli/rust_module_graph.py"
        def changed(path):
            raw = original(path)
            return raw + b"\n# changed before import\n" if path == target else raw
        with patch.object(Path, "read_bytes", changed), patch(
            "src.cli.rust_import_host.RustImportSession",
            side_effect=AssertionError("host constructor must not run after source mismatch")
        ) as host:
            with self.assertRaises(nol.CLIError) as err:
                nol.rust_import_command(["--project", "not-used", "--tool", "not-used"])
            self.assertEqual(err.exception.code, "INTEGRITY")
            host.assert_not_called()

    def test_pure_graph_and_registered_runner(self):
        # Supplied facts fixture, not an actual-parser claim.
        obs=[{"path":"src/main.rs","source_sha256":"a"*64,"modules":[{"context":[],"name":"a","external":True,"path_override":None,"line":1}],"paths":[],"issues":[]},
             {"path":"src/a.rs","source_sha256":"b"*64,"modules":[],"paths":[],"issues":[]}]
        cfg={"manifest_sha256":None,"issues":[]}
        data={"observations":obs,"roots":["src/main.rs"],"configuration":cfg}
        res=run_module_graph(pure.GRAPH_ID,data)
        self.assertEqual(res["status"],"READY_MODULE_SCOPE");self.assertEqual(res["full_semantic_impact_status"],"HOLD")
        mods=nol.ref_modules();p=mods["nol_ref_parser"];loaded=nol.automation_registry();cat=mods["nol_ref_catalog"].catalog(loaded)
        runner,verify=nol.ref_session_runner(loaded,cat);reg=mods["nol_ref_registry"].GraphRegistry(cat,runner,verify_sources=verify)
        def execute(node_id,values,outputs):
            pin=cat[node_id]
            body={"schema":"nol.ref-graph.v1","name":"rust_fixture","inputs":pin["inputs"],"nodes":{"n":{"node_id":node_id,"source_sha256":pin["source_sha256"],"version":pin["version"]}},"wires":[{"source":"$"+field,"to":"n."+field,"guard":None} for field in sorted(values)],"outputs":{field:"n."+field for field in outputs}}
            return reg.run(p.compile_graph_ir(body,cat),values)
        actual=execute(pure.GRAPH_ID,data,["status","graph","graph_sha256","full_semantic_impact_status"])
        self.assertEqual(actual["outputs"]["graph_sha256"],res["graph_sha256"]);self.assertEqual(actual["runtime_llm_calls"],0)
        newer=copy.deepcopy(data);newer["observations"][1]["source_sha256"]="c"*64
        after=run_module_graph(pure.GRAPH_ID,newer)
        change=execute(pure.IMPACT_ID,{"before":res,"after":after},["safe_affected","known_affected","full_semantic_impact_status"])
        self.assertEqual(change["outputs"]["safe_affected"],["src/a.rs","src/main.rs"]);self.assertEqual(change["runtime_llm_calls"],0)
        forged=copy.deepcopy(res);forged["graph"]["edges"][0]["to"]="src/missing.rs";forged["graph_sha256"]=pure._sha256_obj(forged["graph"]);forged["result_sha256"]=pure._sha256_obj({k:v for k,v in forged.items() if k!="result_sha256"})
        chk=run_module_graph(pure.IMPACT_ID,{"before":res,"after":forged})
        self.assertEqual(chk["status"],"HOLD");self.assertFalse(chk["coverage_known"])

    @unittest.skipUnless(LIVE_TOOL is not None,"requires --live pinned absolute Rust Analyzer artifact")
    def test_host_parser_incremental_and_holds(self):
        base = {
            "src/main.rs": "mod a; mod b; mod inline { mod nested; } fn main() {}\n",
            "src/a.rs": "fn a() {}\n",
            "src/b.rs": "fn b() {}\n",
            "src/inline/nested.rs": "fn n() {}\n",
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            raw = _write_proj(root, base)
            with RustImportSession(LIVE_TOOL,root) as sess:
                g1=sess.index_project(root)
                self.assertEqual(g1["status"],"READY_MODULE_SCOPE")
                self.assertEqual(g1["full_semantic_impact_status"],"HOLD")
                self.assertEqual(g1["parse_count"],4)
                self.assertEqual({e["to"] for e in g1["graph"]["edges"] if e["from"]=="src/main.rs"},{"src/a.rs","src/b.rs","src/inline/nested.rs"})
                self.assertTrue(all(p.read_bytes()==v for p,v in raw.items()))
                (root/"src/a.rs").write_text("// comment\nfn a() {}\n",encoding="utf8")
                g2=sess.index_project(root)
                self.assertEqual(g2["parse_count"],1);self.assertEqual(len(g2["reused_paths"]),3)
                impact=sess.impact(g1,g2)
                self.assertEqual(set(impact["safe_affected"]),{"src/a.rs","src/main.rs"})
                with RustImportSession(LIVE_TOOL,root) as fresh:
                    cold=fresh.index_project(root)
                self.assertEqual(cold["graph_sha256"],g2["graph_sha256"]);self.assertEqual(cold["output_sha256"],g2["output_sha256"])
                (root/"src/a.rs").write_bytes(raw[root/"src/a.rs"])
                restored=sess.index_project(root)
                self.assertEqual(restored["graph_sha256"],g1["graph_sha256"])
                self.assertTrue(all(p.read_bytes()==v for p,v in raw.items()))
                self.assertEqual(g1["parser_exe_sha256"],restored["parser_exe_sha256"])
                print(json.dumps({"test":"rust_actual_module_refresh","nodes":len(g1["graph"]["nodes"]),"edges":len(g1["graph"]["edges"]),"cold_ms":g1["volatile"]["elapsed_ms"],"changed_ms":g2["volatile"]["elapsed_ms"],"parsed":1,"reused":3,"graph_sha256":g1["graph_sha256"],"output_sha256":g1["output_sha256"],"parser_exe_sha256":g1["parser_exe_sha256"]}))
        for bad in [
            {"src/main.rs": "use bevy::prelude::*;\nfn main() {}\n"},
            {"src/main.rs": "#[cfg(test)]\nmod a;\nfn main() {}\n", "src/a.rs": "fn a() {}\n"},
            {"src/main.rs": 'include!("x.rs");\nfn main() {}\n'},
            {"src/main.rs": "mod a;\nfn main() {}\n", "src/a.rs": "fn a() {}\n", "src/a/mod.rs": "fn a() {}\n"},
            {"src/main.rs": "fn broken(\n"},
        ]:
            with tempfile.TemporaryDirectory() as td:
                root = Path(td).resolve()
                _write_proj(root, bad)
                with RustImportSession(LIVE_TOOL,root) as sess:
                    res=sess.index_project(root)
                    self.assertEqual(res["status"],"HOLD")
                    self.assertEqual(set(sess.impact(res,res)["safe_affected"]),{n["id"] for n in res["graph"]["nodes"]})

    @unittest.skipUnless(LIVE_TOOL is not None, "requires --live <abs_tool_path>")
    def test_live_cli_ready_and_hold(self):
        self.assertTrue(LIVE_TOOL.is_absolute() and LIVE_TOOL.exists())
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            _write_proj(root, {"src/main.rs": "mod a;\nfn main() {}\n", "src/a.rs": "fn a() {}\n"})
            ok = subprocess.run([sys.executable, "-B",str(ROOT / "nol.py"), "ref", "rust-import", "--project", str(root), "--tool", str(LIVE_TOOL)], capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertIn("READY_MODULE_SCOPE", ok.stdout)
            (root / "src/a.rs").write_text("fn broken(\n")
            hold = subprocess.run([sys.executable, "-B",str(ROOT / "nol.py"), "ref", "rust-import", "--project", str(root), "--tool", str(LIVE_TOOL)], capture_output=True, text=True)
            self.assertEqual(hold.returncode, 2)
            self.assertIn("HOLD", hold.stdout)


    @unittest.skipUnless(LIVE_TOOL is not None,"requires --live pinned tool")
    def test_cache_cross_process_real_parser(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve()
            _write_proj(root,{"src/main.rs":"mod a;\nfn main() {}\n","src/a.rs":"fn a() {}\n"})
            cache=root/"private-cache.json"
            def call(*extra):
                proc=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"ref","rust-import","--project",str(root),"--tool",str(LIVE_TOOL),*extra],capture_output=True,text=True)
                return proc.returncode,json.loads(proc.stdout)
            code,before=call("--cache-out",str(cache))
            self.assertEqual(code,0)
            digest=before["cache_sha256"]
            raw=cache.read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),digest)
            (root/"src/a.rs").write_text("// change\nfn a() {}\n",encoding="utf8")
            code,after=call("--cache-in",str(cache),"--cache-sha256",digest)
            self.assertEqual(code,0);self.assertEqual(after["parse_count"],1);self.assertEqual(len(after["reused_paths"]),1)
            code,cold=call()
            self.assertEqual(code,0);self.assertEqual(cold["graph_sha256"],after["graph_sha256"]);self.assertEqual(cold["output_sha256"],after["output_sha256"])
            self.assertEqual(cold["parse_evidence_sha256"],after["parse_evidence_sha256"])
            self.assertEqual(cache.read_bytes(),raw)
            bad=json.loads(raw);bad["records"][0]["facts"]["modules"]=123
            badraw=json.dumps(bad,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()
            badpath=root/"malformed-cache.json";badpath.write_bytes(badraw)
            self.assertEqual(call("--cache-in",str(badpath),"--cache-sha256",hashlib.sha256(badraw).hexdigest())[0],2)
            self.assertEqual(call("--cache-in",str(cache),"--cache-sha256","0"*64)[0],2)
            self.assertEqual(call("--cache-out",str(cache))[0],2);self.assertEqual(cache.read_bytes(),raw)
            print(json.dumps({"test":"cache_cross_process","cold_ms":cold["volatile"]["elapsed_ms"],"warm_changed_ms":after["volatile"]["elapsed_ms"],"parse_count":after["parse_count"],"reused_paths":len(after["reused_paths"]),"graph_sha256":after["graph_sha256"],"cache_bytes":len(raw),"cache_sha256":digest}))

    @unittest.skipUnless(os.name=="nt" and LIVE_TOOL is not None,"Windows actual file-sharing handle test requires pinned tool")
    def test_windows_private_parser_release_and_persistent_lock(self):
        import ctypes
        from ctypes import wintypes as w
        kernel=ctypes.WinDLL("kernel32",use_last_error=True)
        kernel.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE]
        kernel.CreateFileW.restype=w.HANDLE
        kernel.CloseHandle.argtypes=[w.HANDLE];kernel.CloseHandle.restype=w.BOOL
        for release_on_first_failure,share_mode in ((True,1),(True,0),(False,1)):
            with tempfile.TemporaryDirectory() as td:
                root=Path(td).resolve()
                _write_proj(root,{"src/main.rs":"fn main() {}\n"})
                sess=RustImportSession(LIVE_TOOL,root)
                self.assertEqual(sess.index_project(root)["parse_count"],1)
                private=sess._private_dir;exe=sess._exe_path
                # Read-share only: genuine OS lock preventing deletion, not a fake exception.
                h=kernel.CreateFileW(str(exe),0x80000000,share_mode,None,3,0x80,None)
                self.assertNotIn(h,(None,ctypes.c_void_p(-1).value))
                errors=[];real_cleanup=sess._temp_dir_obj.cleanup
                def observed_cleanup():
                    nonlocal h
                    try:real_cleanup()
                    except PermissionError as error:
                        errors.append(error.winerror)
                        if release_on_first_failure and h is not None:
                            self.assertTrue(kernel.CloseHandle(h));h=None
                        raise
                sess._temp_dir_obj.cleanup=observed_cleanup
                try:
                    if release_on_first_failure:
                        sess.close()
                        self.assertEqual(errors,[32]);self.assertFalse(private.exists())
                    else:
                        with self.assertRaises(PermissionError) as observed:sess.close()
                        self.assertEqual(observed.exception.winerror,32)
                        self.assertTrue(private.exists());self.assertGreater(len(errors),1)
                        with self.assertRaises(RuntimeError):sess.index_project(root)
                finally:
                    if h is not None:self.assertTrue(kernel.CloseHandle(h))
                    sess.close()
                self.assertFalse(private.exists());self.assertFalse(exe.exists())
        print(json.dumps({"test":"windows_private_parser_real_share_lock","released_after_observation":True,"persistent_lock_refused":True,"directory_removed_after_release":True}))

    def test_root_address_change_and_depth_bound(self):
        obs=[{"path":"src/main.rs","source_sha256":"a"*64,"modules":[{"context":[],"name":"a","external":True,"path_override":None,"line":1}],"paths":[],"issues":[]},
             {"path":"src/a.rs","source_sha256":"b"*64,"modules":[],"paths":[],"issues":[]}]
        cfg={"manifest_sha256":None,"issues":[]}
        before=pure.graph(obs,["src/main.rs"],cfg)
        after=pure.graph(obs,["src/main.rs","src/a.rs"],cfg)
        self.assertIn("src/a.rs",pure.impact(before,after)["known_affected"])
        bad=copy.deepcopy(obs)
        bad[1]["modules"]=[{"context":["nested"]*64,"name":"last","external":False,"path_override":None,"line":1}]
        deep=pure.graph(bad,["src/main.rs"],cfg)
        self.assertEqual(deep["status"],"HOLD")
        self.assertIn("logical_module_address_bound",{x["reason"] for x in deep["graph"]["issues"]})

    @unittest.skipUnless(LIVE_TOOL is not None,"requires --live pinned absolute Rust Analyzer artifact")
    def test_generic_manifest_custom_target_path_and_no_build(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve()
            (root/"src").mkdir()
            (root/"Cargo.toml").write_text('[package]\nname="demo"\nversion="0.1.0"\n[lib]\npath="src/custom.rs"\n[dependencies]\nunknown="1"\n',encoding="utf8")
            (root/"src/custom.rs").write_text('#[path="renamed.rs"] mod a;\n',encoding="utf8")
            (root/"src/renamed.rs").write_text('pub fn a() {}\n',encoding="utf8")
            (root/"build.rs").write_text('compile_error!("must never run cargo");\n',encoding="utf8")
            before={p:p.read_bytes() for p in root.rglob("*") if p.is_file()}
            with RustImportSession(LIVE_TOOL,root) as sess:
                r=sess.index_project(root)
                self.assertEqual(r["status"],"HOLD")
                self.assertEqual(r["graph"]["roots"],["src/custom.rs"])
                self.assertEqual({e["to"] for e in r["graph"]["edges"]},{"src/renamed.rs"})
                self.assertIn("dependencies_unsupported",r["graph"]["configuration"]["issues"])
                self.assertIn("build_script_unsupported",r["graph"]["configuration"]["issues"])
                self.assertTrue(all(p.read_bytes()==v for p,v in before.items()))
                repeat=sess.index_project(root);self.assertEqual(repeat["parse_count"],0)
                self.assertEqual(r["parse_evidence_sha256"],repeat["parse_evidence_sha256"])

if __name__ == "__main__":
    unittest.main()
