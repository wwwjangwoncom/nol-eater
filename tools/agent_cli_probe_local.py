#!/usr/bin/env python3
"""Fixed read-only discovery/status adapter. Never runs model tasks."""
import datetime, json, os, queue, re, shutil, subprocess, sys, threading, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"cli"))
from agent_cli_probe import NODE, run, SOURCES, parse_agy_usage, parse_claude_auth
from model_cli_router import _bounded_run, _safe_env
from model_catalog_discovery import discover_claude_catalog, merge_claude_candidates, validate_claude_auth
COMMANDS={"codex":("codex",("login","status")),"claude":("claude",("auth","status")),
          "antigravity":("agy",("login","--status")),"gemini":("gemini",None)}
METADATA_ARGS={("--version",),("login","status"),("auth","status"),("login","--status"),("usage","--json"),("usage",),("models",),("app-server","--stdio")}
def metadata_argv(path,args):
    """Only fixed metadata operations; no caller arguments, shell expressions or model prompts."""
    args=tuple(args)
    if args not in METADATA_ARGS: raise ValueError("unsupported metadata operation")
    p=Path(path)
    if not p.is_absolute():raise ValueError("untrusted CLI path")
    if os.name=="nt" and p.suffix.lower()==".cmd":
        # Standard installed npm launcher; all parameters are constants, and
        # refuse path characters which carry cmd.exe expansion/command syntax.
        if not re.fullmatch(r"[A-Za-z0-9_ .:/\\-]+",str(p)):raise ValueError("unsafe metadata launcher path")
        # Python/Windows launches a discovered .cmd shim via the native shell
        # semantics. The path and fixed metadata-only argv above admit no
        # shell metacharacters or untrusted input.
        return [str(p),*args]
    if os.name=="nt" and p.suffix.lower() not in (".exe",".com"):
        raise ValueError("unsupported metadata launcher")
    return [str(p),*args]

def call(path,args):
    start=time.monotonic_ns()
    try:
        p=_bounded_run(metadata_argv(path,args),stdin=subprocess.DEVNULL,env=_safe_env(),timeout=6,cwd=Path.home())
        raw=(p.stdout+'\n'+p.stderr).strip().encode() if tuple(args)==('login','status') else p.stdout.encode()
        if len(raw)>65536: return None,b"",round((time.monotonic_ns()-start)/1e6,3)
        return p.returncode,raw,round((time.monotonic_ns()-start)/1e6,3)
    except (OSError,ValueError,subprocess.SubprocessError):
        return None,b"",round((time.monotonic_ns()-start)/1e6,3)
def codex_metadata(path, include_models=False):
    """Only official account/model-list metadata; never starts a thread or inference turn."""
    proc=None; lines=queue.Queue(maxsize=32)
    try:
        proc=subprocess.Popen(metadata_argv(path,("app-server","--stdio")),stdin=subprocess.PIPE,stdout=subprocess.PIPE,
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
        if response(1) is None:return {"quota":[],"models":[]}
        send({"method":"initialized"})
        send({"id":2,"method":"account/rateLimits/read","params":{}})
        result=response(2)
        models=[]
        if include_models:
            send({"id":3,"method":"model/list","params":{"limit":100,"includeHidden":False}})
            models=parse_codex_models(response(3))
        return {"quota":parse_codex_quota(result),"models":models}
    except (OSError,ValueError,queue.Empty,TypeError):return {"quota":[],"models":[]}
    finally:
        if proc:
            try:
                proc.stdin.close()
                proc.wait(timeout=2)
            except (OSError,subprocess.TimeoutExpired):
                proc.kill()
                try:proc.wait(timeout=2)
                except subprocess.TimeoutExpired:pass
def codex_quota(path):
    return codex_metadata(path)["quota"]

def parse_codex_models(result):
    if not isinstance(result,dict) or result.get("nextCursor") not in (None,"") or not isinstance(result.get("data"),list):return []
    out=[]
    for row in result["data"]:
        if not isinstance(row,dict):return []
        ident=row.get("model",row.get("id"))
        if row.get("hidden") is True:continue
        if not isinstance(ident,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}",ident) or ident in out:return []
        out.append(ident)
    return sorted(out)

def parse_agy_models(raw):
    out=[]
    try:
        for line in raw.decode("utf8").splitlines():
            if line.strip()=="Fetching available models..." or not line.strip():continue
            fields=line.split("\t")
            if len(fields)!=2 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}",fields[0]) or fields[0] in out:return []
            out.append(fields[0])
    except UnicodeDecodeError:return []
    return sorted(out)

def parse_agy_usage_text(raw):
    groups={};seen=set()
    try:
        for line in raw.decode("utf8").splitlines():
            if not line.strip():continue
            f=line.split("\t")
            if len(f)!=4 or f[0] not in {"Gemini Models","Claude and GPT models"} or f[1] not in {"Weekly Limit Remaining","Five Hour Limit Remaining"} or not re.fullmatch(r"(?:100|[0-9]{1,2})%",f[2]):return {}
            if (f[0],f[1]) in seen:return {}
            seen.add((f[0],f[1]))
            reset=None
            if f[3]:
                dt=datetime.datetime.fromisoformat(f[3].replace("Z","+00:00"))
                if dt.tzinfo is None:return {}
                reset=int(dt.timestamp())
            groups.setdefault(f[0],[]).append({"remaining_percent":int(f[2][:-1]),"resets_at":reset,"window_minutes":10080 if f[1].startswith("Weekly") else 300})
    except (ValueError,OverflowError,UnicodeDecodeError):return {}
    return groups

