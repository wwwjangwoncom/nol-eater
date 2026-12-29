"""Comparable release-tag arithmetic benchmark, not Case0 or a full-product benchmark."""
import argparse,csv,hashlib,importlib.util,json,math,os,pathlib,platform,random,subprocess,sys,tempfile,time
ROOT=pathlib.Path(__file__).resolve().parents[1]
OUT=ROOT/"reports"/"v3-master-upgrade"
N=1000;SEED=20261229
NODE="demo.add_one.v1"
TAGS={"v1.0":"18f273c3","v2.0":"f5ba0636"}
EXPECTED={"v1.0":"f6f78f8eb5c1b435c8564ecf09f51f6df7e92807","v2.0":"18e761dc1df98b331c65172722dc6981d5c80acc"}
def git(*args): return subprocess.check_output(["git",*args],cwd=ROOT)
def sha(b):return hashlib.sha256(b).hexdigest()
def canonical(x):return json.dumps(x,ensure_ascii=True,sort_keys=True,separators=(",",":")).encode()
def tracked_core(path):
    p=pathlib.PurePosixPath(path)
    return path in {"nol.py","src/cli/registry.json"} or (len(p.parts)==3 and p.parts[:2] in {("src","engine"),("src","universe")} and p.suffix in {".js",".mjs",".cjs"})
def materialize(version,d):
    if version=="v3-candidate":
        ref=git("rev-parse","HEAD").decode().strip()
        paths=["nol.py","src/cli/registry.json"]+[p.relative_to(ROOT).as_posix() for sub in ("engine","universe") for p in (ROOT/"src"/sub).iterdir() if p.is_file() and tracked_core(p.relative_to(ROOT).as_posix())]
        read=lambda p:(ROOT/p).read_bytes()
    else:
        tag=git("rev-parse",TAGS[version]).decode().strip()
        if git("cat-file","-t",tag).decode().strip()!="tag":raise ValueError("Missing annotated historical tag")
        ref=git("rev-parse",tag+"^{}").decode().strip()
        if ref!=EXPECTED[version]:raise ValueError("Unexpected immutable historical ref")
        paths=[p for p in git("ls-tree","-r","--name-only",ref).decode().splitlines() if tracked_core(p)]
        read=lambda p:git("show",ref+":"+p)
    source_hashes={}
    for path in sorted(paths):
        b=read(path);dest=d/path;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(b);source_hashes[path]=sha(b)
    spec=importlib.util.spec_from_file_location("benchmark_"+version.replace(".","_").replace("-","_"),d/"nol.py")
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    node=mod.get(NODE)
    contract={k:node[k] for k in ("id","version","inputSchema","inputSource","source","ports","capabilities")}
    info={"commit":ref,"source_snapshot_sha256":sha(canonical(source_hashes)),"file_sha256":source_hashes,"contract_sha256":sha(canonical(contract))}
    if version!="v3-candidate":info["tag_object"]=tag
    else:info["note"]="candidate working-tree source hashes; HEAD is pre-final commit if dirty"
    return mod,info
def inputs():
    rng=random.Random(SEED)
    return [{"id":f"ADD-{i:04d}","version":"1.0.0","value":rng.randrange(-1000000,1000001)} for i in range(N)]
def assert_receipt(row,got):
    expected=row["value"]+1
    if got.get("node_id")!=NODE or got.get("result",{}).get("value")!=expected or got.get("result",{}).get("type")!="number" or got.get("result_sha256")!=sha(str(expected).encode()) or got.get("extra_llm_calls")!=0:raise ValueError("Receipt mismatch: "+row["id"])
