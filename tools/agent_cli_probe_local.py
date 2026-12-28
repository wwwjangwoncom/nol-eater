#!/usr/bin/env python3
"""Fixed read-only discovery/status adapter. Never runs model tasks."""
import json, os, queue, re, shutil, subprocess, sys, threading, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"cli"))
from agent_cli_probe import NODE, run, SOURCES, parse_agy_usage, parse_claude_auth
from model_cli_router import _bounded_run, _safe_env
COMMANDS={"codex":("codex",("login","status")),"claude":("claude",("auth","status")),
          "antigravity":("agy",("login","--status")),"gemini":("gemini",None)}
def call(path,args):
    start=time.monotonic_ns()
    try:
        p=_bounded_run([path,*args],stdin=subprocess.DEVNULL,env=_safe_env(),timeout=6,cwd=Path.home())
        raw=(p.stdout+'\n'+p.stderr).strip().encode() if tuple(args)==('login','status') else p.stdout.encode()
        if len(raw)>65536: return None,b"",round((time.monotonic_ns()-start)/1e6,3)
        return p.returncode,raw,round((time.monotonic_ns()-start)/1e6,3)
    except (OSError,subprocess.SubprocessError):
        return None,b"",round((time.monotonic_ns()-start)/1e6,3)
def codex_quota(path):
    """Official app-server read-only JSON-RPC; no thread/turn/model methods."""
    proc=None; lines=queue.Queue(maxsize=32)
    try:
        proc=subprocess.Popen([path,"app-server"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
             stderr=subprocess.DEVNULL,cwd=Path.home(),env=_safe_env(),shell=False)
        def reader():
            try:
                while True:
                    line=proc.stdout.readline(262145)
                    if not line or len(line)>262144: break
                    lines.put(line,timeout=0.1)
            except (OSError,queue.Full): pass
        threading.Thread(target=reader,daemon=True).start()
        deadline=time.monotonic()+8
        def send(obj):
            proc.stdin.write((json.dumps(obj)+"\n").encode());proc.stdin.flush()
        def response(ident):
            while time.monotonic()<deadline:
                msg=json.loads(lines.get(timeout=max(0.01,deadline-time.monotonic())))
                if isinstance(msg,dict) and msg.get("id")==ident:
                    return msg.get("result")
            return None
        send({"id":1,"method":"initialize","params":{"clientInfo":{"name":"nol_cli_probe","version":"1.0.0"}}})
        if response(1) is None:return []
        send({"method":"initialized"})
        send({"id":2,"method":"account/rateLimits/read"})
        result=response(2)
        return parse_codex_quota(result)
    except (OSError,ValueError,queue.Empty,TypeError):return []
    finally:
        if proc:
            proc.kill()
            try:proc.wait(timeout=2)
            except subprocess.TimeoutExpired:pass
def parse_codex_quota(result):
    if not isinstance(result,dict): return []
    # Restrict to the documented codex bucket; never expose workspace identifiers.
    group=result.get("rateLimits")
    by_id=result.get("rateLimitsByLimitId")
    if isinstance(by_id,dict) and isinstance(by_id.get("codex"),dict): group=by_id["codex"]
    if not isinstance(group,dict) or group.get("limitId") not in (None,"codex"): return []
    buckets=[]
    for key in ("primary","secondary"):
        row=group.get(key)
        if not isinstance(row,dict):continue
        n=row.get("usedPercent")
        if type(n) not in (int,float) or not 0<=n<=100:continue
        vals=[row.get("windowDurationMins"),row.get("resetsAt")]
        if any(v is not None and (type(v) is not int or v<0 or v>2**53-1) for v in vals):continue
        buckets.append({"bucket":key,"remaining_percent":100-n,"window_minutes":vals[0],"resets_at":vals[1]})
    return buckets
def collect(include_quota=False,include_agy_quota=False):
    rows=[]; timings={}
    for ident,(exe,auth) in COMMANDS.items():
        start=time.monotonic_ns(); path=shutil.which(exe)
        version=None; authenticated=None; buckets=[]; quota_source=None; timings[ident]={}
        # Refuse batch/shell wrappers on Windows; no shell=True.
        if path and not (os.name=="nt" and Path(path).suffix.lower() not in (".exe",".com")):
            code,raw,ms=call(path,("--version",));timings[ident]["version_ms"]=ms
            if code==0:
                m=re.fullmatch(rb"(?:codex-cli |claude-code |Claude Code |agy |gemini )?([0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}(?:-[a-z0-9.-]{1,30})?)(?: \(Claude Code\))?\s*",raw)
                if m: version=m.group(1).decode("ascii")
            if auth and version:
                code,raw,ms=call(path,auth);timings[ident]["auth_ms"]=ms
                if ident=="claude":
                    try:authenticated=parse_claude_auth(json.loads(raw)) if code==0 else None
                    except (ValueError,UnicodeDecodeError):authenticated=None
                elif ident=="codex" and code==0 and b"Logged in using ChatGPT" in raw:
                    authenticated=True
                # Antigravity login status output has not been verified; exit 0 alone
                # does not establish account authentication or subscription.
        if include_quota and ident=="codex" and authenticated is True and version:
            qstart=time.monotonic_ns(); buckets=codex_quota(path)
            timings[ident]["quota_ms"]=round((time.monotonic_ns()-qstart)/1e6,3)
            if buckets:quota_source="codex_app_server_rate_limits"
        if include_agy_quota and ident=="antigravity" and path and version:
            code,raw,ms=call(path,("usage","--json"));timings[ident]["quota_ms"]=ms
            if code==0:
                try:buckets=parse_agy_usage(json.loads(raw))
                except (ValueError,UnicodeDecodeError):buckets=[]
                if buckets:quota_source="agy_usage_json"
        timings[ident]["elapsed_ms"]=round((time.monotonic_ns()-start)/1e6,3)
        rows.append({"id":ident,"checked_at":int(time.time()),"installed":bool(path),
                     "version":version,"authenticated":authenticated,"source":SOURCES[ident],
                     "quota_source":quota_source,"quota_buckets":buckets,"official":None,
                     "authorized":None,"zero_cost":None,"capabilities":[],"permissions":[],"tools":[]})
    return rows,timings
def main():
    if len(set(sys.argv[1:]))!=len(sys.argv[1:]) or not set(sys.argv[1:])<={"--read-codex-quota","--read-agy-quota"}: raise SystemExit("Only --read-codex-quota and --read-agy-quota accepted")
    t=time.monotonic_ns(); start=int(time.time()); records,timings=collect("--read-codex-quota" in sys.argv[1:],"--read-agy-quota" in sys.argv[1:])
    out=run(NODE,{"records":records,"thresholds":{}})
    print(json.dumps({"probe_result":out,"probe_timing":{"started_at":start,"finished_at":int(time.time()),
          "wall_ms":round((time.monotonic_ns()-t)/1e6,3),"provider_elapsed":timings},
          "probe_model_calls":0,"task_model_calls":None},sort_keys=True))
if __name__=="__main__":main()
