"""NOL IDE Extension Center: two fixed bundled node clusters driven through the real plugin host CLI.

No installer: descriptors are compiled in, the host executable is the running interpreter,
the environment is scrubbed, and no user path/script/URL/download is ever accepted.
"""
from __future__ import annotations
import hashlib, importlib.util, json, os, re, subprocess, sys, tempfile, threading
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / "cli"
HOST = CLI / "plugin_host.py"
HOST_PIN = "e31ba4968e875db55941fc877179245d209735c70933af224df8cb5923f6a25c"
MANIFEST_PIN = "e6d46a38d3e87e841eb649e613e57bacd383c65e309fbc5485a9fa9a6fe6cd81"
def _pinned_module(name, path, pin):
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=pin:raise RuntimeError("extension host source pin mismatch")
    mod=importlib.util.module_from_spec(importlib.util.spec_from_file_location(name,path))
    exec(compile(raw,str(path),"exec"),mod.__dict__)
    return mod
_m=_pinned_module("nol_ext_manifest_view",CLI/"plugin_manifest.py",MANIFEST_PIN)
_host_module=_pinned_module("nol_ext_host",HOST,HOST_PIN)

INPUT_LIMIT = 16384
OUT_LIMIT = 1024 * 1024
ACTIONS = ("list", "connect", "verify", "run", "disconnect")
FMT, HASH = "local.json_format.v1", "local.text_sha256.v1"


class Rejected(ValueError):
    pass


def _cluster(cid, title, tools, impact):
    nodes = [{"id": f"{cid}.{n}", "tool_id": t, "tool_sha256": _m.sha(_m.TOOLS[t]), "capabilities": []}
             for n, t in tools]
    edges = [{"from": nodes[i]["id"], "to": nodes[i + 1]["id"]} for i in range(len(nodes) - 1)]
    body = {"format": "nol-node-cluster/1", "id": cid, "version": "1.0.0", "nodes": nodes, "edges": edges}
    return {"id": cid, "title": title, "impact": impact, "manifest": {**body, "signature": None},
            "pin": _m.sha(body), "grants": sorted({t for _, t in tools})}


CATALOG = {c["id"]: c for c in (
    _cluster("ext.json_sha", "JSON formatter then SHA-256", [("fmt", FMT), ("hash", HASH)],
             "Runs json.tool then SHA-256 on text you supply; no files, network or process grants beyond fixed adapters."),
    _cluster("ext.sha_only", "SHA-256 only", [("hash", HASH)],
             "Runs SHA-256 on text you supply; shares the identical SHA-256 tool descriptor with the other cluster."),
)}
FIXED_PINS={"ext.json_sha":"f1149e20611a30c3788effbbc3f9d3070832b5e22ccd6ba31a9c2944f65a20ce","ext.sha_only":"471b705f391b92be249525c5d1121db2b28f64c5dfe68465fbbdba862d4d24f3"}
if {k:v["pin"] for k,v in CATALOG.items()}!=FIXED_PINS:raise RuntimeError("bundled catalog pin mismatch")
SHARED_TOOL_SHA = _m.sha(_m.TOOLS[HASH])


def _exact(p, keys):
    if type(p) is not dict or set(p) != set(keys.split()):
        raise Rejected("unexpected or missing request fields")


def _ext(p):
    e = p.get("extension_id")
    if type(e) is not str or e not in CATALOG:
        raise Rejected("unknown bundled extension")
    return CATALOG[e]


def _pin(p, c):
    if type(p.get("pin")) is not str or p["pin"] != c["pin"]:
        raise Rejected("pin mismatch")


def _grants(p, c):
    g = p.get("grants")
    if type(g) is not list or not all(type(x) is str for x in g) or sorted(g) != c["grants"] or len(set(g)) != len(g):
        raise Rejected("grants must exactly match the declared permissions")


def _approved(p):
    if p.get("approved") is not True:
        raise Rejected("explicit approval required")


