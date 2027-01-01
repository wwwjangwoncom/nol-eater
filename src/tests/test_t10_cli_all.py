"""Public-safe synthetic fixtures: run all eleven T10 nodes and route selector with Python only."""
import hashlib,json,os,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
PRI={"notion.poll_diff.v1":"notion","mail.triage_filter.v1":"mail","slack.thread_diff.v1":"slack","radar.metrics_diff.v1":"radar"}
FIX={k:ROOT/"fixtures/automation_priority"/(v+".json") for k,v in PRI.items()}
FIX.update({p.stem:p for p in sorted((ROOT/"fixtures/automation_secondary").glob("*.json"))})
FIX["agent.cli_route.v1"]=ROOT/"fixtures/cli_route/synthetic.json"
def call(*args,expected=0):
    p=subprocess.run([sys.executable,str(ROOT/"nol.py"),*args],env={**os.environ,"PATH":""},cwd=ROOT,capture_output=True,encoding="utf-8",timeout=10)
    data=json.loads(p.stdout)
    assert p.returncode==expected,(args,p.returncode,data)
    return data,p.returncode
def main():
    listing,_=call("list","--automation")
    assert set(FIX)<={x["id"] for x in listing["nodes"]} and len(FIX)==12
    rows=[]
    for node,fi in sorted(FIX.items()):
        desc,_=call("inspect",node);assert desc["id"]==node and not any(desc["capabilities"].values())
        payload=fi.read_text(encoding="utf-8")
        a,code=call("run",node,"--input",payload)
        b,_=call("run",node,"--input",payload)
        assert a["extra_llm_calls"]==0 and a["backend"]=="python-automation"
        canon=json.dumps(a["result"]["value"],ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
        assert hashlib.sha256(canon.encode()).hexdigest()==a["result_sha256"]==b["result_sha256"]
        assert a["result"]==b["result"]
        workflow=json.dumps({"signature":node,"completed_runs":3,"locale":"ko"})
        resolved,_=call("preflight","--workflow",workflow)
        assert resolved["route"]=="VERIFIED_REUSE" and resolved["node_id"]==node and resolved["node_suggestion"] is None
        reused,_=call("run","auto","--input",payload,"--workflow",workflow)
        assert reused["result_sha256"]==a["result_sha256"] and reused["workflow_resolution"]["route"]=="VERIFIED_REUSE"
        _,bad=call("run",node,"--input","[]",expected=1)
        rows.append({"node":node,"command":"python3 ./nol.py run "+node+" --input \"$(cat "+str(fi.relative_to(ROOT))+")\"","exit":code,"negative_exit":bad,"replay_match":True,"verified_reuse":True,"result_sha256":a["result_sha256"],"source_sha256":desc["source_sha256"],"extra_llm_calls":0})
    for node,fixture in [("demo.double.v1",{"version":"1.0.0","value":7}),("qa.dedup.ids.v1",{"records":[{"id":"A"},{"id":"A"}]})]:
        payload=json.dumps(fixture);meta=json.dumps({"signature":node,"completed_runs":3})
        a,_=call("run",node,"--input",payload);b,_=call("run","auto","--input",payload,"--workflow",meta)
        assert a["result_sha256"]==b["result_sha256"]
    unknown,_=call("preflight","--workflow",'{"signature":"example.unregistered.v1","completed_runs":3,"locale":"ko"}')
    assert unknown["node_suggestion"]=="놀이터에 추가할까요?" and unknown["paid_calls_authorized"] is False
    # Direct command with absent workflow is the original API; no route nudge.
    assert all(r["exit"]==0 for r in rows)
    print(json.dumps({"status":"PASS","nodes":rows,"legacy_demo_qa_reuse":True,"unknown_workflow_nudge":True,"empty_path":True,"runtime_extra_llm_calls":0},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
