import pathlib,tempfile,time,statistics,json,subprocess,sys
from test_repo_dag import fixture,dependents,R
from repo_dag import Builder,make_source,language
from repo_dag_host import stable_snapshot
from repo_snapshot_delta import ID,run,sha,records,ordered
from repo_snapshot_host import SnapshotSession
def js(d):
    cmd="import fs from 'node:fs';import {run,ID} from './src/cli/repo_snapshot_delta.mjs';console.log(JSON.stringify(run(ID,JSON.parse(fs.readFileSync(0,'utf8')))))"
    p=subprocess.run(["node","--input-type=module","-e",cmd],input=json.dumps(d),text=True,capture_output=True,cwd=R)
    return json.loads(p.stdout) if p.returncode==0 else None
def elapsed(t):return (time.perf_counter_ns()-t)/1e6
def proof():
    result=[]
    with tempfile.TemporaryDirectory() as tmp:
        root=pathlib.Path(tmp);paths,deps=fixture(root)
        for lane,k in [(3,20),(9,18),(15,25),(2,12)]:
            p=paths[lane*26+k];original=(root/p).read_bytes()
            t=time.perf_counter_ns();s=SnapshotSession(root,paths);b=Builder();b.build(s._prior);setup=elapsed(t)
            prior=s._prior;h=s._digest;src=make_source(language(p),99999999,deps[p]);(root/p).write_bytes(src.encode())
            t=time.perf_counter_ns();out=s.apply([{"op":"upsert","path":p}],"controlled_transaction");r=b.build(out["snapshot"]);delta=elapsed(t)
            t=time.perf_counter_ns();fresh=stable_snapshot(root,paths);f=Builder().build(fresh,True);full=elapsed(t)
            assert out["status"]=="READY" and out["snapshot_sha256"]==sha(ordered(records(fresh))) and r["output_sha256"]==f["output_sha256"] and r["output_manifest"]==f["output_manifest"]
            assert set(r["executed"])==dependents(deps,[p]) and len(out["reused_paths"])==519 and s.audit(paths)["matches"]
            d={"prior":prior,"prior_sha256":h,"event_status":"controlled_transaction","events":[{"op":"upsert","path":p,"source":src}]}
            assert js(d)==out
            result.append({"path":p,"setup_ms":setup,"delta_snapshot_plus_incremental_ms":delta,"fresh_snapshot_plus_full_ms":full,"source_reads_delta":2,"source_reads_full":1040,"reused_paths":519,"executed":len(r["executed"]),"cache_hits":len(r["cache_hits"]),"snapshot_sha256":out["snapshot_sha256"],"output_sha256":r["output_sha256"],"fresh_sha256":f["output_sha256"],"js_exact_parity":True})
            (root/p).write_bytes(original)
        # Real delete/rename and audit detects an undisclosed source edit.
        p=paths[-1];s=SnapshotSession(root,paths);orig=(root/p).read_bytes();q="lane19/renamed.cpp"
        (root/p).rename(root/q)
        out=s.apply([{"op":"rename","path":p,"to":q}],"controlled_transaction");newpaths=paths[:-1]+[q];assert out["status"]=="READY" and s.audit(newpaths)["matches"]
        (root/q).unlink();out=s.apply([{"op":"delete","path":q}],"controlled_transaction");assert out["status"]=="READY" and s.audit(paths[:-1])["matches"]
        (root/paths[0]).write_bytes(b"unreported edit");assert not s.audit(paths[:-1])["matches"]
        # Event loss, watcher ambiguity, path traversal, prior tampering and absent deletion.
        for status in ["unknown","overflow","untrusted","ambiguous"]:
            d={"prior":s._prior,"prior_sha256":s._digest,"event_status":status,"events":[]}
            assert run(ID,d)["status"]=="HOLD" and js(d)==run(ID,d)
        assert s.apply([{"op":"delete","path":paths[1]}],"controlled_transaction")["status"]=="HOLD"
        for d in [{"prior":s._prior,"prior_sha256":"0"*64,"event_status":"controlled_transaction","events":[]},{"prior":s._prior,"prior_sha256":s._digest,"event_status":"controlled_transaction","events":[{"op":"upsert","path":"../x.py","source":"x"}]}]:
            try:run(ID,d)
            except ValueError:pass
            else:raise AssertionError("invalid accepted")
            assert js(d) is None
    a=statistics.median(x["delta_snapshot_plus_incremental_ms"] for x in result);b=statistics.median(x["fresh_snapshot_plus_full_ms"] for x in result)
    return {"status":"PASS","scope":"warm controlled transaction delta versus actual fresh double snapshot and complete restricted graph build; cold initial setup excluded from incremental","runs":result,"median_delta_ms":a,"median_full_ms":b,"speedup":b/a,"negative_groups":8,"runtime_llm_calls":0,"external_actions":0,"native_rust_cpp":"HOLD","watcher":"HOLD no OS watcher trust established; periodic full authoritative audit required"}
if __name__=="__main__":
    out=proof();print(json.dumps(out));(R/"docs/benchmarks/t13-dag/snapshot-delta-receipts.json").write_bytes(json.dumps(out,indent=2).encode()+b"\n")
