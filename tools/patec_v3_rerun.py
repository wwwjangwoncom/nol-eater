"""Fixed-N Case0 replay. No external I/O or historical report mutation."""
import argparse, ast, csv, hashlib, json, math, os, pathlib, platform, re, subprocess, sys, time
ROOT=pathlib.Path(__file__).resolve().parents[1]
OUT=ROOT/"reports"/"v3-master-upgrade"
N=1000
FIXTURE="172d82114a9623e3a09ba9e298c83ba85354ec70c28fad9aa70beecfce60d570"
GOLD="ede1a70e7d35a30b5665225cf6bf860687f70a566ee65dd9c0e99884be536726"
def canonical(obj): return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()
def digest(b): return hashlib.sha256(b).hexdigest()
def sha(obj): return digest(canonical(obj))
def read_pinned(name,pin):
    b=(ROOT/"fixtures"/name).read_bytes()
    if digest(b)!=pin: raise ValueError("fixture SHA mismatch: "+name)
    return [json.loads(x) for x in b.splitlines()]
def align(rows,gold):
    ids=[r["id"] for r in rows]
    if len(ids)!=N or len(set(ids))!=N or ids!=[g["id"] for g in gold]: raise ValueError("N/ID/order mismatch")
def baseline():
    # Evaluate only the historical baseline definitions, never its report-creating module globals.
    path=ROOT/"tools/patec_bench.py"
    tree=ast.parse(path.read_text(encoding="utf-8-sig"))
    chosen=[n for n in tree.body if (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in {"pattern","types","schemas"} for t in n.targets)) or (isinstance(n,ast.FunctionDef) and n.name=="baseline")]
    if len(chosen)!=4: raise ValueError("historic source contract changed")
    scope={"re":re}
    exec(compile(ast.Module(body=chosen,type_ignores=[]),str(path),"exec"),scope)
    return scope["baseline"]
def nearest_rank_percentile(sorted_values,percentile):
    # Actual Gemini Carbon Low generated nearest-rank routine, stricter caller validation.
    if not 0 < percentile <= 100: raise ValueError('percentile out of range')
    n=len(sorted_values)
    rank=math.ceil((percentile / 100.0) * n)
    return sorted_values[max(0,min(n-1,rank-1))]

def summary_ns(values,ids,expected_ids):
    if len(values)!=len(expected_ids) or ids!=expected_ids or len(set(ids))!=len(ids): raise ValueError("N/IDs differ")
    if not values or any(not isinstance(v,int) or isinstance(v,bool) or v<0 for v in values): raise ValueError("invalid samples")
    v=sorted(values)
    return {k: x/1e6 for k,x in {"min_ms":v[0],"max_ms":v[-1],"spread_ms":v[-1]-v[0],**{f"p{q}_ms":nearest_rank_percentile(v,q) for q in (50,95,99)}}.items()}
