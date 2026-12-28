"""Host adapter for local, explicitly trusted NOL graph clusters.

No manifest-selected commands, network, files, arbitrary environment or shell.
The host's installed Python/stdlib and repo source are trusted. This is not an
OS sandbox nor proof against a malicious same-user process replacing trusted code.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time

# Import only adjacent pinned source, never a module from caller CWD/PYTHONPATH.
import importlib.util
MANIFEST_FILE = Path(__file__).resolve().with_name("plugin_manifest.py")
MANIFEST_PIN = "e6d46a38d3e87e841eb649e613e57bacd383c65e309fbc5485a9fa9a6fe6cd81"
raw = MANIFEST_FILE.read_bytes()
if hashlib.sha256(raw).hexdigest() != MANIFEST_PIN:
    raise RuntimeError("manifest validator integrity mismatch")
m = importlib.util.module_from_spec(importlib.util.spec_from_file_location("nol_plugin_manifest_pinned", MANIFEST_FILE))
exec(compile(raw, str(MANIFEST_FILE), "exec"), m.__dict__)

LIMIT = 1024*1024
INPUT_LIMIT = 16384
STATE_FILE = "node-clusters.json"
LOCK_FILE = ".node-clusters.lock"


def safe_path(p, directory=False):
    p = Path(p).absolute()
    # Reject UNC, device paths, traversal components and NTFS alternate streams.
    if ".." in Path(p).parts or (os.name == "nt" and (str(p).startswith("\\\\")
            or any(":" in v for v in p.parts[1:]))):
        raise ValueError("unsafe path")
    for q in [*reversed(p.parents), p]:
        s = q.lstat()
        if stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & 0x400:
            raise ValueError("symlink or reparse point rejected")
    s = p.lstat()
    if directory:
        if not stat.S_ISDIR(s.st_mode):
            raise ValueError("state directory required")
    elif not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
        raise ValueError("regular single-link file required")
    return p


def no_duplicates(items):
    result = {}
    for k,v in items:
        if k in result:
            raise ValueError("duplicate JSON key")
        result[k] = v
    return result


def parse(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=no_duplicates,
                      parse_constant=lambda x: (_ for _ in ()).throw(ValueError("invalid JSON constant")))


def read(p):
    p = safe_path(p)
    with p.open("rb") as f:
        b = f.read(LIMIT+1)
    if len(b) > LIMIT:
        raise ValueError("file too large")
    return parse(b)


def record(manifest, trust, grants, attached=True):
    result = m.validate(manifest, trust, grants)
    m.require(type(attached) is bool, "invalid attachment state")
    body = {"manifest": manifest, "trust": trust, "grants": sorted(grants), "attached": attached}
    return {**body, "record_sha256": m.sha(body)}, result


def check_record(r):
    m.exact(r, "manifest trust grants attached record_sha256")
    expected, result = record(r["manifest"], r["trust"], r["grants"], r["attached"])
    if r != expected:
        raise ValueError("stored record integrity mismatch")
    return result


def state(root):
    p = root / STATE_FILE
    # lexists also notices broken links.
    if not os.path.lexists(p):
        return {"format": "nol-plugin-store/1", "clusters": {}}
    s = read(p)
    m.exact(s, "format clusters")
    m.require(s["format"] == "nol-plugin-store/1" and type(s["clusters"]) is dict
              and len(s["clusters"]) <= 64, "invalid cluster store")
    seen = set()
    for k,r in s["clusters"].items():
        d = check_record(r)
        m.require(d["cluster_id"] == k and not seen.intersection(d["node_ids"]), "duplicate stable ID in store")
        seen.update(d["node_ids"])
    return s


def save(root, s):
    data = m.canonical(s)
    if len(data) > LIMIT:
        raise ValueError("state too large")
    target = root / STATE_FILE
    if os.path.lexists(target):
        safe_path(target)
    fd, name = tempfile.mkstemp(prefix=".cluster-stage-", dir=root)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        # Single atomic commit; if replacement fails prior state remains unchanged.
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)


class Lock:
    def __init__(self, root):
        self.path = root / LOCK_FILE
    def __enter__(self):
        self.fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        return self
    def __exit__(self, *args):
        os.close(self.fd)
        self.path.unlink()


def execute(result, text, grants):
    # Run permission is separate from attach permission; exact grants every run.
    if sorted(grants) != result["grants"]:
        raise ValueError("explicit execution grants required")
    raw = text.encode("utf-8")
    if len(raw) > INPUT_LIMIT:
        raise ValueError("input too large")
    receipts = []
    trusted_exe = Path(sys.executable).resolve(strict=True)
    # Never inherit credentials, user import paths or command search path.
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    with tempfile.TemporaryDirectory(prefix="nol-cluster-run-") as cwd:
        for n in result["nodes"]:
            command = m.TOOLS[n["tool_id"]]["command"]
            if n["tool_id"] == "local.json_format.v1":
                # Bound formatter expansion before spawning the known stdlib adapter.
                obj = parse(raw)
                stack = [(obj,0)]
                count = 0
                while stack:
                    item, depth = stack.pop(); count += 1
                    if depth > 32 or count > 8192:
                        raise ValueError("JSON complexity exceeds host policy")
                    if isinstance(item,dict): stack.extend((x,depth+1) for x in item.values())
                    elif isinstance(item,list): stack.extend((x,depth+1) for x in item)
            t = time.perf_counter()
            p = subprocess.run([str(trusted_exe), *command], input=raw, cwd=cwd,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                               shell=False, close_fds=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if p.returncode or len(p.stdout) > LIMIT or len(p.stderr) > LIMIT:
                raise ValueError("allowlisted tool failed or output too large")
            receipts.append({"node_id": n["id"], "tool_id": n["tool_id"], "tool_sha256": n["tool_sha256"],
                             "input_sha256": hashlib.sha256(raw).hexdigest(),
                             "output_sha256": hashlib.sha256(p.stdout).hexdigest(),
                             "wall_ms": round((time.perf_counter()-t)*1000,3), "exit_code": p.returncode})
            raw = p.stdout
    return {"output": raw.decode("utf-8"), "output_sha256": hashlib.sha256(raw).hexdigest(),
            "receipts": receipts, "extra_llm_calls": 0, "external_network_calls": 0,
            "execution_mode": "fixed_host_cli"}


def entry(args):
    root = safe_path(args.state_dir, directory=True)
    if args.action in ("add", "remove", "attach", "detach"):
        with Lock(root):
            s = state(root)
            previous_sha = m.sha(s)
            if args.action in ("add", "attach"):
                manifest = read(args.manifest)
                mode = "unsigned-local-pinned" if args.trust_unsigned_local else "ed25519-pinned"
                trust = {"mode": mode, "manifest_sha256": args.pin, "public_key": args.signer}
                r,d = record(manifest, trust, args.grant)
                key = d["cluster_id"]
                if key in s["clusters"]:
                    prior = s["clusters"][key]
                    if any(prior[k] != r[k] for k in ("manifest","trust","grants")):
                        raise ValueError("cluster ID immutable; new version requires new stable ID")
                    if prior["attached"]:
                        return {"status": "already_attached", "cluster": d, "store_sha256": previous_sha, "extra_llm_calls": 0}
                    s["clusters"][key] = r
                    save(root,s)
                    return {"status":"reused","cluster":d,"previous_store_sha256":previous_sha,
                            "store_sha256":m.sha(s),"lifecycle_receipt":m.lifecycle_receipt(d,"reuse"),"extra_llm_calls":0}
                all_ids = {n for x in s["clusters"].values() for n in check_record(x)["node_ids"]}
                if all_ids.intersection(d["node_ids"]) or len(s["clusters"]) >= 64:
                    raise ValueError("stable ID collision or store full")
                s["clusters"][key] = r
                save(root,s)
                return {"status":"attached","cluster":d,"previous_store_sha256":previous_sha,
                        "store_sha256":m.sha(s),"lifecycle_receipt":m.lifecycle_receipt(d,"attach"),"extra_llm_calls":0}
            key = m.identifier(args.id)
            if key not in s["clusters"]:
                raise ValueError("cluster not attached")
            d = check_record(s["clusters"][key])
            if args.pin != d["manifest_sha256"]:
                raise ValueError("detach pin mismatch")
            prior = s["clusters"][key]
            if not prior["attached"]:
                raise ValueError("cluster already detached")
            # Remove from active graph, retain immutable trust/content for exact reuse.
            s["clusters"][key], _ = record(prior["manifest"],prior["trust"],prior["grants"],False)
            save(root,s)
            return {"status":"detached","cluster_id":key,"previous_store_sha256":previous_sha,
                    "store_sha256":m.sha(s),"lifecycle_receipt":m.lifecycle_receipt(d,"detach"),"extra_llm_calls":0}
    s = state(root)
    if args.action == "list":
        return {"status":"verified","clusters":[{**check_record(s["clusters"][k]),"attached":s["clusters"][k]["attached"]} for k in sorted(s["clusters"])],
                "store_sha256":m.sha(s),"extra_llm_calls":0}
    key = m.identifier(args.id)
    if key not in s["clusters"]:
        raise ValueError("cluster not attached")
    d = check_record(s["clusters"][key])
    if args.pin != d["manifest_sha256"]:
        raise ValueError("current cluster pin mismatch")
    if args.action == "verify":
        return {"status":"verified","cluster":d,"attached":s["clusters"][key]["attached"],"extra_llm_calls":0}
    if not s["clusters"][key]["attached"]:
        raise ValueError("detached cluster cannot execute")
    return {"status":"executed","cluster_id":key,"manifest_sha256":d["manifest_sha256"],
            **execute(d,args.input_text,args.grant)}


def main(argv=None):
    p = argparse.ArgumentParser(description="NOL local tool node-cluster attach/detach host")
    p.add_argument("--state-dir", required=True)
    commands = p.add_subparsers(dest="action",required=True)
    for action in ("add","attach"):
        a=commands.add_parser(action)
        a.add_argument("--manifest",required=True)
        a.add_argument("--pin",required=True)
        g=a.add_mutually_exclusive_group(required=True)
        g.add_argument("--trust-unsigned-local",action="store_true")
        g.add_argument("--signer")
        a.add_argument("--grant",action="append",required=True)
    commands.add_parser("list")
    for action in ("verify","remove","detach","run"):
        a=commands.add_parser(action)
        a.add_argument("id")
        a.add_argument("--pin",required=True)
        if action=="run":
            a.add_argument("--input-text",required=True)
            a.add_argument("--grant",action="append",required=True)
    args=p.parse_args(argv)
    try:
        result=entry(args)
        print(m.canonical(result).decode("utf-8"))
        return 0
    except (OSError,ValueError,TypeError,UnicodeError,subprocess.SubprocessError,RecursionError):
        # Avoid leaking paths, contents, subprocess stderr, or inherited data.
        print('{"status":"HOLD","error":"local cluster operation rejected; no fallback execution","extra_llm_calls":0}')
        return 1


if __name__=="__main__":
    raise SystemExit(main())
