"""Three explicitly scoped synthetic task families using real existing verified nodes."""
import argparse, hashlib, json, sys, os
from pathlib import Path
from wave1_capture_reuse import cli, locked, Fail, Hold, NAME, regular_ledger, HEX
ROOT=Path(__file__).resolve().parents[1]
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf8")
def digest(x):return hashlib.sha256(canonical(x)).hexdigest()
def need(x,reason):
    if not x:raise Fail(reason)
def fixtures():
    return json.loads((ROOT/"fixtures/wave1_assistant_tasks.json").read_text("utf8"))
def oracle(plan):
    n=plan["node_id"];i=plan["input"]
    if n=="mail.triage_filter.v1":
        return {"passed":[dict(i["messages"][0],reason="important_sender")],"blocked":[dict(i["messages"][1],reason="no_reply_sender")],"should_fire":True}
    if n=="slack.thread_diff.v1":
        return {"new_messages":[i["messages"][1]],"next_last_ts":"2.000","should_fire":True}
    if n=="design.a11y_audit.v1":
        rows=[]
        for p,ratio in zip(i["checks"],(21.0,1.0)):
            rows.append(dict(p,ratio=ratio,ratioExact=ratio,basis="WCAG 1.4.3 normal text AA 4.5:1 / 1.4.6 AAA 7:1",requiredAA=4.5,passAA=ratio>=4.5,requiredAAA=7.0,passAAA=ratio>=7))
        return {"node":n,"standard":"WCAG 2.2 (1.4.3/1.4.6 contrast, 1.4.11 non-text contrast, 2.5.8/2.5.5 target size)","colorPairs":rows,"summary":{"pairs":2,"passAA":1,"failAA":1,"failAAA":1,"uiChecks":0,"uiFail":0},"uiChecks":[],"overall":"FAIL","note":"본 검수는 계산·규칙 기반이며 실제 화면 렌더링·스크린리더 수동 검증을 대체하지 않는다.","extra_llm_calls":0}
    raise Fail("fixture not allowlisted")
def inspect(n):
    d=cli(["inspect",n])
    need(d.get("id")==n and d.get("version")=="1.0.0" and isinstance(d.get("source_sha256"),str) and HEX.fullmatch(d["source_sha256"]),"missing trusted pin")
    need(d.get("extra_llm_calls")==0 and not any(d["capabilities"].values()),"unsafe node capabilities")
    return {"node_id":n,"version":d["version"],"source_sha256":d["source_sha256"],"contract_sha256":digest(d),"contract_scope":"actual CLI inspect metadata; verified exact synthetic input shape"}
def validate(plan):
    need(type(plan)is dict and set(plan)=={"node_id","input"},"invalid plan shape")
    allowed=[f["plan"] for f in fixtures() if f["plan"]["node_id"]==plan["node_id"]]
    need(len(allowed)==1 and canonical(plan)==canonical(allowed[0]),"input differs from vetted synthetic fixture")
    return oracle(plan)
def check_receipt(receipt,plan,pin):
    expected=validate(plan)
    need(canonical(receipt)==canonical({"plan_sha256":digest(plan),"node_reference":pin,"result_sha256":digest(expected),"verified_output":expected,"runtime_llm_calls":0}),"receipt mismatch")
    return expected
def store_path(sd,plan):return sd/("task-"+digest(plan)+".json")
def load_receipt(sd,plan,pin):
    p=store_path(sd,plan);need(p.is_file() and not p.is_symlink(),"missing receipt")
    state=json.loads(p.read_bytes());need(set(state)=={"receipt","receipt_sha256"} and state["receipt_sha256"]==digest(state["receipt"]),"receipt seal mismatch")
    expected=check_receipt(state["receipt"],plan,pin)
    return state,expected
def run(sd,cmd,plan):
    expected=validate(plan);n=plan["node_id"]
    with locked(sd):
        pin=inspect(n)
        if cmd=="capture":
            got=cli(["run",n,"--input","-"],canonical(plan["input"]).decode("utf8"))
            need(got["node_id"]==n and got["extra_llm_calls"]==0 and got["result"]["type"]=="object","run receipt invalid")
            need(canonical(got["result"]["value"])==canonical(expected) and got["result_sha256"]==digest(expected),"independent oracle mismatch")
            need(pin==inspect(n),"source changed")
            r={"plan_sha256":digest(plan),"node_reference":pin,"result_sha256":digest(expected),"verified_output":expected,"runtime_llm_calls":0}
            state={"receipt":r,"receipt_sha256":digest(r)};p=store_path(sd,plan)
            if p.exists():need(load_receipt(sd,plan,pin)[0]==state,"existing receipt mismatch")
            else:
                tmp=p.with_suffix(".tmp")
                with tmp.open("xb") as f:f.write(canonical(state));f.flush();os.fsync(f.fileno())
                os.replace(tmp,p)
            led=cli(["universe.auto_capture.v1","record","--stdin","--ledger",str(regular_ledger(sd/"tasks-ledger.json"))],canonical({"title":"Verified synthetic task","domain":"synthetic","slug":n.replace(".","-"),"source_sha256":state["receipt_sha256"]}).decode())
            need(led.get("ok") is True,"T14 rejected")
            return {"status":"CAPTURED","receipt_sha256":state["receipt_sha256"],"result_sha256":r["result_sha256"],"reference":pin,"t14_ledger_sha256":led["ledger_sha256"],"runtime_llm_calls":0}
        state,expected=load_receipt(sd,plan,pin)
        led=cli(["universe.auto_capture.v1","status","--ledger",str(regular_ledger(sd/"tasks-ledger.json"))])
        rows=json.loads(regular_ledger(sd/"tasks-ledger.json").read_bytes())
        need(led.get("ok") is True and state["receipt_sha256"] in {r["source_sha256"] for r in rows.values()},"missing ledger evidence")
        pf=cli(["preflight","--workflow",canonical({"signature":n,"completed_runs":1,"locale":"en"}).decode()])
        need(pf["route"]=="VERIFIED_REUSE" and pf["node_id"]==n and pf["extra_llm_calls"]==0,"preflight rejected")
        need(pin==inspect(n),"source changed during reuse")
        return {"status":"VERIFIED_REUSE","receipt_sha256":state["receipt_sha256"],"result_sha256":digest(expected),"reference":pin,"runtime_llm_calls":0}
def main():
    p=argparse.ArgumentParser();p.add_argument("--state-dir",required=True);p.add_argument("cmd",choices=["capture","reuse"]);a=p.parse_args()
    try:
        sd=Path(a.state_dir);need(sd.is_dir() and not sd.is_symlink() and not getattr(sd,"is_junction",lambda:False)(),"state directory invalid")
        raw=sys.stdin.read(65537);need(len(raw)<=65536,"input too large")
        v=run(sd.resolve(),a.cmd,json.loads(raw))
        print(json.dumps(v,ensure_ascii=True));return 0
    except Hold as e:
        print(json.dumps({"status":"HOLD","reason":str(e),"retry_safe":False}));return 1
    except (Fail,ValueError,TypeError,KeyError,OSError) as e:
        print(json.dumps({"status":"REJECT","reason":str(e)[:100]}));return 1
if __name__=="__main__":sys.exit(main())