def execute(rounds):
    sys.path.insert(0,str(ROOT))
    import nol
    rows=read_pinned("patec_1000.jsonl",FIXTURE); gold=read_pinned("gold.jsonl",GOLD); align(rows,gold)
    t=time.perf_counter_ns(); registry=nol.automation_registry(); load_ns=time.perf_counter_ns()-t
    node="p_bench.patec_3way.v1"; mod,pin=registry[node]
    base=baseline()
    modes={"case0_B_label":lambda x:base(x["task"],x["text"]),"case0_C_locked_label":lambda x:mod.run(node,x)["label"]}
    def receipt(f,x):
        label=f(x);return label,sha(x),sha({"label":label})
    for k,f in list(modes.items()): modes[k.replace("_label","_receipt")]=lambda x,f=f:receipt(f,x)
    keys=list(modes); logs=[]; summaries=[]
    expected_ids=[r["id"] for r in rows]
    expected=[g["label"] for g in gold]
    # No warm caches by result; same input in each arm; startup integrity check measured separately.
    for cycle in range(rounds):
        order=keys[cycle%len(keys):]+keys[:cycle%len(keys)]
        for key in order:
            times=[]; result=[]; wall=time.perf_counter_ns()
            for row in rows:
                x={"task":row["task"],"text":row["text"]}; t=time.perf_counter_ns(); got=modes[key](x); ns=time.perf_counter_ns()-t
                label=got[0] if isinstance(got,tuple) else got
                hs=(got[1],got[2]) if isinstance(got,tuple) else (sha(x),sha({"label":label}))
                times.append(ns);result.append(label)
                logs.append({"round":cycle+1,"arm":key,"id":row["id"],"label":label,"latency_ns":ns,"input_sha256":hs[0],"result_sha256":hs[1]})
            wall_ns=time.perf_counter_ns()-wall
            sm=summary_ns(times,expected_ids,expected_ids)
            count=sum(a!=b for a,b in zip(result,expected))
            summaries.append({"arm":key,"round":cycle+1,"n":N,**sm,"wall_ms":wall_ns/1e6,"mismatches":count,"silent_corruption":sum(a!="HOLD" and a!=b for a,b in zip(result,expected)),"result_vector_sha256":digest(b"".join(canonical({"label":x})+b"\n" for x in result))})
    report={"seed":20261229,"fixture_sha256":FIXTURE,"gold_sha256":GOLD,"node_pin":pin,"baseline_source_sha256":digest((ROOT/"tools/patec_bench.py").read_bytes()),"locked_source_sha256":digest((ROOT/"src/cli/patec_3way.py").read_bytes()),"machine":{"system":platform.system(),"release":platform.release(),"machine_arch":platform.machine(),"processor":platform.processor(),"logical_cores":os.cpu_count(),"python":platform.python_version()},"git_head":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),"rounds":rounds,"registry_load_ms":load_ns/1e6,"v1":"HOLD: no comparable historical Case0 implementation","v2":"HOLD: Case0 only exists after public v2 release; no comparable v2 snapshot","arms":summaries,"scope":"CPU label-only and same canonical receipt per row, no external model. Wall includes evidence building outside timer. Native measured separately using its own same-host harness."}
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/"benchmark_fixed_n.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    (OUT/"benchmark_fixed_n_raw.jsonl").write_bytes(b"".join(canonical(r)+b"\n" for r in logs))
    with (OUT/"benchmark_fixed_n.csv").open("w",newline="",encoding="utf8") as f:
        w=csv.DictWriter(f,fieldnames=list(summaries[0]));w.writeheader();w.writerows(summaries)
    lines=["# Fixed denominator rerun (Case0)", "", "Synthetic seed 20261229; N=1000 per arm per round; 850 normal + 150 drift. Timings are ms, nearest-rank. Historical v1/v2 comparable Case0 code: HOLD — not present. The arms below are not v1/v2 versions.", "", "| Arm | Round | N | p50 | p95 | p99 | spread | mismatches |","|---|---:|---:|---:|---:|---:|---:|---:|"]
    for x in summaries: lines.append(f"| {x['arm']} | {x['round']} | {x['n']} | {x['p50_ms']:.6f} | {x['p95_ms']:.6f} | {x['p99_ms']:.6f} | {x['spread_ms']:.6f} | {x['mismatches']} |")
    lines.extend(["","Reproduce: `python -B tools/patec_v3_rerun.py --rounds 3`", "", "Raw CSV/JSON/JSONL in reports/v3-master-upgrade. Times vary; SHA result vectors must match. Machine, source hashes and registry load time in JSON. No native claim here; compare native separately only under matched methodology."])
    (ROOT/"BENCHMARK_RERUN_FIXED_N.md").write_text("\n".join(lines)+"\n",encoding="utf8")
    print(json.dumps({"rounds":rounds,"n":N,"mismatches":sum(x["mismatches"] for x in summaries),"vectors":sorted({x["result_vector_sha256"] for x in summaries}),"registry_ms":load_ns/1e6}))
    return int(any(x["mismatches"] for x in summaries) or len({x["result_vector_sha256"] for x in summaries})!=1)
def selftest():
    r=summary_ns([1,2,3,4],["a","b","c","d"],["a","b","c","d"])
    assert r["p50_ms"]==2e-6 and r["p99_ms"]==4e-6
    for v,ids,ex in [([1],["x"],["x","y"]),([1,2],["x","x"],["x","x"]),([1,2],["y","x"],["x","y"])]:
        try: summary_ns(v,ids,ex)
        except ValueError: pass
        else: raise AssertionError("bad corpus accepted")
    rows=read_pinned("patec_1000.jsonl",FIXTURE);gold=read_pinned("gold.jsonl",GOLD);align(rows,gold)
    print("PASS fixed-N, order, duplicate and digest gates")
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--rounds",type=int,default=3);ap.add_argument("--self-test",action="store_true");a=ap.parse_args()
    if a.self_test:selftest()
    else:
        if not 1<=a.rounds<=20:ap.error("rounds must be 1..20")
        raise SystemExit(execute(a.rounds))

