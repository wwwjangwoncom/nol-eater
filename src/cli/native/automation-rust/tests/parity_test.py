"""Test harness only; Rust executable performs all runtime logic itself."""
import json,sys,subprocess,collections,os
from pathlib import Path
exe=Path(sys.argv[1]).resolve()
rows=json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
results=[]
for r in rows:
    p=subprocess.run([str(exe),r["node"]],input=r.get("raw_input",json.dumps(r["input"],ensure_ascii=False)),encoding="utf-8",capture_output=True,timeout=10)
    try: actual=json.loads(p.stdout)
    except ValueError:actual={"parse_error":p.stdout[:1000],"stderr":p.stderr[:1000]}
    ok=(p.returncode==r["expected_exit"] and (r["expected_result"] is None or (actual.get("result")==r["expected_result"] and actual.get("result_sha256")==r["expected_sha256"] and actual.get("backend")=="rust-native-automation" and actual.get("extra_llm_calls")==0)))
    a={"node":r["node"],"scenario":r["scenario"],"ok":ok,"expected_exit":r["expected_exit"],"actual_exit":p.returncode,"expected_sha256":r["expected_sha256"],"actual_sha256":actual.get("result_sha256")}
    if not ok:a.update(expected=r["expected_result"],actual=actual)
    results.append(a)
counts={}
for r in results:
    c=counts.setdefault(r["node"],[0,0]);c[0]+=r["ok"];c[1]+=1
out={"ok":all(x["ok"] for x in results),"nodes":counts,"results":results,"passed":sum(x["ok"] for x in results),"total":len(results)}
print(json.dumps(out,ensure_ascii=False,indent=2))
raise SystemExit(0 if out["ok"] else 1)
