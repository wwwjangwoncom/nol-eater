"""Probe pinned adapter native build and all sanitized registered nodes, no fallback."""
import json,sys
from pathlib import Path
root=Path(__file__).resolve().parent
reference=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else root
sys.path.insert(0,str(root/"src/cli"))
import automation_native_cpp as cpp
import subprocess
priority={"notion.poll_diff.v1":"notion","radar.metrics_diff.v1":"radar","mail.triage_filter.v1":"mail","slack.thread_diff.v1":"slack"}
fixtures={k:reference/"fixtures/automation_priority"/(f+".json") for k,f in priority.items()}
fixtures.update({p.stem:p for p in (reference/"fixtures/automation_secondary").glob("*.json")})
fixtures["notion.chat_room.v1"]=reference/"fixtures/notion_chat_room/poll.json"
fixtures["promo.idea_capture.v1"]=reference/"fixtures/promo_idea_capture/synthetic.json"
fixtures={n:json.loads(f.read_text(encoding="utf-8")) for n,f in fixtures.items()}
sys.path.insert(0,str(reference/"src/tests"))
from test_draft_residue import payload as residue_payload, NODE1, NODE2
fixtures[NODE1]=residue_payload(NODE1,"Ready to ship.")
fixtures[NODE2]=residue_payload(NODE2,"Ready to ship.")
assert set(fixtures)==cpp.SUPPORTED_IDS
results={}
for n,d in fixtures.items():
 r=cpp.run(n,d)
 p=subprocess.run([sys.executable,str(reference/"nol.py"),"run",n,"--input","-"],input=json.dumps(d,ensure_ascii=False),capture_output=True,text=True,encoding="utf-8",timeout=15)
 assert p.returncode==0,p.stdout
 known=json.loads(p.stdout)
 assert r["result"]==known["result"] and r["result_sha256"]==known["result_sha256"]
 assert r["backend"]=="cpp-automation" and r["extra_llm_calls"]==0
 results[n]=r["result_sha256"]
 try:cpp.run(n,[])
 except cpp.CppAutomationError as e:assert e.code=="SCHEMA",(n,e.code)
 else:raise AssertionError(n+" unexpectedly accepted invalid")
quiet=cpp.run("notion.chat_room.v1",json.loads((reference/"fixtures/notion_chat_room/quiet.json").read_text(encoding="utf-8")))
assert quiet["result"]["value"]["quiet"] is True
try:cpp.run("unsupported.v1",{})
except cpp.CppAutomationError as e:assert e.code=="UNSUPPORTED"
else:raise AssertionError("Unexpected native fallback")
print(json.dumps({"status":"PASS","native_nodes":len(results),"normal_cases":len(results),"negative_cases":len(results),"quiet_case":True,"unsupported_case":True,"hashes":results,"extra_llm_calls":0},indent=2))
