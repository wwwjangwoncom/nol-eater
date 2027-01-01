import copy
import base64, time, statistics
import json
import pathlib
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parent
while ROOT != ROOT.parent and not (ROOT / "nol.py").exists() and not (ROOT / "src" / "cli" / "nol_ref_geometry.py").exists():
    ROOT = ROOT.parent
for candidate in (ROOT, ROOT / "src"):
    s = str(candidate)
    if candidate.exists() and s not in sys.path:
        sys.path.insert(0, s)

import nol  # noqa: E402
from src.cli import nol_ref_geometry as host  # noqa: E402


LEAF_FILES = [{"path": "leaf.py", "source": "# NOL-DEPS: []\ndef build(deps):\n    return 3\n"}]


def _raise_text_sentinel(*_args, **_kwargs):
    raise AssertionError("text parser path forbidden in direct geometry execution")


class TestDirectRefGeometry(unittest.TestCase):
    def setUp(self):
        self.mods = nol.ref_modules()
        self.p = self.mods["nol_ref_parser"]
        self.rt = self.mods["nol_ref_runtime"]
        self.loaded = nol.automation_registry()
        self.cat = self.mods["nol_ref_catalog"].catalog(self.loaded)
        self.runner, self.verify = nol.ref_session_runner(self.loaded, self.cat)
        self.reg = self.mods["nol_ref_registry"].GraphRegistry(
            self.cat, self.runner, verify_sources=self.verify
        )
        self.codec = nol.ref_artifact_modules()[0]["nol_ref_artifact"]
        self.idx_entry = self.cat["repo.graph_index.v1"]
        self.idx_hash = self.idx_entry["source_sha256"]
        self.idx_ver = self.idx_entry.get("version", "1.0.0")

    def _base_ops(self):
        return [
            {"op": "add_input", "name": "prior", "type": "array"},
            {
                "op": "add_node",
                "alias": "n0",
                "node_id": "repo.graph_index.v1",
                "version": self.idx_ver,
                "source_sha256": self.idx_hash,
            },
            {"op": "connect", "source": "$prior", "to": "n0.files", "guard": None},
            {"op": "emit", "name": "graph", "source": "n0.graph_sha256"},
        ]

    def _exec(self, request, registry=None, catalog=None, runtime=None):
        reg = self.reg if registry is None else registry
        rt = self.rt if runtime is None else runtime
        if catalog is not None and registry is None:
            reg = self.mods["nol_ref_registry"].GraphRegistry(
                catalog, self.runner, verify_sources=None
            )
        return host.execute(request, reg, self.p, self.codec, rt)

    def _extract_graph(self, res):
        if isinstance(res, dict):
            for key in ("graph", "compiled", "canonical_graph"):
                val = res.get(key)
                if isinstance(val, dict) and "graph_sha256" in val:
                    return val
            if "graph_sha256" in res and "nodes" in res:
                return res
        raise AssertionError(f"cannot locate canonical graph in response: {res!r}")

    def _extract_outputs(self, res):
        if isinstance(res, dict):
            for key in ("outputs", "output", "result"):
                val = res.get(key)
                if isinstance(val, dict) and "outputs" in val and isinstance(val["outputs"], dict):
                    return val["outputs"]
                if isinstance(val, dict):
                    return val
        raise AssertionError(f"cannot locate run outputs in response: {res!r}")

    def _extract_blob(self,res):
        return base64.b64decode(res["package_base64"],validate=True)

    def _pack_direct_codecs(self,graph,direct=True):
        return {f"v{v}":self.codec.pack_graph(graph,self.cat,None if direct else self.p.compile_source,None if direct else self.p.format_graph,artifact_version=v,direct_validator=self.p.validate_graph_ir if direct else None) for v in (1,2)}

    def _unpack_codec(self,blob):
        return self.codec.unpack_graph(blob,self.cat,None,None,direct_validator=self.p.validate_graph_ir)["graph"]
    def test_compact_geometry_ops_v1_equivalence_and_negatives(self):
        roles = ["repo.graph_index.v1"]
        pin_sha256 = host.compact_pin_sha256(roles, self.cat)
        compact_ops = {
            "schema": "nol.geometry.ops.v1",
            "roles": roles,
            "pin_sha256": pin_sha256,
            "ops": [
                ["i", "prior", "array"],
                ["n", "n0", 0],
                ["w", "$prior", "n0.files"],
                ["e", "graph", "n0.graph_sha256"],
            ],
        }
        base_req = {
            "base": None,
            "expected_graph_sha256": None,
            "name": "many",
            "action": "run",
            "input": {"prior": LEAF_FILES},
        }

        compact_req = copy.deepcopy(base_req)
        compact_req["compact"] = compact_ops

        verbose_req = copy.deepcopy(base_req)
        verbose_req["ops"] = self._base_ops()

        compact_res = self._exec(compact_req)
        verbose_res = self._exec(verbose_req)

        self.assertEqual(compact_res["graph"], verbose_res["graph"])
        self.assertEqual(compact_res["result"]["output_sha256"], verbose_res["result"]["output_sha256"])
        if "graph_sha256" in compact_res and "graph_sha256" in verbose_res:
            self.assertEqual(compact_res["graph_sha256"], verbose_res["graph_sha256"])
        packs=[]
        for req in (compact_req,verbose_req):
            r=copy.deepcopy(req);del r["input"];r["action"]="pack"
            with patch.object(self.p,"compile_source",side_effect=_raise_text_sentinel):
                packs.append(self._exec(r)["package_sha256"])
        self.assertEqual(packs[0],packs[1])

        # Negative 1: changed pin
        bad_pin = copy.deepcopy(compact_req)
        bad_pin["compact"]["pin_sha256"] = "0" * 64
        with self.assertRaises((ValueError,TypeError)):
            self._exec(bad_pin)

        # Negative 2: bool role index
        bad_bool_role = copy.deepcopy(compact_req)
        bad_bool_role["compact"]["ops"][1] = ["n", "n0", False]
        with self.assertRaises((ValueError,TypeError)):
            self._exec(bad_bool_role)

        # Negative 3: mixed verbose + compact
        bad_mixed = copy.deepcopy(compact_req)
        bad_mixed["ops"]=self._base_ops()
        with self.assertRaises((ValueError,TypeError)):
            self._exec(bad_mixed)

        # Negative 4: unused role
        bad_unused_role = copy.deepcopy(compact_req)
        unused_roles = ["repo.graph_index.v1", "dev.test_selection.v1"]
        bad_unused_role["compact"]["roles"] = unused_roles
        bad_unused_role["compact"]["pin_sha256"] = host.compact_pin_sha256(unused_roles, self.cat)
        with self.assertRaises((ValueError,TypeError)):
            self._exec(bad_unused_role)

        # Negative 5: duplicate op
        bad_dup = copy.deepcopy(compact_req)
        bad_dup["compact"]["ops"].append(["n", "n0", 0])
        with self.assertRaises((ValueError,TypeError)):
            self._exec(bad_dup)

        # Negative 6: null explicit guard
        bad_null_guard = copy.deepcopy(compact_req)
        bad_null_guard["compact"]["ops"].append(["w", "$prior", "n0.files", None])
        with self.assertRaises((ValueError,TypeError)):
            self._exec(bad_null_guard)

        base=compact_res["graph"]
        larger={"base":base,"expected_graph_sha256":base["graph_sha256"],"action":"validate","compact":copy.deepcopy(compact_ops)}
        larger["compact"]["ops"]=[["n","n1",0],["w","$prior","n1.files"]]
        attached=self._exec(larger)["graph"]
        detached={"base":attached,"expected_graph_sha256":attached["graph_sha256"],"action":"validate","compact":{"schema":"nol.geometry.ops.v1","roles":[],"pin_sha256":host.compact_pin_sha256([],self.cat),"ops":[["W","$prior","n1.files"],["N","n1"]]}}
        self.assertEqual(self._exec(detached)["graph"],base)
        self.assertIn("n1",attached["nodes"])
        stale=copy.deepcopy(detached);stale["expected_graph_sha256"]="0"*64
        with self.assertRaises(ValueError):self._exec(stale)
        with self.assertRaises(ValueError):host.compact_pin_sha256([roles[0],roles[0]],self.cat)
        self.assertNotIn("n1",base["nodes"])


    def test_parity_with_explicit_text_source_and_nolg_v1_v2_under_parser_sentinel(self):
        old_src = "\n".join(
            [
                "@R 1 many",
                "in prior:array",
                f"node n0=repo.graph_index.v1@{self.idx_ver}#{self.idx_hash}",
                "$prior>n0.files",
                "emit graph=n0.graph_sha256",
                "",
            ]
        )
        old_graph = self.p.compile_source(old_src, self.cat)
        old_packs = self._pack_direct_codecs(old_graph,direct=False)
        old_out_raw = self.rt.execute_graph(
            old_graph, {"prior": LEAF_FILES}, self.cat, self.runner
        ) if hasattr(self.rt, "execute_graph") else self.rt.run_graph(
            old_graph, {"prior": LEAF_FILES}, self.cat, self.runner
        )
        old_outputs = old_out_raw["outputs"] if isinstance(old_out_raw, dict) and "outputs" in old_out_raw else old_out_raw

        with patch.object(self.p, "_parse", side_effect=_raise_text_sentinel), patch.object(
            self.p, "compile_source", side_effect=_raise_text_sentinel
        ), patch.object(self.p, "format_graph", side_effect=_raise_text_sentinel):
            val_res = self._exec(
                {
                    "base": None,
                    "expected_graph_sha256": None,
                    "name": "many",
                    "ops": self._base_ops(),
                    "action": "validate",
                }
            )
            direct_graph = self._extract_graph(val_res)
            self.assertEqual(direct_graph["graph_sha256"], old_graph["graph_sha256"])
            self.assertEqual(direct_graph, old_graph)

            run_res = self._exec(
                {
                    "base": None,
                    "expected_graph_sha256": None,
                    "name": "many",
                    "ops": self._base_ops(),
                    "action": "run",
                    "input": {"prior": LEAF_FILES},
                }
            )
            direct_outputs = self._extract_outputs(run_res)
            self.assertEqual(direct_outputs, old_outputs)
            self.assertIsInstance(direct_outputs["graph"], str)
            self.assertEqual(len(direct_outputs["graph"]), 64)

            pack_res = self._exec(
                {
                    "base": None,
                    "expected_graph_sha256": None,
                    "name": "many",
                    "ops": self._base_ops(),
                    "action": "pack",
                }
            )
            direct_packs = self._pack_direct_codecs(direct_graph)
            self.assertTrue(old_packs, "expected NOLG codec pack support")
            for ver_key, expected_bytes in old_packs.items():
                self.assertEqual(direct_packs[ver_key], expected_bytes)
                self.assertTrue(expected_bytes.startswith(b"NOLG"))
                unpacked = self._unpack_codec(expected_bytes)
                self.assertEqual(unpacked["graph_sha256"], old_graph["graph_sha256"])

            self.assertEqual(self._extract_blob(pack_res),old_packs["v2"])
            self.assertEqual(run_res["result"]["output_sha256"],old_out_raw["output_sha256"])
            self.assertEqual(run_res["result"]["runtime_llm_calls"],0)
            print(json.dumps({"test":"direct_graph_no_text_sentinel","graph_sha256":direct_graph["graph_sha256"],"output_sha256":run_res["result"]["output_sha256"],"NOLG_v1_bytes":len(old_packs["v1"]),"NOLG_v2_bytes":len(old_packs["v2"]),"text_parser_calls":0}))
            attached = self.reg.attach(direct_graph)
            self.assertIsNotNone(attached)

    def test_nested_attached_child_two_parents_surgical_mutation_under_sentinel(self):
        with patch.object(self.p, "_parse", side_effect=_raise_text_sentinel), patch.object(
            self.p, "compile_source", side_effect=_raise_text_sentinel
        ), patch.object(self.p, "format_graph", side_effect=_raise_text_sentinel):
            child_res = self._exec(
                {
                    "base": None,
                    "expected_graph_sha256": None,
                    "name": "many",
                    "ops": self._base_ops(),
                    "action": "validate",
                }
            )
            child_graph = self._extract_graph(child_res)
            self.reg.attach(child_graph)

            child_entry = self.reg.catalog()["graph.many.v1"]
            child_ver = child_entry.get("version", "1.0.0") if isinstance(child_entry, dict) else "1.0.0"
            child_pin_sha = (
                child_entry["source_sha256"]
                if isinstance(child_entry, dict) and "source_sha256" in child_entry
                else child_graph["graph_sha256"]
            )
            self.assertEqual(child_pin_sha, child_graph["graph_sha256"])

            def parent_ops():
                return [
                    {"op": "add_input", "name": "prior", "type": "array"},
                    {
                        "op": "add_node",
                        "alias": "c0",
                        "node_id": "graph.many.v1",
                        "version": child_ver,
                        "source_sha256": child_pin_sha,
                    },
                    {
                        "op": "add_node",
                        "alias": "n1",
                        "node_id": "repo.graph_index.v1",
                        "version": self.idx_ver,
                        "source_sha256": self.idx_hash,
                    },
                    {"op": "connect", "source": "$prior", "to": "c0.prior", "guard": None},
                    {"op": "connect", "source": "$prior", "to": "n1.files", "guard": None},
                    {"op": "emit", "name": "from_child", "source": "c0.graph"},
                    {"op": "emit", "name": "from_direct", "source": "n1.graph_sha256"},
                ]

            p1_res = self._exec(
                {
                    "base": None,
                    "expected_graph_sha256": None,
                    "name": "parent_alpha",
                    "ops": parent_ops(),
                    "action": "run",
                    "input": {"prior": LEAF_FILES},
                }
            )
            p1_graph = self._extract_graph(p1_res)
            p1_out = self._extract_outputs(p1_res)

            p2_res = self._exec(
                {
                    "base": None,
                    "expected_graph_sha256": None,
                    "name": "parent_beta",
                    "ops": parent_ops(),
                    "action": "run",
                    "input": {"prior": LEAF_FILES},
                }
            )
            p2_graph = self._extract_graph(p2_res)
            p2_out = self._extract_outputs(p2_res)

            self.assertNotEqual(p1_graph["graph_sha256"], p2_graph["graph_sha256"])
            self.assertEqual(p1_out["from_child"], p2_out["from_child"])
            self.assertEqual(p1_out["from_direct"], p1_out["from_child"])

            with self.assertRaises((host.GraphAuthoringError,self.p.NolDiagnostic,ValueError)):
                self._exec(
                    {
                        "base": p1_graph,
                        "expected_graph_sha256": p1_graph["graph_sha256"],
                        "ops": [{"op": "remove_node", "alias": "c0"}],
                        "action": "validate",
                    }
                )

            remove_ops = [
                {"op":"remove_emit","name":"from_child"},
                {"op":"disconnect","source":"$prior","to":"c0.prior","guard":None},
                {"op":"remove_node","alias":"c0"},
            ]
            p1_mut_res = self._exec(
                {
                    "base": p1_graph,
                    "expected_graph_sha256": p1_graph["graph_sha256"],
                    "ops": remove_ops,
                    "action": "run",
                    "input": {"prior": LEAF_FILES},
                }
            )
            p1_mut_out = self._extract_outputs(p1_mut_res)
            self.assertNotIn("from_child",p1_mut_out)
            self.assertEqual(p1_mut_out["from_direct"],p1_out["from_child"])
            self.assertEqual(self.reg.catalog()["graph.many.v1"]["source_sha256"],child_graph["graph_sha256"])

            p2_rerun = self._exec(
                {
                    "base": p2_graph,
                    "expected_graph_sha256": p2_graph["graph_sha256"],
                    "ops": [],
                    "action": "run",
                    "input": {"prior": LEAF_FILES},
                }
            )
            self.assertEqual(self._extract_outputs(p2_rerun), p2_out)

    def test_rejections_cas_inputs_duplicates_bad_hash_and_cycles(self):
        base_res = self._exec(
            {
                "base": None,
                "expected_graph_sha256": None,
                "name": "many",
                "ops": self._base_ops(),
                "action": "validate",
            }
        )
        base_graph = self._extract_graph(base_res)

        # Stale CAS
        with self.assertRaises((host.GraphAuthoringError,self.p.NolDiagnostic,ValueError)):
            self._exec(
                {
                    "base": base_graph,
                    "expected_graph_sha256": "0" * 64,
                    "ops": [],
                    "action": "validate",
                }
            )

        # Missing runtime input
        with self.assertRaises((host.GraphAuthoringError,self.p.NolDiagnostic,ValueError)):
            self._exec(
                {
                    "base": base_graph,
                    "expected_graph_sha256": base_graph["graph_sha256"],
                    "ops": [],
                    "action": "run",
                    "input": {},
                }
            )

        # Unconnected required node input
        with self.assertRaises((host.GraphAuthoringError,self.p.NolDiagnostic,ValueError)):
            self._exec(
                {
                    "base": None,
                    "expected_graph_sha256": None,
                    "name": "missing_wire",
                    "ops": [
                        {"op": "add_input", "name": "prior", "type": "array"},
                        {
                            "op": "add_node",
                            "alias": "n0",
                            "node_id": "repo.graph_index.v1",
                            "version": self.idx_ver,
                            "source_sha256": self.idx_hash,
                        },
                        {"op": "emit", "name": "graph", "source": "n0.graph_sha256"},
                    ],
                    "action": "validate",
                }
            )

        # Duplicate alias
        with self.assertRaises((host.GraphAuthoringError,self.p.NolDiagnostic,ValueError)):
            dup_ops = self._base_ops() + [
                {
                    "op": "add_node",
                    "alias": "n0",
                    "node_id": "repo.graph_index.v1",
                    "version": self.idx_ver,
                    "source_sha256": self.idx_hash,
                }
            ]
            self._exec(
                {
                    "base": None,
                    "expected_graph_sha256": None,
                    "name": "dup_alias",
                    "ops": dup_ops,
                    "action": "validate",
                }
            )

        # Bad source_sha256 pin
        with self.assertRaises((host.GraphAuthoringError,self.p.NolDiagnostic,ValueError)):
            bad_ops = self._base_ops()
            bad_ops[1] = dict(bad_ops[1], source_sha256="f" * 64)
            self._exec(
                {
                    "base": None,
                    "expected_graph_sha256": None,
                    "name": "bad_hash",
                    "ops": bad_ops,
                    "action": "validate",
                }
            )

        # Cycle detection via fake catalog entry with matching port types (array -> array)
        fake_cat = copy.deepcopy(self.cat)
        sample = copy.deepcopy(self.idx_entry)
        fake_sha = "a" * 64
        sample["node_id"] = "test.passthrough_array.v1"
        sample["version"] = "1.0.0"
        sample["source_sha256"] = fake_sha
        if isinstance(sample.get("inputs"), dict):
            sample["inputs"] = {"files": copy.deepcopy(next(iter(sample["inputs"].values())))}
        elif isinstance(sample.get("inputs"), list):
            first_in = copy.deepcopy(sample["inputs"][0])
            first_in["name"] = "files"
            first_in["type"] = "array"
            sample["inputs"] = [first_in]
        if isinstance(sample.get("outputs"), dict):
            out_proto = copy.deepcopy(next(iter(sample["outputs"].values())))
            if isinstance(out_proto, dict):
                out_proto["type"] = "array"
            else:
                out_proto = "array"
            sample["outputs"] = {"files_out": out_proto}
        elif isinstance(sample.get("outputs"), list):
            first_out = copy.deepcopy(sample["outputs"][0])
            first_out["name"] = "files_out"
            first_out["type"] = "array"
            sample["outputs"] = [first_out]
        fake_cat["test.passthrough_array.v1"] = sample

        with self.assertRaises((host.GraphAuthoringError,self.p.NolDiagnostic,ValueError)):
            self._exec(
                {
                    "base": None,
                    "expected_graph_sha256": None,
                    "name": "cycle_graph",
                    "ops": [
                        {
                            "op": "add_node",
                            "alias": "a",
                            "node_id": "test.passthrough_array.v1",
                            "version": "1.0.0",
                            "source_sha256": fake_sha,
                        },
                        {
                            "op": "add_node",
                            "alias": "b",
                            "node_id": "test.passthrough_array.v1",
                            "version": "1.0.0",
                            "source_sha256": fake_sha,
                        },
                        {"op": "connect", "source": "a.files_out", "to": "b.files", "guard": None},
                        {"op": "connect", "source": "b.files_out", "to": "a.files", "guard": None},
                        {"op": "emit", "name": "out", "source": "a.files_out"},
                    ],
                    "action": "validate",
                },
                catalog=fake_cat,
            )

    def test_cli_nol_ref_geometry_stdin_genuine_run(self):
        payload = {
            "base": None,
            "expected_graph_sha256": None,
            "name": "many",
            "ops": self._base_ops(),
            "action": "run",
            "input": {"prior": LEAF_FILES},
        }
        nol_entry = ROOT / "nol.py"
        if nol_entry.exists():
            cmd = [sys.executable, "-B",str(nol_entry), "ref", "geometry", "--input", "-"]
        else:
            cmd = [sys.executable, "-m", "nol", "ref", "geometry", "--input", "-"]

        proc = subprocess.run(
            cmd,
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            cwd=str(ROOT),
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"CLI failed: stderr={proc.stderr} stdout={proc.stdout}")
        parsed = json.loads(proc.stdout)
        outputs = self._extract_outputs(parsed)
        self.assertIn("graph", outputs)
        self.assertEqual(len(outputs["graph"]), 64)


    def test_typed_family_births_and_edges_no_text(self):
        for n in (10,100,1000):
            ops=self._base_ops()
            ops[1]={"op":"add_node_family","prefix":"n","start":0,"count":n,"node_id":"repo.graph_index.v1","version":self.idx_ver,"source_sha256":self.idx_hash}
            ops[2]={"op":"connect_family","source":"$prior","target":{"prefix":"n","start":0,"count":n,"port":"files"},"guard":None}
            explicit="@R 1 many\nin prior:array\n"+"".join(f"node n{i}=repo.graph_index.v1@{self.idx_ver}#{self.idx_hash}\n" for i in range(n))+"".join(f"$prior>n{i}.files\n" for i in range(n))+"emit graph=n0.graph_sha256\n"
            expected=self.p.compile_source(explicit,self.cat)
            req={"base":None,"expected_graph_sha256":None,"name":"many","ops":ops,"action":"run","input":{"prior":LEAF_FILES}}
            with patch.object(self.p,"_parse",side_effect=_raise_text_sentinel),patch.object(self.p,"compile_source",side_effect=_raise_text_sentinel),patch.object(self.p,"format_graph",side_effect=_raise_text_sentinel):
                r=self._exec(req)
                self.assertEqual(r["graph"],expected)
                self.assertEqual(r["expanded_operation_count"],2*n+2)
                self.assertEqual(len(r["result"]["executed_aliases"])+len(r["result"]["cached_aliases"]),1)
                self.assertEqual(len(r["result"]["dormant_aliases"]),n-1)
                self.assertEqual(r["result"]["runtime_llm_calls"],0)
                print(json.dumps({"test":"geometry_family","N":n,"structured_ops":4,"expanded_ops":2*n+2,"transport_bytes":len(self.p.canonical({k:v for k,v in req.items() if k!="input"}).encode()),"explicit_source_bytes":len(explicit.encode()),"graph_sha256":expected["graph_sha256"],"output_sha256":r["result"]["output_sha256"]}))
            for bad in (0,True,4097):
                change=copy.deepcopy(req);change["ops"][1]["count"]=bad
                with self.assertRaises((ValueError,self.p.NolDiagnostic)):self._exec(change)
        # Rehashed wrong contract pin and a reordered wire list are invalid IR.
        wrong=copy.deepcopy(expected);wrong["contract_sha256"]="0"*64
        wrong["graph_sha256"]=self.p.digest({k:v for k,v in wrong.items() if k!="graph_sha256"})
        with self.assertRaises(self.p.NolDiagnostic):self.p.validate_graph_ir(wrong,self.cat)
        unordered=copy.deepcopy(expected);unordered["wires"].reverse()
        unordered["graph_sha256"]=self.p.digest({k:v for k,v in unordered.items() if k!="graph_sha256"})
        with self.assertRaises(self.p.NolDiagnostic):self.p.validate_graph_ir(unordered,self.cat)

    def test_actual_automatic_composer_and_promotion_no_text_parser(self):
        from test_nol_first_build_composer import snapshot_request,promotion_request
        # Use the actual pinned production command path, not a stand-in.
        with patch.object(self.p,"_parse",side_effect=_raise_text_sentinel),patch.object(self.p,"compile_source",side_effect=_raise_text_sentinel),patch.object(self.p,"format_graph",side_effect=_raise_text_sentinel):
            result=nol.ref_compose_command("compose-run",["--input",json.dumps(snapshot_request())])
            self.assertEqual(result["status"],"EXECUTED",result)
            self.assertEqual(result["authoring_mode"],"DIRECT_GRAPH_IR")
            self.assertEqual(result["graph_sha256"],"2cd679cc7b6aafe4244b097ebdde3bb988e3d21cdbd58044134f498aab01e0be")
            self.assertEqual(result["execution"]["output_sha256"],"ca5c4b693ff8c40d22cd6dc0470bae0d13f163de19a7ff8288ac8b8ebfd608e5")
            promoted=nol.ref_compose_command("compose-promote-run",["--input",json.dumps({**promotion_request(),"approved_promotion":True})])
            self.assertEqual(promoted["status"],"EXECUTED",promoted)
            self.assertEqual(promoted["authoring_mode"],"DIRECT_GRAPH_IR")
            self.assertEqual(promoted["graph_sha256"],"e066fb56a638c9a56aa9c270dc86372e74b3c09fd96c3ba5f9bc4619546c2750")
            self.assertTrue(promoted["promotion"]["lifecycle"]["old_parent_rejected"])
            self.assertEqual(promoted["execution"]["output_sha256"],"6aea6dfe6561984cdc5c54ead84d47d2cf29e48253ae282aef237404adad4661")
        # Optional legacy source export remains exact after the graph is built.
        self.assertEqual(self.p.compile_source(result["source"],self.cat),result["graph"])

    def test_typed_family_zip_and_bounds(self):
        fake={"test.passthrough.v1":{"version":"1.0.0","source_sha256":"a"*64,"effect":"pure_det","inputs":{"x":"array"},"outputs":{"y":"array"}}}
        pin={"node_id":"test.passthrough.v1","version":"1.0.0","source_sha256":"a"*64}
        ops=[{"op":"add_input","name":"prior","type":"array"},
             {"op":"add_node_family","prefix":"a","start":0,"count":3,**pin},
             {"op":"add_node_family","prefix":"b","start":0,"count":3,**pin},
             {"op":"connect_family","source":"$prior","target":{"prefix":"a","start":0,"count":3,"port":"x"},"guard":None},
             {"op":"connect_family","source":{"prefix":"a","start":0,"count":3,"port":"y"},"target":{"prefix":"b","start":0,"count":3,"port":"x"},"guard":None},
             {"op":"emit","name":"out","source":"b0.y"}]
        req={"base":None,"expected_graph_sha256":None,"name":"ziptest","ops":ops,"action":"validate"}
        result=self._exec(req,catalog=fake)
        self.assertEqual(len(result["graph"]["nodes"]),6);self.assertEqual(len(result["graph"]["wires"]),6)
        self.assertIn({"source":"a2.y","to":"b2.x","guard":None},result["graph"]["wires"])
        bad=copy.deepcopy(req);bad["ops"][4]["source"]["count"]=2
        with self.assertRaises(ValueError):self._exec(bad,catalog=fake)
        bad=copy.deepcopy(req);bad["ops"][1]["count"]=4096
        with self.assertRaises(ValueError):self._exec(bad,catalog=fake)

if __name__ == "__main__":
    unittest.main()
