"""Fixed independent caller-side gate verification, not a downloader or model runner.
Each language slot invokes its real registered runtime; missing built native adapters
are HOLD, not a successful verification. Tests use synthetic fixtures only.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json,subprocess,sys,time,threading,os
ROOT=Path(__file__).resolve().parents[2]
PRI={"notion.poll_diff.v1":"notion","mail.triage_filter.v1":"mail","slack.thread_diff.v1":"slack","radar.metrics_diff.v1":"radar"}
FIX={k:ROOT/"fixtures/automation_priority"/(v+".json") for k,v in PRI.items()}
FIX.update({p.stem:p for p in (ROOT/"fixtures/automation_secondary").glob("*.json")})
FIX["notion.chat_room.v1"]=ROOT/"fixtures/notion_chat_room/poll.json"
FIX["promo.idea_capture.v1"]=ROOT/"fixtures/promo_idea_capture/synthetic.json"
assert len(FIX)==13
LANGS=("python","javascript","rust","cpp")
origin=time.monotonic_ns()
barrier=threading.Barrier(4)
def now():return round((time.monotonic_ns()-origin)/1e6,3)
def call(lang,id,input):
    cmd=([sys.executable,str(ROOT/"nol.py")] if lang!="javascript" else ["node",str(ROOT/"nol.mjs")])+["run",id,"--input","-"]
    if lang in ("rust","cpp"):cmd+=["--backend",lang]
    t0=now()
    try:
        p=subprocess.run(cmd,input=input,capture_output=True,text=True,encoding="utf-8",cwd=ROOT,timeout=30,shell=False)
        return {"exit":p.returncode,"data":json.loads(p.stdout),"start_ms":t0,"end_ms":now()}
    except (OSError,subprocess.TimeoutExpired,ValueError):
        return {"exit":None,"data":{"error":{"code":"PROCESS_UNAVAILABLE"}},"start_ms":t0,"end_ms":now()}
def slot(lang):
    barrier.wait(timeout=10)
    rows={id:call(lang,id,p.read_text(encoding="utf-8")) for id,p in sorted(FIX.items())}
    return lang,rows
with ThreadPoolExecutor(max_workers=4) as pool:
    result=dict(x.result() for x in [pool.submit(slot,l) for l in LANGS])
python=result["python"];summary={};intervals=[]
for lang in LANGS:
    matches=[];holds=[];failures=[]
    for id,row in result[lang].items():
        intervals.extend([(row["start_ms"],1),(row["end_ms"],-1)])
        a,b=python[id],row
        if a["exit"]==0 and b["exit"]==0 and a["data"]["result"]==b["data"]["result"] and a["data"]["result_sha256"]==b["data"]["result_sha256"] and b["data"]["extra_llm_calls"]==0:
            expected={"python":"python-automation","javascript":"javascript-automation","rust":"rust-native-automation","cpp":"cpp-automation"}[lang]
            if b["data"]["backend"]==expected:matches.append({"node_id":id,"result_sha256":b["data"]["result_sha256"],"backend":b["data"]["backend"]})
            else:failures.append({"node_id":id,"reason":"BACKEND_MISMATCH"})
        else:
            code=b["data"].get("error",{}).get("code")
            (holds if code in ("UNSUPPORTED","PROCESS_UNAVAILABLE") else failures).append({"node_id":id,"reason":code or "PARITY_MISMATCH"})
    summary[lang]={"matched":len(matches),"held":len(holds),"failed":len(failures),"matches":matches,"holds":holds,"failures":failures}
active=peak=0
for _,d in sorted(intervals,key=lambda x:(x[0],x[1])):
    active+=d;peak=max(active,peak)
complete=all(x["matched"]==13 and not x["failed"] for x in summary.values())
print(json.dumps({"status":"PASS" if complete else "HOLD_INCOMPLETE_BACKEND_OR_PARITY","nodes_per_language":13,"languages":summary,"peak_concurrent_subprocesses":peak,"runtime_extra_llm_calls":0,"elapsed_ms":now(),"scope":"fixed synthetic fixture tests, not production service calls"},ensure_ascii=False,indent=2))
sys.exit(0 if complete else 1)
