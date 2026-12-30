
"""Reproduce same-work local V3.1/V3.2 batch measurements; no prior report overwrite."""
import argparse, hashlib, importlib.util, json, math, pathlib, platform, statistics, subprocess, sys, time
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import nol
NODE="p_bench.patec_3way.v1"
BASE="efe37be186e6010648e173c7a1cedf0db937c4aa"
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def stats(values):
    v=sorted(values)
    return {"p50_ms":statistics.median(v),"p95_ms":v[math.ceil(.95*len(v))-1],"p99_ms":v[math.ceil(.99*len(v))-1],
            "spread_ms":v[-1]-v[0],"min_ms":v[0],"max_ms":v[-1]}
def verify(rows,expected):
    assert len(rows)==len(expected)
    out=hashlib.sha256()
    for row,label in zip(rows,expected):
        raw=canonical({"label":label})
        assert row["result"]["value"]=={"label":label} and row["result_sha256"]==sha(raw)
        out.update(raw+b"\n")
    return out.hexdigest()
def load_old(base):
    base=base.resolve()
    head=subprocess.check_output(["git","rev-parse","HEAD"],cwd=base,text=True).strip()
    if head!=BASE:raise ValueError("baseline checkout must be exact documented V3.1 final commit")
    spec=importlib.util.spec_from_file_location("nol_v31_bench",base/"nol.py");mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
def bench(base,rounds,out):
    fixture=ROOT/"fixtures/patec_1000.jsonl";gold=ROOT/"fixtures/gold.jsonl"
    assert sha(fixture.read_bytes())=="172d82114a9623e3a09ba9e298c83ba85354ec70c28fad9aa70beecfce60d570"
    assert sha(gold.read_bytes())=="ede1a70e7d35a30b5665225cf6bf860687f70a566ee65dd9c0e99884be536726"
    cases=[json.loads(x) for x in fixture.read_text(encoding="utf8").splitlines()]
    gs=[json.loads(x) for x in gold.read_text(encoding="utf8").splitlines()]
    assert len(cases)==len(gs)==1000 and [x["id"] for x in cases]==[x["id"] for x in gs]
    items=[{"task":x["task"],"text":x["text"]} for x in cases]
    yy=[g["label"] for g in gs]
    old=load_old(base)
    old_entry=old.automation_registry()[NODE]
    # explicit warmup: not counted; cold CLI measured independently below.
    old.run_patec_native(NODE,items[0],old_entry,"rust")
    nol.run_patec_batch(NODE,items[:1],"rust")
    def old_native():
        # include one registry initialization then actual public native dispatch for every item.
        entry=old.automation_registry()[NODE];rows=[];lat=[]
        for item in items:
            t=time.perf_counter_ns();rows.append(old.run_patec_native(NODE,item,entry,"rust"));lat.append((time.perf_counter_ns()-t)/1e6)
        return rows,None,{"row_dispatch":stats(lat)}
    def old_python_result_hash():
        # Optimized Python baseline: matched result hashing, but no pin-audit per-row.
        ref=old_entry[0];rows=[];lat=[]
        for item in items:
            t=time.perf_counter_ns();v=ref.run(NODE,item);rows.append({"result":{"value":v},"result_sha256":sha(canonical(v))});lat.append((time.perf_counter_ns()-t)/1e6)
        return rows,None,{"row_dispatch":stats(lat)}
    def new_batch(backend):
        r=nol.run_patec_batch(NODE,items,backend)
        assert r["backend"]==("rust-ffi" if backend=="rust" else "python-automation")
        return r["rows"],r["result_sha256"],{"batch_receipt":r["native_receipt"]}
    methods={"v31_python_result_hash_no_batch_pin_gate":old_python_result_hash,
             "v31_native_per_row_plus_registry":old_native,
             "v32_python_verified_batch":lambda:new_batch("python"),
             "v32_rust_verified_batch":lambda:new_batch("rust")}
    result=[]
    for rep in range(rounds):
        for name in (list(methods) if rep%2==0 else list(reversed(methods))):
            t=time.perf_counter_ns();rows,aggregate,meta=methods[name]()
            # Include identical result verification and aggregate SHA inside wall boundary.
            valid_sha=verify(rows,yy)
            if aggregate is not None: assert aggregate==valid_sha
            ms=(time.perf_counter_ns()-t)/1e6
            result.append({"method":name,"repeat":rep,"n":len(yy),"wall_ms":ms,"amortized_ms_per_record":ms/len(yy),
                           "sha256":valid_sha,"silent_corruption":0,**meta})
    # New fresh actual CLI: equal N=1000 vs N=1000, and separately N=1 old/new cold.
    cold=[]
    for rep in range(rounds):
        for n in (1,1000):
            for backend in ("python","rust"):
                payload=canonical(items[:n]);start=time.perf_counter_ns()
                p=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"run-batch",NODE,"--input","-","--backend",backend],input=payload,capture_output=True,cwd=ROOT,check=True,timeout=90)
                r=json.loads(p.stdout);s=verify(r["rows"],yy[:n]);assert r["result_sha256"]==s
                cold.append({"method":"v32_batch_cli","backend":backend,"repeat":rep,"n":n,"wall_ms":(time.perf_counter_ns()-start)/1e6,"sha256":s,"execution_receipt":r["native_receipt"]})
                if n==1:
                    start=time.perf_counter_ns()
                    p=subprocess.run([sys.executable,"-B",str(base/"nol.py"),"run",NODE,"--input","-","--backend",backend],input=canonical(items[0]),capture_output=True,cwd=base,check=True,timeout=90)
                    r=json.loads(p.stdout);s=verify([r],yy[:1])
                    cold.append({"method":"v31_single_cli","backend":backend,"repeat":rep,"n":1,"wall_ms":(time.perf_counter_ns()-start)/1e6,"sha256":s})
    summary={name:stats([r["wall_ms"] for r in result if r["method"]==name]) for name in methods}
    cold_summary={f"{method}_{backend}_N{n}":stats([r["wall_ms"] for r in cold if (r["method"],r["backend"],r["n"])==(method,backend,n)]) for method,backend,n in {(r["method"],r["backend"],r["n"]) for r in cold}}
    assert len({r["sha256"] for r in result})==1
    doc={"base":BASE,"fixture_seed":20261229,"fixture_sha256":sha(fixture.read_bytes()),"gold_sha256":sha(gold.read_bytes()),
         "n_per_round":len(items),"rounds":rounds,"cpu":platform.processor(),"system":platform.system(),"python":platform.python_version(),
         "warm_full_batch_wall":summary,"cold_cli_full_wall":cold_summary,"raw_warm_rounds":result,"raw_cold_rounds":cold,
         "runtime_llm_calls":0,"silent_corruption":0,
         "limitations":"Synthetic fixed Case0. Batch wall includes snapshot, execution, hashes and independent result validation; repeated V3.1 audit versus one V3.2 batch audit is a changed audit granularity, not a faster native kernel claim. Python baseline lacks batch-wide pin audit. Percentiles are whole-batch wall samples, not per-item latency. Amortized wall/record is not individual latency. Cold N=1 and N=1000 separated; no production claims. Warmup excluded, no extra API."}
    if out.exists():raise FileExistsError("refusing overwrite")
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(doc,indent=2),encoding="utf8")
    print(json.dumps({"warm":summary,"cold":cold_summary,"result_sha256":result[0]["sha256"]},indent=2))
    nol._patec_adapter.close();old._patec_adapter.close()
