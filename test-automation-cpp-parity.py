"""Compare separately compiled C++ stdin JSON executor to existing independent Python tests."""
import collections,contextlib,io,json,os,runpy,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/"src/tests"))
from native_test_support import json_input,pinned_cpp_binary
binary=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else pinned_cpp_binary(root)
real=subprocess.run
nodes={"notion.poll_diff.v1","radar.metrics_diff.v1","mail.triage_filter.v1","slack.thread_diff.v1",*(p.stem for p in (root/"fixtures/automation_secondary").glob("*.json"))}
counts={n:collections.Counter() for n in nodes}
failures=[]
def wrap(args,*a,**kw):
 p=real(args,*a,**kw)
 if not isinstance(args,list) or len(args)<6 or args[2]!="run" or args[3] not in nodes:return p
 node=args[3];payload=json_input(args,kw)
 q=real([str(binary),node],input=payload,capture_output=True,text=True,encoding="utf-8",timeout=15,env={**os.environ,"PATH":""})
 try:
  py=json.loads(p.stdout); cpp=json.loads(q.stdout)
  ok=p.returncode==q.returncode and (p.returncode!=0 or (py["result"]==cpp["result"] and py["result_sha256"]==cpp["result_sha256"] and cpp["backend"]=="cpp-automation" and cpp["extra_llm_calls"]==0))
 except Exception: ok=False
 counts[node]["positive" if p.returncode==0 else "negative"]+=1
 counts[node]["matched" if ok else "mismatch"]+=1
 if not ok: failures.append({"node":node,"input":json.loads(payload),"python":p.stdout,"cpp":q.stdout,"cpp_exit":q.returncode})
 return p
subprocess.run=wrap
sys.argv=[sys.argv[0]]
original=[]
for script in ["test-automation-priority.py","test-automation-calendar-lead.py","src/tests/test_automation_secondary.py","src/tests/test_t10_cli_all.py"]:
 try:
  with contextlib.redirect_stdout(io.StringIO()):runpy.run_path(str(root/script),run_name="__main__")
  original.append([script,0])
 except SystemExit as e:original.append([script,e.code])
 except Exception as e:original.append([script,repr(e)])
print(json.dumps({"status":"PASS" if not failures and all(x[1]==0 for x in original) else "FAIL","counts":counts,"oracle_test_exit":original,"mismatches":failures},ensure_ascii=False,indent=2))
sys.exit(0 if not failures and all(x[1]==0 for x in original) else 1)
