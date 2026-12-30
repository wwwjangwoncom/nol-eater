"""Native parity for sanitized Notion room; no real service, data or external post."""
import hashlib,json,subprocess,sys,copy,os
from pathlib import Path
root=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else Path(__file__).resolve().parent
sys.path.insert(0,str(root/"src/tests"))
from native_test_support import pinned_cpp_binary
binary=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else pinned_cpp_binary(root)
sys.path.insert(0,str(root/"src/cli"))
import notion_chat_room as ref
cases={p.stem:json.loads(p.read_text(encoding="utf-8")) for p in (root/"fixtures/notion_chat_room").glob("*.json")}
count=0
def hash_(v):return hashlib.sha256(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def run(name,d,valid=True):
 global count
 p=subprocess.run([str(binary),ref.NODE],input=json.dumps(d,ensure_ascii=False),capture_output=True,text=True,encoding="utf-8",timeout=15,env={**os.environ,"PATH":""})
 c=json.loads(p.stdout);count+=1
 try:r=ref.run(ref.NODE,d)
 except (TypeError,ValueError,OverflowError):
  assert not valid and p.returncode==2,c;return None
 assert valid and p.returncode==(1 if r["op"]=="poll" and r["quiet"] else 0),c
 assert c["result"]["value"]==r and c["result_sha256"]==hash_(r) and c["backend"]=="cpp-automation" and c["extra_llm_calls"]==0,c
 return c["result_sha256"]
hashes={k:run(k,v) for k,v in cases.items()}
for k,v in cases.items():assert run(k,v)==hashes[k]
d=copy.deepcopy(cases["post"]);d["seen_hashes"]=[ref.run(ref.NODE,d)["dedup_sha256"]];run("dedup",d)
d=copy.deepcopy(cases["post"]);d["entry"]["detail"]="한"*1001;run("unicode-chunks",d)
for bad in ("2026-12-28T12:00:00","2026-02-30T12:00:00Z","2026-12-28T12:00:00+14:01"):
 d=copy.deepcopy(cases["post"]);d["entry"]["timestamp"]=bad;run("invalid-clock",d,False)
d=copy.deepcopy(cases["post"]);d["entry"]["speaker"]="unknown";run("invalid-speaker",d,False)
d=copy.deepcopy(cases["poll"]);d["rows"].append(d["rows"][0]);run("duplicate-row",d,False)
d=copy.deepcopy(cases["post"]);d["entry"]["link"]="https://a:b@example.test";run("link-credentials",d,False)
print(json.dumps({"status":"PASS","native_calls":count,"fixture_hashes":hashes,"quiet_exit":1,"invalid_exit":2,"external_actions":0},indent=2))
