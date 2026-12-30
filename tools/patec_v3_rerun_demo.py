"""One command: run the installed deterministic CLI and print its real receipt."""
import argparse,json,pathlib,subprocess,sys,time
ROOT=pathlib.Path(__file__).resolve().parents[1]
def demo():
    command=[sys.executable,"-B",str(ROOT/"nol.py"),"run","demo.add_one.v1","--input",json.dumps({"version":"1.0.0","value":41},separators=(",",":"))]
    start=time.perf_counter_ns()
    p=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,encoding="utf-8",timeout=15)
    elapsed=(time.perf_counter_ns()-start)/1e6
    if p.returncode:raise SystemExit(p.stderr or p.stdout)
    data=json.loads(p.stdout)
    if data["result"]["value"]!=42 or data["result_sha256"]!="73475cb40a568e8da8a045ced110137e159f890ac4da883b6b17dc651b3a8049" or data["extra_llm_calls"]!=0:raise SystemExit("Demo receipt mismatch")
    print(p.stdout.strip())
    print(f"Process wall: {elapsed:.3f} ms (actual local CLI)")
    return p.stdout.strip(),elapsed
if __name__=="__main__":demo()

