#!/usr/bin/env python3
"""Install-free local entrypoint, preserving the pinned nol.py CLI."""
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
LIMIT = 2_000_000
DEMO_SHA = "8527a891e224136950ff32ca212b45bc93f69fbb801c3b1ebedac52775f99e61"
NOTION_SHA = "a08428f8e34a3b8771907b97e21a7549c4cd710e39845598aad9f783a1c08a03"

def fail(code, message, status=1):
    print(json.dumps({"error":{"code":code,"message":message}},ensure_ascii=False))
    return status

def read_input(path):
    # Only explicitly named local file, no URL, stdin or shell interpolation.
    p=Path(path)
    if not p.is_file():
        raise ValueError("Input file must be a local regular file")
    with p.open("rb") as f:
        raw=f.read(LIMIT+1)
    if len(raw)>LIMIT:
        raise ValueError("Input file exceeds 2,000,000 bytes")
    return raw.decode("utf-8")

def quickstart():
    started=time.perf_counter()
    steps=[]
    specs=[
        ("demo.double.v1",json.dumps({"version":"1.0.0","value":7}),DEMO_SHA,"python-pinned"),
        ("notion.poll_diff.v1",read_input(ROOT/"fixtures"/"automation_priority"/"notion.json"),NOTION_SHA,"python-automation"),
    ]
    for node,payload,expected,backend in specs:
        t=time.perf_counter()
        proc=subprocess.run([sys.executable,"-I","-B","-X","utf8",str(ROOT/"nol.py"),"run",node,"--input",payload],
                            cwd=ROOT,capture_output=True,encoding="utf-8",timeout=10,check=False)
        result=json.loads(proc.stdout)
        if (proc.returncode!=0 or not isinstance(result,dict) or result.get("node_id")!=node
            or result.get("result_sha256")!=expected or result.get("backend")!=backend
            or result.get("extra_llm_calls")!=0):
            return fail("QUICKSTART_MISMATCH","Pinned quickstart fixture did not reproduce")
        # Assert actual returned data and canonical proof, not merely an echoed digest.
        canonical=json.dumps(result["result"]["value"],sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
        if node=="demo.double.v1":
            # Existing arithmetic contract hashes canonical decimal string; verify oracle.
            if result["result"]!={"type":"number","value":14.0} or hashlib.sha256(b"14").hexdigest()!=expected:
                return fail("QUICKSTART_MISMATCH","Arithmetic result differs")
        elif hashlib.sha256(canonical.encode()).hexdigest()!=expected:
            return fail("QUICKSTART_MISMATCH","Automation semantic hash differs")
        steps.append({"node_id":node,"result":result["result"],"result_sha256":expected,
                      "backend":backend,"extra_llm_calls":0,"wall_ms":round((time.perf_counter()-t)*1000,3)})
    elapsed=round((time.perf_counter()-started)*1000,3)
    print(json.dumps({"status":"PASS","quickstart":"local_trusted_fixtures","steps":steps,
                      "elapsed_ms":elapsed,"under_30_seconds":elapsed<30000,"extra_llm_calls":0,
                      "installation_performed":False,"network_required":False},ensure_ascii=False,separators=(",",":")))
    return 0 if elapsed<30000 else 1

def translate(args):
    # Keep the original CLI syntax and error/exit contract. Read explicit files in
    # this process to avoid OS command line length limits, especially Windows.
    out=list(args)
    if out and out[0]=="run" and len(out)>=4 and out[2]=="--input-file":
        out[2:4]=["--input",read_input(out[3])]
    if out and out[0] in ("resolve","preflight") and len(out)==3 and out[1]=="--workflow-file":
        out[1:3]=["--workflow",read_input(out[2])]
    if out and out[0]=="run":
        for i in range(4,len(out)-1,2):
            if out[i]=="--workflow-file":
                out[i:i+2]=["--workflow",read_input(out[i+1])]
    return out

def main(args=None):
    args=list(sys.argv[1:] if args is None else args)
    if args in ([],["quickstart"]):
        try:return quickstart()
        except (OSError,ValueError,UnicodeError,subprocess.TimeoutExpired,KeyError,TypeError):
            return fail("QUICKSTART_FAILED","Local quickstart could not run or reproduce")
    if args==["--help"]:
        print("Usage: python -I -B -X utf8 nol_start.py [quickstart | list | inspect ID | run ID --input-file FILE | preflight --workflow-file FILE | original nol.py arguments]")
        return 0
    try:args=translate(args)
    except (OSError,ValueError,UnicodeError):
        return fail("INPUT_FILE","Cannot read bounded UTF-8 input file",2 if len(args)>1 and args[0]=="run" and args[1]=="notion.chat_room.v1" else 1)
    original=sys.argv[:]
    try:
        sys.argv=[str(ROOT/"nol.py"),*args]
        # Existing CLI verifies pinned source and handles its normal exit codes.
        runpy.run_path(str(ROOT/"nol.py"),run_name="__main__")
        return 0
    except SystemExit as exc:return int(exc.code or 0)
    finally:sys.argv=original

if __name__=="__main__":
    raise SystemExit(main())