class ExtensionService:
    def __init__(self, state_dir):
        base=Path(state_dir).absolute();base.mkdir(parents=True,exist_ok=True)
        # Server creates and owns this private temporary state root. Resolve only trusted root.
        base=base.resolve(strict=True)
        self.root=base/"extension-host";self.root.mkdir(exist_ok=True)
        _host_module.safe_path(self.root,directory=True)
        self.lock = threading.Lock()

    # ---- host bridge ----
    def _host(self, *args, stdin_manifest=None, input_text=None):
        host_raw=HOST.read_bytes();manifest_raw=(CLI/"plugin_manifest.py").read_bytes()
        if hashlib.sha256(host_raw).hexdigest()!=HOST_PIN or hashlib.sha256(manifest_raw).hexdigest()!=MANIFEST_PIN:
            raise Rejected("host source pin mismatch")
        exe=Path(sys.executable).resolve(strict=True)
        env={k:os.environ[k] for k in ("SystemRoot","WINDIR") if k in os.environ}
        env.update({"PYTHONUTF8":"1","PYTHONIOENCODING":"utf-8"})
        with tempfile.TemporaryDirectory(prefix="nol-ext-stage-") as cwd:
            stage=Path(cwd).resolve(strict=True)
            staged_host=stage/"plugin_host.py";staged_host.write_bytes(host_raw)
            (stage/"plugin_manifest.py").write_bytes(manifest_raw)
            fixed_args=list(args)
            if stdin_manifest is not None:
                mp=stage/"manifest.json";mp.write_bytes(_m.canonical(stdin_manifest))
                fixed_args=[a if a!="@MANIFEST" else str(mp) for a in fixed_args]
            # Input is never exposed as process argv. Compile verified host bytes within the
            # isolated child; the host itself checks its adjacent validator before executing.
            child = """
import hashlib,sys,json,argparse,pathlib
p=pathlib.Path(sys.argv[1]);raw=p.read_bytes()
if hashlib.sha256(raw).hexdigest()!=sys.argv[2]:raise SystemExit(2)
req=json.loads(sys.stdin.buffer.read(65537).decode("utf8"))
ns={"__file__":str(p),"__name__":"nol_extension_host"}
exec(compile(raw,str(p),"exec"),ns)
args=req["argv"]
if req["input_text"] is not None:args.append("--input-text="+req["input_text"])
raise SystemExit(ns["main"](args))
"""
            payload=json.dumps({"argv":["--state-dir",str(self.root),*fixed_args],"input_text":input_text},ensure_ascii=False).encode("utf8")
            try:
                p=subprocess.run([str(exe),"-I","-B","-c",child,str(staged_host),HOST_PIN],cwd=stage,input=payload,stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE,env=env,shell=False,close_fds=True,timeout=30,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            except (OSError,subprocess.SubprocessError):raise Rejected("host unavailable")
        if p.returncode or len(p.stdout) > OUT_LIMIT:
            raise Rejected("host rejected the operation")
        try:
            r = json.loads(p.stdout.decode("utf-8"))
        except ValueError:
            raise Rejected("host returned invalid output")
        if type(r) is not dict or r.get("status") == "HOLD":
            raise Rejected("host rejected the operation")
        return r

    def _state(self):
        return {c["cluster_id"]: c for c in self._host("list")["clusters"]}

    # ---- views ----
    def _view(self, c, st):
        s = st.get(c["id"])
        if s is not None and (s.get("manifest_sha256")!=c["pin"] or sorted(s.get("grants",[]))!=c["grants"]):raise Rejected("stored extension does not match bundled pin or grants")
        return {"extension_id": c["id"], "title": c["title"], "version": c["manifest"]["version"], "pin": c["pin"],
                "source": "bundled-local (fixed descriptor; no download)", "host_source_sha256": HOST_PIN, "manifest_validator_sha256": MANIFEST_PIN, "attachment_scope": "IDE session", "trust": "unsigned-local-pinned", "permissions": c["grants"],
                "impact": c["impact"], "node_ids": [n["id"] for n in c["manifest"]["nodes"]],
                "tool_sha256": [n["tool_sha256"] for n in c["manifest"]["nodes"]],
                "shared_tool_sha256": SHARED_TOOL_SHA,
                "state": "absent" if s is None else ("attached" if s["attached"] else "detached")}

    def _listing(self):
        st = self._state()
        return {"status": "OK", "extensions": [self._view(c, st) for c in CATALOG.values()],
                "extra_llm_calls": 0, "external_network_calls": 0}

    # ---- actions ----
    def _do(self, action, p):
        if action not in ACTIONS:
            raise Rejected("unknown action")
        if action == "list":
            _exact(p, "")
            return self._listing()
        if action == "connect":
            _exact(p, "extension_id pin grants approved")
            c = _ext(p); _pin(p, c); _grants(p, c); _approved(p)
            r = self._host("attach", "--manifest", "@MANIFEST", "--pin", c["pin"], "--trust-unsigned-local",
                           *[a for g in c["grants"] for a in ("--grant", g)], stdin_manifest=c["manifest"])
            return {"status": "OK", "result": r["status"], "extension_id": c["id"], "pin": c["pin"],
                    "receipt": r["lifecycle_receipt"], "store_sha256": r["store_sha256"]}
        if action == "verify":
            _exact(p, "extension_id pin")
            c = _ext(p); _pin(p, c)
            r = self._host("verify", c["id"], "--pin", c["pin"])
            return {"status": "OK", "extension_id": c["id"], "pin": c["pin"], "attached": r["attached"],
                    "manifest_sha256": r["cluster"]["manifest_sha256"], "node_ids": r["cluster"]["node_ids"],
                    "verified_signature": r["cluster"]["verified_signature"]}
        if action == "run":
            _exact(p, "extension_id pin grants approved input_text")
            c = _ext(p); _pin(p, c); _grants(p, c); _approved(p)
            t = p["input_text"]
            if type(t) is not str or len(t.encode("utf-8", "strict")) > INPUT_LIMIT:
                raise Rejected("input_text must be text within the size limit")
            r=self._host("run",c["id"],"--pin",c["pin"],*[a for g in c["grants"] for a in ("--grant",g)],input_text=t)
            if r.get("status")!="executed" or not r.get("receipts") or any(x.get("exit_code")!=0 for x in r["receipts"]):raise Rejected("execution receipt invalid")
            return {"status": "OK", "extension_id": c["id"], "pin": c["pin"], "output": r["output"],
                    "output_sha256": r["output_sha256"], "extra_llm_calls": 0, "external_network_calls": 0,
                    "receipts": [{k: x[k] for k in ("node_id", "tool_id", "tool_sha256", "input_sha256",
                                                    "output_sha256", "exit_code")} for x in r["receipts"]]}
        _exact(p, "extension_id pin approved")
        c = _ext(p); _pin(p, c); _approved(p)
        r = self._host("detach", c["id"], "--pin", c["pin"])
        return {"status": "OK", "result": r["status"], "extension_id": c["id"], "pin": c["pin"],
                "receipt": r["lifecycle_receipt"], "store_sha256": r["store_sha256"],
                "retained": True}

    def dispatch(self, action, payload):
        with self.lock:
            try:
                return self._do(action, payload)
            except Rejected as e:
                return {"status": "REJECT", "reason": str(e), "extra_llm_calls": 0}
            except (ValueError, TypeError, KeyError, UnicodeError, OSError, subprocess.SubprocessError):
                return {"status": "REJECT", "reason": "invalid request", "extra_llm_calls": 0}
