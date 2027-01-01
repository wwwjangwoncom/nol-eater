"""Actual executable 100K DAG, independent SHA oracle and affected-only replays."""
import argparse, hashlib, json, math, os, pathlib, statistics, sys, tempfile, time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from v3.engine import Graph
import psutil
N=100000
WIDTH=10
def frame(v,inputs):
    v=v.encode()
    prefix=b"NOL-EVAL-SHA-FRAME-V1:"+str(len(v)).encode()+b":"+v+str(len(inputs)).encode()+b":"
    return hashlib.sha256(prefix+b"".join(str(len(x.encode())).encode()+b":"+x.encode() for x in inputs)).hexdigest()
def doc():
    return {"hash_version":"framed-v1","nodes":[dict(id=f"n{i:06}",op="sha",value=f"v{i}",deps=[] if i%WIDTH==0 else [f"n{i-1:06}"]) for i in range(N)]}
def oracle(change=None):
    result={}
    for i in range(N):
        k=f"n{i:06}"
        result[k]=frame("changed" if change==i else f"v{i}",[] if i%WIDTH==0 else [result[f"n{i-1:06}"]])
    return result
def digest(values):
    return hashlib.sha256(json.dumps(values,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def stat(x):
    return {"p50_ms":statistics.median(x),"p95_ms":sorted(x)[math.ceil(len(x)*.95)-1],"samples_ms":x}
def require(condition, message):
    if not condition: raise RuntimeError(message)
def main():
    p=argparse.ArgumentParser();p.add_argument("--rounds",type=int,default=5);p.add_argument("--output",type=pathlib.Path,required=True);a=p.parse_args()
    require(1<=a.rounds<=30,"round bounds")
    if a.output.exists(): raise FileExistsError(a.output)
    os.environ["NOL_BACKEND"]="python"
    pre=oracle();post=oracle(10)
    affected={f"n{i:06}" for i in range(10,20)}
    cold=[];warm=[];replay=[];rss=[];proof=[]
    with tempfile.TemporaryDirectory() as d:
        for _ in range(a.rounds):
            t=time.perf_counter_ns();g=Graph(doc(),pathlib.Path(d));done=g.execute();cold.append((time.perf_counter_ns()-t)/1e6)
            require(len(done)==N and len(set(done))==N and dict(g.values)==pre,"full oracle mismatch")
            rss.append(psutil.Process().memory_info().rss)
            t=time.perf_counter_ns();noop=g.execute([]);warm.append((time.perf_counter_ns()-t)/1e6);require(noop==[],"noop executed nodes")
            g.nodes["n000010"]["value"]="changed"
            t=time.perf_counter_ns();done=g.execute(["n000010"]);replay.append((time.perf_counter_ns()-t)/1e6)
            require(set(done)==affected and len(done)==len(affected) and dict(g.values)==post,"incremental oracle mismatch")
            proof.append({"cold_executed":N,"noop_executed":len(noop),"dirty_executed":len(done),"unaffected_reused":N-len(done),"before_sha256":digest(pre),"after_sha256":digest(g.values)})
            del g
    r={"status":"PASS","nodes":N,"edges":N-N//WIDTH,"backend":"v3.engine.Graph/python","rounds":a.rounds,"cold":stat(cold),"warm_noop":stat(warm),"warm_affected":stat(replay),"rss_sample_after_cold_bytes":max(rss),"rss_samples_bytes":rss,"memory_scope":"RSS samples after full execution; not process peak","proof":proof,"llm_calls":0}
    a.output.write_text(json.dumps(r,indent=2)+"\n",encoding="utf8");print(json.dumps(r))
if __name__=="__main__":main()