def percentile(v,p):return v[math.ceil(len(v)*p/100)-1]/1e6
def run(rounds,dry=False):
    rows=inputs();versions=["v1.0","v2.0","v3-candidate"]
    if len(rows)!=N or len({r["id"] for r in rows})!=N:raise ValueError("N/ID mismatch")
    raw=[];summary=[];details={}
    with tempfile.TemporaryDirectory(prefix="nol-version-fixed-n-") as tmp:
        mods={}
        for version in versions:
            mods[version],details[version]=materialize(version,pathlib.Path(tmp)/version)
            for row in rows[:3]:assert_receipt(row,mods[version].run(NODE,{"version":row["version"],"value":row["value"]},backend="python"))
        if len({d["contract_sha256"] for d in details.values()})!=1:raise ValueError("Not comparable: contract mismatch")
        print("PASS exact immutable releases, same node contract and 3 receipts each",flush=True)
        if dry:return
        for cycle in range(rounds):
            order=versions[cycle%3:]+versions[:cycle%3]
            for version in order:
                times=[];digests=[];mod=mods[version];wall=time.perf_counter_ns()
                for row in rows:
                    inp={"version":row["version"],"value":row["value"]}
                    start=time.perf_counter_ns();got=mod.run(NODE,inp,backend="python");ns=time.perf_counter_ns()-start
                    assert_receipt(row,got);times.append(ns);digests.append({"id":row["id"],"result_sha256":got["result_sha256"]})
                    raw.append({"version":version,"round":cycle+1,"id":row["id"],"input_sha256":sha(canonical(inp)),"result_sha256":got["result_sha256"],"elapsed_ns":ns,"runtime_llm_calls":got["extra_llm_calls"]})
                wall_ns=time.perf_counter_ns()-wall
                times.sort()
                summary.append({"version":version,"round":cycle+1,"n":N,"p50_ms":percentile(times,50),"p95_ms":percentile(times,95),"p99_ms":percentile(times,99),"min_ms":times[0]/1e6,"max_ms":times[-1]/1e6,"spread_ms":(times[-1]-times[0])/1e6,"wall_ms_including_outer_validation":wall_ns/1e6,"mismatch":0,"result_vector_sha256":sha(canonical(digests))})
        if len({x["result_vector_sha256"] for x in summary})!=1:raise ValueError("Across-version result vector differs")
    OUT.mkdir(parents=True,exist_ok=True)
    doc={"scope":"Common demo.add_one.v1 arithmetic, not Case0 or native/recovery benchmark. In-process full pinned Python run includes per-call core and registry SHA verification. Excludes process startup, extraction/import, input generation and outer validation from per-call timer. Rotated arm order per round. No broad platform superiority claim.","seed":SEED,"n_per_round":N,"rounds":rounds,"fixture_sha256":sha(canonical(rows)),"machine":{"system":platform.system(),"release":platform.release(),"arch":platform.machine(),"processor":platform.processor(),"logical_cores":os.cpu_count(),"python":platform.python_version()},"versions":details,"summary":summary}
    (OUT/"version_common.json").write_text(json.dumps(doc,indent=2)+"\n",encoding="utf8")
    (OUT/"version_common_raw.jsonl").write_bytes(b"".join(canonical(r)+b"\n" for r in raw))
    with (OUT/"version_common.csv").open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(summary[0]));w.writeheader();w.writerows(summary)
    md=["# Common-operation release comparison","",doc["scope"],"",f"Seed {SEED}; identical N={N} per round; fixture SHA-256 {doc['fixture_sha256']}.","", "| Version | Commit | Round | N | p50 ms | p95 ms | p99 ms | Spread ms |","|---|---|---:|---:|---:|---:|---:|---:|"]
    for x in summary:md.append(f"| {x['version']} | {details[x['version']]['commit'][:8]} | {x['round']} | {N} | {x['p50_ms']:.6f} | {x['p95_ms']:.6f} | {x['p99_ms']:.6f} | {x['spread_ms']:.6f} |")
    md+=["","All results and per-input result SHA matched; 0 runtime LLM. Historical tags and candidate source snapshot hashes recorded in JSON.","","Reproduce: `python -B tools/benchmark_version_common.py --rounds 3`",""]
    (OUT/"version_common.md").write_text("\n".join(md),encoding="utf8")
    print(json.dumps({"summary":summary,"vector":summary[0]["result_vector_sha256"]}))
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--dry-check",action="store_true");ap.add_argument("--rounds",type=int,default=3);args=ap.parse_args()
    if not 1<=args.rounds<=10:ap.error("rounds 1..10")
    run(args.rounds,args.dry_check)

