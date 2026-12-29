"""Public-safe synthetic CLI parity checks. No real profile, account or external data."""
from pathlib import Path
import copy,hashlib,json,os,subprocess,sys
ROOT=Path(__file__).resolve().parents[2]
NODE="promo.idea_capture.v1"
fixture=json.loads((ROOT/"fixtures/promo_idea_capture/synthetic.json").read_text(encoding="utf-8"))
checks=0;calls=0
def run(v,expected=0):
 global calls,checks
 rows=[]
 for cmd in ([sys.executable,"nol.py"],["node","nol.mjs"]):
  x=subprocess.run([*cmd,"run",NODE,"--input","-"],input=json.dumps(v,ensure_ascii=False),cwd=ROOT,capture_output=True,text=True,encoding="utf-8",timeout=10);calls+=1
  assert x.returncode==expected,(cmd,x.stdout,x.stderr)
  rows.append(json.loads(x.stdout))
 if expected==0:
  a,b=rows
  assert a["result"]==b["result"] and a["result_sha256"]==b["result_sha256"] and a["extra_llm_calls"]==b["extra_llm_calls"]==0
  val=a["result"]["value"]
  assert val["written"] is False and val["published"] is False and val["external_actions"]==0
  assert a["result_sha256"]==hashlib.sha256(json.dumps(val,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
 else:assert all("error" in row for row in rows)
 checks+=1;return rows[0]
a=run(fixture);v=a["result"]["value"];assert v["status"]=="updated" and v["version"]==1 and len(v["artifacts"]["promo_pack"]["ideas"])==1 and len(v["change_log"])==1
assert all(x["changed"] for x in v["change_manifest"])
assert v["artifacts"]["brand_voice_md"].startswith(fixture["artifacts"]["brand_voice_md"])
assert run(fixture)["result_sha256"]==a["result_sha256"]
next_input={**fixture,"artifacts":v["artifacts"],"change_log":v["change_log"]}
r=run(next_input)["result"]["value"];assert r["status"]=="unchanged" and r["version"]==1 and all(not x["changed"] for x in r["change_manifest"])
second={**next_input,"idea":{"ko":"두 번째 예시.","en":"Second example."}}
r=run(second)["result"]["value"];assert r["version"]==2 and len(r["artifacts"]["promo_pack"]["ideas"])==2 and len(r["change_log"])==2
partial=copy.deepcopy(next_input);partial["artifacts"]["readme_md"]="# Original"
r=run(partial)["result"]["value"];assert r["version"]==2 and len(r["artifacts"]["promo_pack"]["ideas"])==1 and r["change_log"][-1]["changed"]==["readme_md","promo_pack"]
preexisting=copy.deepcopy(fixture);preexisting["artifacts"]["readme_md"]+="예시 문장.\n"
r=run(preexisting)["result"]["value"];assert r["artifacts"]["readme_md"].count("예시 문장.")==1
for patch in ({"approved":False},{"approved":1},{"approved":None},{"path":"../../bad"},{"idea":{"ko":"예시","en":"https://example.test"}},{"idea":{"ko":"예시","en":"<script>foo</script>"}},{"idea":{"ko":"예시","en":"token: abc"}},{"idea":{"ko":"예시","en":"C:\\folder"}},{"idea":{"ko":"예시","en":"x\u2028y"}}):
 run({**fixture,**patch},1)
for mutate in ("fake_id","history_mismatch","extra_artifact","draft_too_large"):
 x=copy.deepcopy(next_input)
 if mutate=="fake_id":x["artifacts"]["promo_pack"]["ideas"][0]["id"]="idea-fake"
 elif mutate=="history_mismatch":x["change_log"]=[]
 elif mutate=="extra_artifact":x["artifacts"]["output_path"]="bad"
 else:x["artifacts"]["profile_draft_md"]="a"*32768
 run(x,1)
print(json.dumps({"status":"PASS","checks":checks,"cli_calls":calls,"result_sha256":a["result_sha256"],"idea_id":v["idea_id"],"replay_and_dedup":True,"runtime_extra_llm_calls":0,"external_actions":0},ensure_ascii=False,indent=2))
