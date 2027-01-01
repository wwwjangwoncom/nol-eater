import json
from pathlib import Path
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[1]
RUNNER='''
import json,runpy,sys
attempts=[]
def audit(event,args):
    if event.startswith("socket.") or event=="subprocess.Popen":
        attempts.append(event)
        raise RuntimeError("Network or subprocess forbidden in design audit")
sys.addaudithook(audit)
sys.argv=sys.argv[1:]
try:
    runpy.run_path(sys.argv[0],run_name="__main__")
finally:
    print(json.dumps({"blocked_external_attempts":len(attempts)}),file=sys.stderr)
'''
def main():
    rows=[]
    for p in sorted((ROOT/"fixtures/design_systems").glob("*.json")):
        command=[sys.executable,"-B","-c",RUNNER,str(ROOT/"nol.py"),"run","design."+p.stem+".v1","--input",p.read_text(encoding="utf-8")]
        r=subprocess.run(command,cwd=ROOT,capture_output=True,encoding="utf-8")
        v=json.loads(r.stdout)
        audit=json.loads(r.stderr.strip().splitlines()[-1])
        assert r.returncode==0 and v["extra_llm_calls"]==0 and audit["blocked_external_attempts"]==0
        rows.append({"node":p.stem,"exit":r.returncode,"result_sha256":v["result_sha256"],"extra_llm_calls":v["extra_llm_calls"],"network_or_subprocess_attempts":audit["blocked_external_attempts"]})
    assert len(rows)==7
    (ROOT/"reports/design-dogfood/offline_cli_receipts.json").write_text(json.dumps({"status":"PASS","rows":rows},indent=2),encoding="utf-8")
    print(json.dumps({"status":"PASS","nodes":len(rows),"network_or_subprocess_attempts":0,"extra_llm_calls":0}))
if __name__=="__main__": main()