def discover_model_roster(*, trusted_claude_proofs=None, catalog_fetch=None, catalog_cache=None,
                          claude_account_binding=None,claude_executable_binding=None,claude_proof_verifier=None):
    """Explicit read-only host discovery. No model call, billing approval, or dispatch."""
    rows=[]
    for provider,exe in (("codex","codex"),("claude","claude"),("antigravity","agy")):
        path=shutil.which(exe)
        row={"provider":provider,"observed_at":int(time.time()),"installed":bool(path),"version":None,"authenticated":None,"models":[],"quota_by_model":{},"quota_scope":"unverified"}
        if not path:rows.append(row);continue
        code,raw,_=call(path,("--version",))
        if code==0:
            m=re.fullmatch(rb"(?:codex-cli |claude-code |Claude Code |agy |gemini )?([0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}(?:-[a-z0-9.-]{1,30})?)(?: \(Claude Code\))?\s*",raw)
            if m:row["version"]=m.group(1).decode("ascii")
        if not row["version"]:rows.append(row);continue
        if provider=="claude":
            code,raw,_=call(path,("auth","status"))
            try:
                x=json.loads(raw)
                row["authenticated"] = validate_claude_auth(x) if code==0 else False
            except (ValueError,AttributeError,UnicodeDecodeError):row["authenticated"]=False
            # Official public announcements are candidates only, never inferred entitlement.
            catalog = discover_claude_catalog(row["version"],fetch=catalog_fetch,cache=catalog_cache)
            merged = merge_claude_candidates(catalog,row["authenticated"],trusted_claude_proofs,
                account_binding_sha256=claude_account_binding,executable_sha256=claude_executable_binding,verify_proof=claude_proof_verifier)
            row["catalog"] = {k:v for k,v in catalog.items() if k!="candidates"}
            row["model_candidates"] = merged["candidates"]
            row["models"] = merged["models"]
            row["model_list_source"] = "official_announcements_plus_explicit_host_proofs"
        elif provider=="codex":
            code,raw,_=call(path,("login","status"))
            row["authenticated"]=True if code==0 and b"Logged in using ChatGPT" in raw else None
            if row["authenticated"] is True:
                m=codex_metadata(path,include_models=True)
                row["models"]=m["models"]
                if {x.get("window_minutes") for x in m["quota"]}=={300,10080}:
                    row["quota_by_model"]={x:m["quota"] for x in row["models"]}
                    row["quota_scope"]="provider_shared_not_model_specific"
        else:
            code,raw,_=call(path,("models",));models=parse_agy_models(raw) if code==0 else []
            code,raw,_=call(path,("usage",));groups=parse_agy_usage_text(raw) if code==0 else {}
            row["models"]=models;row["authenticated"]=True if models and groups else None
            if row["authenticated"] is True:
                for model in models:
                    group="Gemini Models" if model.startswith("gemini-") else "Claude and GPT models" if model.startswith(("claude-","gpt-")) else None
                    windows=groups.get(group,[])
                    if {x["window_minutes"] for x in windows}=={300,10080}:row["quota_by_model"][model]=windows
                row["quota_scope"]="provider_shared_group_not_model_specific"
        if provider!="claude":
            row["model_list_source"] = "provider_cli_metadata"
            row["model_candidates"] = [{"model":m,"status":"PROVIDER_LISTED_NOT_RESERVED"} for m in row["models"]]
        row["observed_at"] = int(time.time())
        rows.append(row)
    return {"schema":"nol.live-model-roster.v1","checked_at":int(time.time()),"providers":rows,"metadata_only":True,"probe_model_calls":0,"paid_api_fallback":False}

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
    if sys.argv[1:]==["--model-roster"]:
        print(json.dumps(discover_model_roster(),sort_keys=True));return
    if len(set(sys.argv[1:]))!=len(sys.argv[1:]) or not set(sys.argv[1:])<={"--read-codex-quota","--read-agy-quota"}: raise SystemExit("Only --read-codex-quota, --read-agy-quota, or standalone --model-roster accepted")
    t=time.monotonic_ns(); start=int(time.time()); records,timings=collect("--read-codex-quota" in sys.argv[1:],"--read-agy-quota" in sys.argv[1:])
    out=run(NODE,{"records":records,"thresholds":{}})
    print(json.dumps({"probe_result":out,"probe_timing":{"started_at":start,"finished_at":int(time.time()),
          "wall_ms":round((time.monotonic_ns()-t)/1e6,3),"provider_elapsed":timings},
          "probe_model_calls":0,"task_model_calls":None},sort_keys=True))
if __name__=="__main__":main()
