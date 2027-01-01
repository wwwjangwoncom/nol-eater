"""Optional actual same-fixture NOL vs NetworkX 3.7 + tailored Python glue.
No package installation, no live AI, no claim of native compiler or framework superiority.
Run from repository: python -B tests/benchmark_nol_networkx_reference.py
"""
import hashlib,json,statistics,time,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
try:
    import networkx as nx
except ImportError:
    print(json.dumps({"status":"HOLD_ENVIRONMENT","reason":"NetworkX not installed"}));sys.exit(2)
import nol
from src.cli.nol_ref_catalog import catalog
from src.cli.nol_ref_parser import compile_source,canonical
from src.cli.nol_ref_runtime import run_graph,RefCache
from src.cli.nol_ref_registry import GraphRegistry
SESSION="--session" in sys.argv
loaded=nol.automation_registry();cat=catalog(loaded)
if SESSION and not hasattr(nol,"ref_session_runner"):
    print(json.dumps({"status":"HOLD_VERSION","reason":"verified session boundary not available"}));sys.exit(2)
runner,verify=nol.ref_session_runner(loaded,cat) if SESSION else (nol.run,lambda:None)
source=(ROOT/"examples/nol-ref/selfhost.nol").read_text(encoding="utf8")
inp=json.loads((ROOT/"examples/nol-ref/selfhost-input.synthetic.json").read_text(encoding="utf8"))
graph=compile_source(source,cat)
# Real NetworkX topological ordering, fixture-only guard/wire binding, common
# source-pinned leaf runner and explicitly custom manual cache. These are not
# native NetworkX features. Exact fixture uses input-only bool guards.
def digest(x):return hashlib.sha256(canonical(x).encode()).hexdigest()
def nx_run(cache):
    verify()  # same source-boundary check on both arms when session enabled
    g=nx.DiGraph();g.add_nodes_from(graph["nodes"]);chosen=[]
    for w in graph["wires"]:
        guard=w["guard"]
        if guard:
            assert guard.lstrip("!").startswith("$")
            value=inp[guard.lstrip("!")[1:]]
            if (not value if guard.startswith("!") else value) is not True:continue
        chosen.append(w)
        if not w["source"].startswith("$"):g.add_edge(w["source"].split(".")[0],w["to"].split(".")[0])
    values={};calls=hits=0
    def get(s):
        if s.startswith("$"):return inp[s[1:]]
        a,p=s.split(".");return values[a][p]
    for alias in nx.lexicographical_topological_sort(g):
        pin=graph["nodes"][alias];payload={w["to"].split(".")[1]:get(w["source"]) for w in chosen if w["to"].split(".")[0]==alias}
        assert set(payload)==set(cat[pin["node_id"]]["inputs"])
        key=digest([pin,cat[pin["node_id"]],payload])
        if key in cache:response=cache[key];hits+=1
        else:response=runner(pin["node_id"],payload);cache[key]=response;calls+=1
        assert response["extra_llm_calls"]==0 and digest(response["result"]["value"])==response["result_sha256"]
        values[alias]=response["result"]["value"]
    return {"sha":digest({k:get(v) for k,v in graph["outputs"].items()}),"calls":calls,"hits":hits}
def nol_run(cache):
    r=cache.run(graph,inp) if SESSION else run_graph(graph,inp,cat,runner,cache=cache)
    assert r["runtime_llm_calls"]==0
    return {"sha":r["output_sha256"],"calls":len(r["executed_aliases"]),"hits":len(r["cached_aliases"])}
def main():
    results={s:{"cold":[],"warm":[]} for s in ["nol","networkx"]};shas=set()
    for i in range(5):
        for name in (["nol","networkx"] if i%2==0 else ["networkx","nol"]):
            cache=(GraphRegistry(cat,runner,verify_sources=verify) if SESSION else RefCache()) if name=="nol" else {};f=nol_run if name=="nol" else nx_run
            for phase,expected in [("cold",(6,0)),("warm",(0,6))]:
                t=time.perf_counter();r=f(cache);ms=(time.perf_counter()-t)*1000
                assert (r["calls"],r["hits"])==expected;shas.add(r["sha"]);results[name][phase].append(ms)
    assert len(shas)==1
    print(json.dumps({"scope":"exact same six-leaf synthetic graph; common pinned leaf runner; NetworkX lexicographical topological sort plus custom Python fixture-only binding/cache; both warm in-memory; no general framework/token superiority claim","networkx_version":nx.__version__,"verified_session_boundary":SESSION,"repeats":5,"raw_ms":results,"p50_ms":{k:{p:statistics.median(v) for p,v in d.items()} for k,d in results.items()},"sha":next(iter(shas)),"runtime_llm_calls":0,"cold_node_calls_per_arm":30,"warm_node_calls_per_arm":0}))
if __name__=="__main__":main()
