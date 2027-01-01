"""Reproduce source representation sizes/compile cost; offline tokenizer optional."""
import json, pathlib, statistics, subprocess, sys, tempfile, time, hashlib, os
from test_nol_ref_patterns import expanded_src,pattern_src,p,cat,run_sha
ROOT=pathlib.Path(__file__).resolve().parents[1]
enc=None
if len(sys.argv)==2:
    cache=pathlib.Path(sys.argv[1]).resolve(strict=True)
    f=cache/"fb374d419588a4632f3f557e76b4b70aebbca790"
    if hashlib.sha256(f.read_bytes()).hexdigest()!="446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d":raise SystemExit("offline tokenizer cache not verified")
    os.environ["TIKTOKEN_CACHE_DIR"]=str(cache)
    import tiktoken
    enc=tiktoken.get_encoding("o200k_base")
elif len(sys.argv)!=1:raise SystemExit("Usage: python -B tests/bench_nol_ref_patterns.py [verified-local-tokenizer-cache-dir]")
rows=[]
with tempfile.TemporaryDirectory() as raw:
    root=pathlib.Path(raw).resolve(strict=True)
    for n in (10,100,1000):
        pair=[expanded_src(n)+"\n",pattern_src(n)+"\n"]
        warm=[[],[]];cold=[[],[]];g=p.compile_source(pair[0],cat)
        assert p.compile_source(pair[1],cat)==g
        for i in range(30):
            for j in ((0,1) if i%2==0 else (1,0)):
                begin=time.perf_counter_ns();result=p.compile_source(pair[j],cat)
                warm[j].append((time.perf_counter_ns()-begin)/1e6);assert result==g
        for j,s in enumerate(pair):(root/f"{j}.nol").write_text(s,encoding="utf8",newline="\n")
        for i in range(5):
            for j in ((0,1) if i%2==0 else (1,0)):
                begin=time.perf_counter_ns()
                result=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"ref","compile","--source",str(root/f"{j}.nol")],capture_output=True,check=True,timeout=30)
                cold[j].append((time.perf_counter_ns()-begin)/1e6);assert json.loads(result.stdout)["graph"]==g
        rows.append({"N":n,"explicit_bytes":len(pair[0].encode()),"pattern_bytes":len(pair[1].encode()),"explicit_offline_tokens":len(enc.encode(pair[0])) if enc else None,"pattern_offline_tokens":len(enc.encode(pair[1])) if enc else None,"warm_compile_p50_ms":[statistics.median(x) for x in warm],"cold_cli_compile_p50_ms":[statistics.median(x) for x in cold],"warm_n_each":30,"cold_n_each":5,"graph_sha256":g["graph_sha256"],"output_sha256":run_sha(g),"runtime_llm_calls":0,"executed_aliases":1,"dormant_aliases":n-1})
print(json.dumps({"tokenizer":"o200k_base verified local cache" if enc else "HOLD: offline tokenizer not supplied","token_scope":"source representation only; not provider billed tokens","rows":rows},indent=2))
