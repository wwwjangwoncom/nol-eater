"""Reproduce first-build assembly with a fresh graph per trial. No model calls."""
import ast,builtins,hashlib,json,math,statistics,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import nol
from src.cli import nol_ref_composer as composer
from src.cli.nol_ref_parser import compile_source,format_graph
N=12
BASE=ROOT/"reports/universe-catalog-carbon-baseline.py"
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def digest(x):return hashlib.sha256(canonical(x)).hexdigest()
def ct(t,u,r):return dict(type=t,unit=u,role=r)
def file(path,text):return dict(path=path,text=text,sha256=hashlib.sha256(text.encode()).hexdigest())
def req(name,values=None):return dict(name=name,inputs={"files":ct("array","search_files.v1","search.files"),"query":ct("string","search_query.v1","search.query")},outputs={"hits":ct("array","search_matches.v1","search.matches"),"snapshot":ct("sha256","sha256","search.snapshot.id")},values=values or {"files":[file("a.txt","alpha\nbeta alpha\n"),file("z.txt","alpha alpha\n")],"query":"alpha"})
def baseline():
    source=BASE.read_text("utf8"); tree=ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node,ast.Import):assert all(a.name in {"hashlib","re","unicodedata"} for a in node.names)
        if isinstance(node,ast.ImportFrom):raise ValueError("Unexpected import form")
        if isinstance(node,ast.Attribute):assert not node.attr.startswith("_")
        if isinstance(node,ast.Name):assert node.id not in {"open","eval","exec","compile","getattr","setattr","globals","locals","__import__","input","print","breakpoint","help","dir","os","sys","subprocess","socket","requests","pathlib"}
    assert all(isinstance(n,(ast.Import,ast.Assign,ast.FunctionDef)) for n in tree.body)
    allowed={k:getattr(builtins,k) for k in ("isinstance","dict","list","set","tuple","len","str","bytes","bool","int","object","ord","any","all","frozenset","enumerate","range","ValueError","UnicodeEncodeError")}
    def imp(name,*a,**kw):
        if name not in {"hashlib","re","unicodedata"}:raise ImportError(name)
        return __import__(name,*a,**kw)
    allowed["__import__"]=imp;ns={"__builtins__":allowed};exec(compile(tree,"<audited synthetic baseline>","exec"),ns);return ns["solve"]
def ms(start):return (time.perf_counter()-start)*1000
def stats(xs):return dict(p50_ms=statistics.median(xs),p95_ms=sorted(xs)[math.ceil(.95*len(xs))-1],samples_ms=xs)
def main():
    start=time.perf_counter();session=nol.ref_compose_session();setup=ms(start)
    inv=session("compose-catalog",{});catalog=inv["catalog"];roles=inv["port_roles"]
    base_ids=set(catalog)-{"task.eta_progress.v1","launch.post_monitor.v1","search.snapshot_query.v1"};fixed={k:catalog[k] for k in base_ids};fixed_roles={k:roles[k] for k in base_ids}
    request=req("fixed_test");plan={k:v for k,v in request.items() if k!="values"}
    old=composer.compose(plan,fixed,fixed_roles,lambda s:compile_source(s,fixed),format_graph);assert old["status"]=="PROPOSED"
    warm=[];cold=[];compile_ms=[];execute_ms=[];graphs=set();output_set=set();source_sizes=[];first_source=None
    for i in range(N):
        for which in ("warm","cold") if i%2==0 else ("cold","warm"):
            r=req(f"fresh_{which}_{i:02d}");start=time.perf_counter()
            if which=="warm":out=session("compose-run",r);warm.append(ms(start));compile_ms.append(out["compose_ms"]);execute_ms.append(out["execute_ms"])
            else:
                p=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"ref","compose-run","--input","-"],input=canonical(r),capture_output=True,timeout=60);cold.append(ms(start));assert p.returncode==0,p.stdout;out=json.loads(p.stdout)
            assert out["status"]=="EXECUTED" and out["execution"]["runtime_llm_calls"]==0 and out["graph_sha256"] not in graphs
            assert out["evidence_scope"]=={"search.snapshot_query.v1":"supplied_snapshot_candidate_only_not_live_complete"}
            graphs.add(out["graph_sha256"]);output_set.add(out["execution"]["output_sha256"]);source_sizes.append(len(out["source"].encode()));first_source=out["source"]
    assert len(graphs)==2*N and len(output_set)==1
    solve=baseline();valid=req("baseline_fixture")["values"]; start=time.perf_counter(); base_out=solve(valid);baseline_run=ms(start)
    expected=session("compose-run",req("baseline_comparison",valid))["execution"]["outputs"];same=base_out==expected
    assert same and digest(base_out) in output_set
    tests={"bad_digest":{"files":[{**file("x.txt","alpha"),"sha256":"0"*64}],"query":"alpha"},"traversal":{"files":[file("../x.txt","alpha")],"query":"alpha"},"empty_query":{"files":[],"query":""},"duplicate_case":{"files":[file("x.txt","alpha"),file("X.txt","alpha")],"query":"alpha"},"secret":{"files":[file(".env","alpha")],"query":"alpha"},"bare_cr":{"files":[file("x.txt","a\ralpha")],"query":"alpha"},"uppercase_digest":{"files":[{**file("x.txt","alpha"),"sha256":file("x.txt","alpha")["sha256"].upper()}],"query":"alpha"}}
    differential={}
    for label,data in tests.items():
        try:actual=solve(data);baseline_result="EXECUTED"
        except (ValueError,UnicodeError):actual=None;baseline_result="HOLD"
        out=session("compose-run",req("case_"+label,data));status=out["status"];same=status==baseline_result and (status!="EXECUTED" or out["execution"]["outputs"]==actual)
        differential[label]={"baseline":baseline_result,"nol":status,"same":same}
    result={"schema":"nol.first-build.comparison.v1","fixture_sha256":digest(valid),"output_sha256":next(iter(output_set)),"inventory_counts":inv["inventory"]["counts"],"discovered":inv["inventory"]["discovered"],"original_fixed_catalog_task_status":old["status"],"fresh_graph_count":len(graphs),"same_fixture_output":True,"setup_ms":setup,"warm_first_build":stats(warm),"cold_cli_first_build":stats(cold),"compose_compile":stats(compile_ms),"actual_execute":stats(execute_ms),"baseline_run_ms":baseline_run,"baseline_authoring_ms":32414.5012,"baseline_provider_seconds":28.8372919,"baseline_model":"gemini-4-carbon-low","baseline_usage":{"input_tokens":13603,"output_tokens":2785,"thinking_tokens":0,"cache_read_tokens":0},"differential":differential,"equivalent_all_tested":all(v["same"] for v in differential.values()),"artifact_new_graph_bytes":source_sizes,"artifact_baseline_source_bytes":len(BASE.read_bytes()),"baseline_source_sha256":hashlib.sha256(BASE.read_bytes()).hexdigest(),"one_graph_source":first_source,"runtime_llm_calls":0,"scope":"first NEW graph per trial, same explicit typed task, already supplied contract and pinned source nodes, no result cache or graph reuse; excludes prior leaf authoring, human intent formalization, and general AI task equivalence. Model baseline one sample only, provider wall as recorded; current NOL timings machine-dependent; not universal speed claim."}
    print(json.dumps(result,sort_keys=True,ensure_ascii=True,indent=2))
if __name__=="__main__":main()
