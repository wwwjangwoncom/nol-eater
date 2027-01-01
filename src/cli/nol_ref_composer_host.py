"""First-build orchestration: reuse verified compiler/runner and explicit local promotion."""
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

def _sha(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf8")).hexdigest()
def _hold(reason):
    return {"status":"HOLD","reason":reason,"runtime_llm_calls":0,"external_actions":0}
def _parent_body(name,child,graph):
    return {"schema":"nol.ref-graph.v1","name":name,"inputs":dict(graph["inputs"]),
            "nodes":{"child":{k:child[k] for k in ("node_id","version","source_sha256")}},
            "wires":[{"source":"$"+i,"to":"child."+i,"guard":None} for i in sorted(graph["inputs"])],
            "outputs":{o:"child."+o for o in sorted(graph["outputs"])}}

def execute(action,request,composer,leaf,leaf_pin,modules,cat,runner,verify,verify_composer,root):
    if action not in {"compose","compose-run","compose-promote-run"}:return _hold("invalid_action")
    if type(request) is not dict:return _hold("invalid_request")
    keys={"name","inputs","outputs"}
    if action!="compose":keys.add("values")
    if action=="compose-promote-run":keys.add("approved_promotion")
    if set(request)!=keys:return _hold("invalid_request_keys")
    plan={k:request[k] for k in ("name","inputs","outputs")}
    parser=modules["nol_ref_parser"]
    start=time.perf_counter()
    roles=json.loads(json.dumps(composer.ROLE_BINDINGS))
    def compose(catalog,role_map):
        return composer.compose(plan,catalog,role_map,None,None,direct_compile=lambda body:parser.compile_graph_ir(body,catalog),direct_export=lambda g:parser.export_graph_source(g,catalog))
    result=compose(cat,roles)
    result["compose_ms"]=(time.perf_counter()-start)*1000
    if action=="compose":return result
    if result.get("status") not in {"COMPOSED","PROPOSED"}:return result
    if type(request.get("values")) is not dict or type(plan["inputs"]) is not dict or set(request["values"])!=set(plan["inputs"]):
        return _hold("values_must_match_declared_inputs")
    modules["nol_ref_runtime"]._fields(request["values"],{k:v["type"] for k,v in plan["inputs"].items()},"composer inputs")
    promotion=None
    if action=="compose-promote-run":
        if request.get("approved_promotion") is not True:return _hold("explicit_promotion_approval_required")
        expected={"type":"number","unit":"count.records.v1","role":"tests.selected.count"}
        if result.get("status")!="PROPOSED" or len(result.get("missing",[]))!=1 or result["missing"][0].get("contract")!=expected:
            return _hold("only_vetted_selected_count_missing_role_can_be_promoted")
        before=result
        verify_composer()
        evidence=leaf.verify_fixture()
        if evidence.get("positive")!=3 or evidence.get("negative")!=6:return _hold("promotion_fixture_gate_failed")
        newcat=dict(cat)
        newcat[leaf.NODE_ID]={"version":"1.0.0","source_sha256":leaf_pin,"effect":"pure_det","inputs":{"selected_cases":"array","selection_status":"string"},"outputs":{"count":"number"}}
        roles[leaf.NODE_ID]=composer.PROMOTED_ROLE
        result=compose(newcat,roles)
        if result.get("status")!="COMPOSED":return result
        # Promotion demonstrates a real geometric connection, not a caller-
        # asserted READY status. Require both leaf ports from the same locked
        # selection node; arbitrary external selected-case arrays are not proof.
        graph=result["graph"]
        leaf_alias=[a for a,p in graph["nodes"].items() if p["node_id"]==leaf.NODE_ID]
        selection_alias=[a for a,p in graph["nodes"].items() if p["node_id"]=="dev.test_selection.v1"]
        if len(leaf_alias)!=1 or len(selection_alias)!=1:return _hold("promotion_requires_locked_selection_predecessor")
        want={(selection_alias[0]+".selected_cases",leaf_alias[0]+".selected_cases"),(selection_alias[0]+".status",leaf_alias[0]+".selection_status")}
        got={(w["source"],w["to"]) for w in graph["wires"] if w["to"].startswith(leaf_alias[0]+".") and w["guard"] is None}
        if got!=want:return _hold("promotion_requires_verified_selection_edges")
        identity={"node_id":leaf.NODE_ID,"version":"1.0.0","source_sha256":leaf_pin,"contract":newcat[leaf.NODE_ID],"semantic_roles":roles[leaf.NODE_ID],"evidence":evidence}
        identity_sha=_sha(identity)
        # Reuse the actual existing local capture ledger, in a temporary path only.
        with tempfile.TemporaryDirectory(prefix="nol-composer-promotion-") as tmp:
            ledger=Path(tmp)/"promotion-ledger.json"
            cmd=[sys.executable,"-B",str(Path(root)/"nol.py"),"universe.auto_capture.v1","record","--stdin","--ledger",str(ledger)]
            body=json.dumps({"title":"Verified synthetic selected-case count","domain":"synthetic","slug":"selected-count","source_sha256":identity_sha},separators=(",",":")).encode()
            p=subprocess.run(cmd,input=body,capture_output=True,timeout=30,shell=False)
            if p.returncode!=0:return _hold("existing_capture_gate_failed")
            captured=json.loads(p.stdout)
            if captured.get("ok") is not True or not captured.get("ledger_sha256"):return _hold("existing_capture_receipt_invalid")
        promotion={"status":"PROMOTED_SESSION_ONLY","before":before,"identity":identity,"identity_sha256":identity_sha,"capture_ledger_sha256":captured["ledger_sha256"],"scope":"vetted synthetic role only; arbitrary generated code HOLD"}
        cat=newcat
    if result.get("status")!="COMPOSED":return result
    scopes={}
    def checked_run(node_id,values):
        if promotion is not None and node_id==leaf.NODE_ID:return leaf.execute(node_id,values)
        receipt=runner(node_id,values)
        value=receipt["result"]["value"]
        expected={"repo.graph_index.v1":"READY","repo.snapshot_delta.v1":"READY","build.incremental_dag.v1":"PASS","dev.test_selection.v1":"READY"}
        informational={"agent.catalog_refresh_diff.v1":"supplied_advisory_catalog_diff_not_live_availability", "qa.test_result_aggregate.v1":"aggregation_not_test_pass_claim"}
        if node_id=="search.snapshot_query.v1":
            if value.get("candidate_snapshot") is not True or value.get("live_complete") is not False or value.get("freshness")!="unknown":
                raise parser.NolDiagnostic("E_NODE_HOLD","snapshot candidate scope mismatch")
            scopes[node_id]="supplied_snapshot_candidate_only_not_live_complete"
        elif node_id in {"rust.module_file_graph.v1","rust.module_impact.v1"}:
            if value.get("status")!="READY_MODULE_SCOPE" or value.get("full_semantic_impact_status")!="HOLD":raise parser.NolDiagnostic("E_NODE_HOLD","Rust semantic dependency scope incomplete")
            scopes[node_id]="module_file_only_not_full_rust_semantic_impact"
        elif node_id in informational:scopes[node_id]=informational[node_id]
        elif node_id in {"primitive.u32_compare.v1","primitive.u32_increment.v1","primitive.u32_multiply.v1","primitive.order_select_text.v1"}:
            scopes[node_id]="pure_checked_integer_or_printable_text_contract"
        elif node_id not in expected and node_id not in {"task.eta_progress.v1","launch.post_monitor.v1"}:
            raise parser.NolDiagnostic("E_NODE_HOLD","node result interpretation unavailable")
        if ((node_id in expected and value.get("status")!=expected[node_id]) or (node_id=="task.eta_progress.v1" and value.get("status") not in {"ESTIMATED","COMPLETE"}) or (node_id=="launch.post_monitor.v1" and (value.get("status")!="READY" or value.get("observations_incomplete") is not False))):
            raise parser.NolDiagnostic("E_NODE_HOLD","upstream node status does not permit execution")
        return receipt
    def checked_verify():
        verify();verify_composer()
    registry=modules["nol_ref_registry"].GraphRegistry(cat,checked_run,verify_sources=checked_verify)
    graph=result["graph"];values={k:request["values"][k] for k in graph["inputs"]}
    tick=time.perf_counter()
    execution=registry.run(graph,values)
    result.update(status="EXECUTED",execution=execution,evidence_scope=dict(sorted(scopes.items())),execute_ms=(time.perf_counter()-tick)*1000)
    if promotion is not None:
        ref=registry.attach(graph)
        second_name="surviving_"+graph["graph_sha256"][:16]
        other_body={k:v for k,v in graph.items() if k not in ("graph_sha256","contract_sha256")}
        other_body["name"]=second_name
        other=parser.compile_graph_ir(other_body,cat);other_ref=registry.attach(other)
        parent=parser.compile_graph_ir(_parent_body("first_parent",ref,graph),registry.catalog())
        other_parent=parser.compile_graph_ir(_parent_body("other_parent",other_ref,other),registry.catalog())
        first=registry.run(parent,values)
        prior=registry.run(other_parent,values)
        detached=registry.detach(ref["node_id"])
        rejected=False
        try:registry.run(parent,values)
        except parser.NolDiagnostic:rejected=True
        after=registry.run(other_parent,values)
        if not rejected or ref["node_id"] in registry.catalog() or other_ref["node_id"] not in registry.catalog() or leaf.NODE_ID not in registry.catalog() or registry.catalog()[leaf.NODE_ID]["source_sha256"]!=leaf_pin or first["output_sha256"]!=prior["output_sha256"] or prior["output_sha256"]!=after["output_sha256"] or execution["output_sha256"]!=after["output_sha256"]:
            return _hold("geometric_lifecycle_gate_failed")
        promotion["lifecycle"]={"attached":ref,"other_attached":other_ref,"parent":parent,"parent_execution":first,"detached":detached,"old_parent_rejected":rejected,"remaining_reference_output_sha256":after["output_sha256"],"same_output_sha256":True,"source_identity_preserved":registry.catalog()[leaf.NODE_ID]["source_sha256"]==leaf_pin}
        result["promotion"]=promotion
    return result
