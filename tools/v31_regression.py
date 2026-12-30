"""Serial isolated V3.1 regression receipts. Never writes the original evidence checkout."""
import argparse, hashlib, json, os, pathlib, re, subprocess, sys, time

def sha(b):
    return hashlib.sha256(b).hexdigest()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--checkout",required=True,type=pathlib.Path)
    ap.add_argument("--output",required=True,type=pathlib.Path)
    ap.add_argument("--expect-head",required=True)
    ap.add_argument("--full",action="store_true")
    ap.add_argument("--extra",action="append",default=[])
    args=ap.parse_args()
    root=args.checkout.resolve(); out=args.output.resolve()
    if out.is_relative_to(root) or root==pathlib.Path(__file__).resolve().parent.parent:
        raise ValueError("Use independent verification checkout and output directory")
    def git(*a):
        return subprocess.check_output(["git","-C",str(root),*a],text=True).strip()
    dirty=git("status","--porcelain","--untracked-files=all").splitlines()
    allowed={"?? src/engine/nol-geo-native.exe","?? src/engine/nol-geo-native.pdb","?? src/engine/nol-geo-native"}
    if git("rev-parse","HEAD")!=args.expect_head or any(x not in allowed for x in dirty) or git("remote"):
        raise ValueError("Verification requires a clean pinned remote-free checkout")
    manifest=json.loads((root/"tests/fixtures/v3_regression_entrypoints.json").read_text(encoding="utf-8"))
    if manifest.get("schema")!="nol.regression-entrypoint-manifest.v1" or manifest.get("source_baseline_commit")!="c39ede2a176ba0d503407375e493b26c299b007c":
        raise ValueError("Invalid baseline entrypoint manifest")
    base=manifest["entrypoints"]
    historical=root/"reports/v3-master-upgrade/REGRESSION_V3.json"
    if historical.is_file():
        old=json.loads(historical.read_text(encoding="utf-8"))
        if base!=[x["test"] for x in old["first"]]:
            raise ValueError("Standalone manifest differs from historical baseline")
    if len(base)!=74 or len(set(base))!=74: raise ValueError("Baseline 74 entrypoints required")
    commands=[]
    for rel in list(dict.fromkeys(base+args.extra)):
        p=(root/rel).resolve()
        if not p.is_relative_to(root) or p.suffix not in {".py",".mjs"} or not p.is_file():
            raise ValueError("Invalid test path: "+rel)
        cmd=[sys.executable,"-B","-X","utf8",rel] if p.suffix==".py" else ["node",rel]
        if rel=="tests/test_live_demo_acceptance.py": cmd.append("--strict")
        commands.append((rel,cmd))
    if args.full:
        for i in range(1,16): commands.append((f"v2.phase{i:02}",[sys.executable,"-B","-X","utf8","tests/v2_verify.py",str(i)]))
        for i in range(1,21): commands.append((f"v3.phase{i:02}",[sys.executable,"-B","-X","utf8","-m","v3.verify",str(i)]))
    out.mkdir(parents=True,exist_ok=False)
    env=dict(os.environ,PYTHON=sys.executable,PYTHONUTF8="1",PYTHONDONTWRITEBYTECODE="1",CARGO_NET_OFFLINE="true",GIT_TERMINAL_PROMPT="0")
    env.pop("PYTHONOPTIMIZE",None)
    rows=[]
    for n,(label,cmd) in enumerate(commands,1):
        tick=time.perf_counter()
        try:
            p=subprocess.run(cmd,cwd=root,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=240)
            code=p.returncode; log=p.stdout+b"\n--- stderr ---\n"+p.stderr
        except subprocess.TimeoutExpired as e:
            code=124; log=(e.stdout or b"")+b"\nTIMEOUT\n"+(e.stderr or b"")
        except OSError as e:
            code=126; log=str(e).encode("utf-8")
        name=f"{n:03d}-{re.sub(r'[^A-Za-z0-9_.-]','_',label)}.txt"
        (out/name).write_bytes(log)
        txt=log.decode("utf-8","replace")
        flags=[line[:250] for line in txt.splitlines() if re.search(r"\b(?:SKIP(?:PED)?|HOLD|UNSUPPORTED)\b",line,re.I)]
        row={"test":label,"exit":code,"duration_s":round(time.perf_counter()-tick,4),"log":name,"log_sha256":sha(log),"internal_flags":flags[:20],"status":"EXIT0_WITH_FLAGS" if code==0 and flags else "EXIT0" if code==0 else "NONZERO"}
        rows.append(row)
        result={"source_commit":args.expect_head,"baseline_entrypoints":74,"executed":len(rows),"expected":len(commands),"rows":rows,"exit0":sum(x["exit"]==0 for x in rows),"nonzero":sum(x["exit"]!=0 for x in rows),"exit0_with_flags":sum(x["status"]=="EXIT0_WITH_FLAGS" for x in rows),"note":"Internal flags are candidates for review, including intentionally tested rejection; exit0 is not universal PASS."}
        (out/"matrix.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
        print(f"{n}/{len(commands)} {label} {code} {row['duration_s']}s",flush=True)
    return int(any(x["exit"]!=0 for x in rows))
if __name__=="__main__": sys.exit(main())
