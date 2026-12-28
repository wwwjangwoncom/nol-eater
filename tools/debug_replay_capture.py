"""Trusted offline host for actual two-repeat capture of a pinned pure NOL node.

Caller selects a trusted checkout and public/authorized fixture. This is not the
pure replay node; it runs the fixed official local CLI only. No arbitrary commands.
"""
import argparse,hashlib,json,os,platform,re,shutil,subprocess,sys,time
from pathlib import Path
def canon(v):return json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
def sha(v):return hashlib.sha256(v if isinstance(v,bytes) else canon(v).encode()).hexdigest()
def req(ok):
    if not ok:raise ValueError("Unsafe or unverified replay capture")
def capture(root,backend,node_id,input_value):
    root=root.resolve();req(root.is_dir() and re.fullmatch(r"[a-z][a-z0-9_.-]{1,120}\.v1",node_id) is not None and node_id!="debug.node_replay.v1")
    req(len(canon(input_value).encode())<=16000)
    if backend=="python":
        exe=Path(sys.executable).resolve();cli=root/"nol.py";prefix=[str(exe),"-B",str(cli)]
    elif backend=="javascript":
        exe=Path(shutil.which("node") or "").resolve();cli=root/"nol.mjs";prefix=[str(exe),str(cli)]
    else:raise ValueError("Only pinned Python/JS CLI supported by this capture adapter")
    req(exe.is_file() and cli.is_file() and not cli.is_symlink())
    allowed={"PATH","SYSTEMROOT","WINDIR","TEMP","TMP","TMPDIR","LANG","LC_ALL","PATHEXT","HOME","USERPROFILE"}
    env={k:v for k,v in os.environ.items() if k.upper() in allowed};env["PYTHONUTF8"]="1"
    def invoke(args):
        start=time.perf_counter_ns();p=subprocess.run(args,cwd=root,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=15,shell=False);wall=(time.perf_counter_ns()-start)/1e6
        req(len(p.stdout)+len(p.stderr)<=1024*1024);return p,wall
    p,_=invoke(prefix+["inspect",node_id]);req(p.returncode==0)
    desc=json.loads(p.stdout);caps=desc.get("capabilities")
    req(desc.get("id")==node_id and desc.get("extra_llm_calls")==0 and isinstance(caps,dict) and caps and all(type(x) is bool and not x for x in caps.values()))
    source=desc.get("source_sha256");req(isinstance(source,str) and re.fullmatch(r"[0-9a-f]{64}",source))
    p,_=invoke([str(exe),"--version"]);req(p.returncode==0)
    version=p.stdout.decode("utf-8").strip();req(re.fullmatch(r"[A-Za-z0-9 ._+:-]{1,128}",version))
    e={"runtime":backend,"version":version,"platform":platform.system(),"locale":"utf-8","network":"disabled_for_node","extra_llm_calls":0}
    rows=[]
    for _ in range(2):
        p,wall=invoke(prefix+["run",node_id,"--input",canon(input_value)])
        z=json.loads(p.stdout)
        if "error" in z:
            req(p.returncode!=0);o={"kind":"error","code":z["error"]["code"]}
        else:
            req(p.returncode==0 and z["node_id"]==node_id and z["extra_llm_calls"]==0);o={"kind":"value","value":z["result"]["value"]}
        rows.append({"node_id":node_id,"source_sha256":source,"input_sha256":sha(input_value),"env_sha256":sha(e),"outcome":o,"outcome_sha256":sha(o),"exit_code":p.returncode,"stdout_sha256":sha(p.stdout),"stderr_sha256":sha(p.stderr),"extra_llm_calls":0,"wall_ms":wall,"raw_stdout":p.stdout.decode("utf-8"),"raw_stderr":p.stderr.decode("utf-8")})
    p,_=invoke(prefix+["inspect",node_id]);req(p.returncode==0 and json.loads(p.stdout).get("source_sha256")==source)
    return {"input":input_value,"env":e,"source_sha256":source,"replays":rows,"scope":"trusted local pinned node; capabilities claim no network, not independent OS sandbox"}
if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("--root",required=True,type=Path);a.add_argument("--backend",choices=("python","javascript"),required=True);a.add_argument("--node",required=True);a.add_argument("--input",type=Path,required=True);args=a.parse_args()
    try:
        req(args.input.is_file() and not args.input.is_symlink() and args.input.stat().st_size<=16000)
        print(canon(capture(args.root,args.backend,args.node,json.loads(args.input.read_text(encoding="utf-8")))))
    except (ValueError,KeyError,OSError,subprocess.SubprocessError):
        print('{"status":"HOLD","reason":"capture_failed_or_node_not_verified_pure"}');raise SystemExit(2)