def single_bench(base,rounds,out):
    fixture=ROOT/"fixtures/patec_1000.jsonl";gold=ROOT/"fixtures/gold.jsonl"
    assert sha(fixture.read_bytes())=="172d82114a9623e3a09ba9e298c83ba85354ec70c28fad9aa70beecfce60d570"
    assert sha(gold.read_bytes())=="ede1a70e7d35a30b5665225cf6bf860687f70a566ee65dd9c0e99884be536726"
    row=json.loads(fixture.read_text(encoding="utf8").splitlines()[0]);g=json.loads(gold.read_text(encoding="utf8").splitlines()[0])
    assert row["id"]==g["id"]
    item={"task":row["task"],"text":row["text"]};expected=[g["label"]];old=load_old(base);base=base.resolve()
    methods={"v31":(old,base),"v32":(nol,ROOT)}
    records=[]
    for _,(mod,_) in methods.items():mod.run(NODE,item,"rust") # warmup excluded
    for rep in range(rounds):
        for name in (list(methods) if rep%2==0 else list(reversed(methods))):
            mod,root=methods[name]
            for backend in ("python","rust"):
                t=time.perf_counter_ns();r=mod.run(NODE,item,backend);v=verify([r],expected);ms=(time.perf_counter_ns()-t)/1e6
                assert r["backend"]==("rust-ffi" if backend=="rust" else "python-automation")
                records.append({"version":name,"backend":backend,"kind":"warm_public_api","repeat":rep,"n":1,"wall_ms":ms,"sha256":v,"result_sha256":r["result_sha256"]})
                t=time.perf_counter_ns();p=subprocess.run([sys.executable,"-B",str(root/"nol.py"),"run",NODE,"--input","-","--backend",backend],input=canonical(item),capture_output=True,cwd=root,check=True,timeout=90)
                r=json.loads(p.stdout);v=verify([r],expected);ms=(time.perf_counter_ns()-t)/1e6
                assert r["backend"]==("rust-ffi" if backend=="rust" else "python-automation")
                records.append({"version":name,"backend":backend,"kind":"cold_cli","repeat":rep,"n":1,"wall_ms":ms,"sha256":v,"result_sha256":r["result_sha256"]})
    summary={f"{ver}_{backend}_{kind}":stats([r["wall_ms"] for r in records if (r["version"],r["backend"],r["kind"])==(ver,backend,kind)])
             for ver,backend,kind in {(r["version"],r["backend"],r["kind"]) for r in records}}
    assert len({r["result_sha256"] for r in records})==1
    doc={"base":BASE,"fixture_seed":20261229,"fixture_sha256":sha(fixture.read_bytes()),"gold_sha256":sha(gold.read_bytes()),
         "sample_id":row["id"],"n_per_round":1,"rounds":rounds,"cpu":platform.processor(),"system":platform.system(),"python":platform.python_version(),
         "summary":summary,"raw":records,"runtime_llm_calls":0,"silent_corruption":0,
         "limitations":"Actual legacy singular public API and CLI, N=1 independent repetitions; same input and SHA validation included in wall; cold process startup included. Not a batch or kernel speed claim."}
    if out.exists():raise FileExistsError("refusing overwrite")
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(doc,indent=2),encoding="utf8")
    print(json.dumps({"summary":summary,"result_sha256":records[0]["result_sha256"]},indent=2))
    nol._patec_adapter.close();old._patec_adapter.close()

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--base",type=pathlib.Path,required=True);p.add_argument("--rounds",type=int,default=5);p.add_argument("--output",type=pathlib.Path,required=True);p.add_argument("--single-only",action="store_true");a=p.parse_args()
    if not 3<=a.rounds<=20:raise ValueError("rounds must be 3..20")
    out=a.output.resolve();baseout=(ROOT/"reports/v32-native").resolve()
    if not out.is_relative_to(baseout) or out.suffix!=".json":raise ValueError("output must be new V3.2 native report")
    (single_bench if a.single_only else bench)(a.base,a.rounds,out)

