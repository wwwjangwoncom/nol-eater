"""Run existing independent promo regression cases against actual compiled C++ as well."""
import contextlib,io,json,os,runpy,subprocess,sys
from pathlib import Path
root=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else Path(__file__).resolve().parent
sys.path.insert(0,str(root/"src/tests"))
from native_test_support import json_input,pinned_cpp_binary
binary=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else pinned_cpp_binary(root)
real=subprocess.run;count=0;pos=0;neg=0;hashes=[];mismatch=[]
def compare(args,*a,**kw):
 global count,pos,neg
 p=real(args,*a,**kw)
 if not isinstance(args,list) or len(args)<6 or args[2]!="run" or args[3]!="promo.idea_capture.v1" or args[1]!="nol.py":return p
 d=json_input(args,kw)
 q=real([str(binary),"promo.idea_capture.v1"],input=d,capture_output=True,text=True,encoding="utf-8",timeout=20,env={**os.environ,"PATH":""})
 oracle=json.loads(p.stdout);native=json.loads(q.stdout)
 ok=p.returncode==q.returncode
 if p.returncode==0:
  pos+=1;ok=ok and oracle["result"]==native["result"] and oracle["result_sha256"]==native["result_sha256"] and native["backend"]=="cpp-automation" and native["extra_llm_calls"]==0
  if ok:hashes.append(native["result_sha256"])
 else:neg+=1;ok=ok and "error" in native
 count+=1
 if not ok:mismatch.append({"case":count,"oracle_exit":p.returncode,"native_exit":q.returncode})
 return p
subprocess.run=compare;sys.argv=[sys.argv[0]]
with contextlib.redirect_stdout(io.StringIO()):runpy.run_path(str(root/"src/tests/test_promo_idea_capture.py"),run_name="__main__")
assert not mismatch and count>=19,(count,mismatch)
print(json.dumps({"status":"PASS","native_calls":count,"positive":pos,"negative":neg,"fixture_hash":hashes[0],"mismatches":mismatch,"runtime_extra_llm_calls":0,"external_actions":0},indent=2))
