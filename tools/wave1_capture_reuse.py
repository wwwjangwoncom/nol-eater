#!/usr/bin/env python3
"""Synthetic wave1 capture/reuse host. Stdlib only; drives nol.py via fixed subprocess."""
import argparse, contextlib, hashlib, json, os, re, subprocess, sys, time, math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODES = {"demo.add_one.v1": lambda v: v + 1, "demo.double.v1": lambda v: v * 2}
LIM = 10**6
HEX = re.compile(r"^[0-9a-f]{64}$")
NAME = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


class Fail(Exception):
    pass

class Hold(Fail):
    """Finite child did not yield a verified result; never retry automatically."""
    pass


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"))


def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def isint(x):
    return isinstance(x, int) and not isinstance(x, bool) and abs(x) <= LIM


def local_env():
    env={k:os.environ[k] for k in ("SystemRoot","WINDIR") if k in os.environ}
    env.update(PYTHONUTF8="1",PYTHONIOENCODING="utf-8")
    return env

def regular_ledger(path):
    if path.is_symlink() or getattr(path,"is_junction",lambda:False)():raise Fail("ledger link rejected")
    if path.exists() and (not path.is_file() or getattr(path.lstat(),"st_file_attributes",0)&1024):raise Fail("ledger reparse or nonregular rejected")
    return path

def cli(args, data=None, env=None, cwd=ROOT, *, _timeout=60):
    # Explicit fixed environment even when caller omits env; reject arbitrary keys.
    allowed=local_env()
    if env is not None: allowed={k:v for k,v in allowed.items() if k in env or k.startswith("PYTHON")}
    if not isinstance(_timeout,(int,float)) or not 0<_timeout<=60:raise Fail("invalid internal timeout")
    try:
        # subprocess.run kills and waits for the fixed direct child on expiry;
        # this local mock has no external transport or spawned descendants.
        r = subprocess.run([sys.executable, "-B", str(ROOT / "nol.py"), *args], input=data,
                           capture_output=True, text=True, encoding="utf8", timeout=_timeout, cwd=cwd, env=allowed, check=False)
    except subprocess.TimeoutExpired:
        raise Hold("CHILD_TIMEOUT") from None
    if r.returncode != 0:
        raise Hold("CHILD_FAILED_EXIT")
    try:
        return json.loads(r.stdout) if r.stdout.strip() else {}
    except ValueError:
        raise Fail("nol.py %s returned non-JSON" % args[0])


def plan_ok(p):
    if not isinstance(p, dict) or set(p) != {"node_id", "input", "expected"}:
        raise Fail("bad plan schema")
    n, i, e = p["node_id"], p["input"], p["expected"]
    if n not in NODES:
        raise Fail("node not allowlisted")
    if not isinstance(i, dict) or set(i) != {"version", "value"} or i["version"] != "1.0.0":
        raise Fail("bad input schema")
    v = i["value"]
    if not isint(v) or not isint(e) or e != NODES[n](v):
        raise Fail("expected fails independent oracle or bounds")
    return n, v, e


def inspect(n):
    o = cli(["inspect", n])
    s, v = o.get("source_sha256"), o.get("version")
    if not (isinstance(s, str) and HEX.match(s) and isinstance(v, str) and v):
        raise Fail("bad inspect result")
    return s, v


def execute(plan, env=None, cwd=ROOT):
    n, v, e = plan_ok(plan)
    s, ver = inspect(n)
    o = cli(["run", n, "--input", "-"], canon(plan["input"]), env, cwd)
    out = o.get("result",{}).get("value")
    if o.get("node_id") != n or o.get("result",{}).get("type") != "number" or type(out) not in (int,float) or not math.isfinite(out) or out != e or o.get("result_sha256") != sha(str(e)) or o.get("extra_llm_calls") != 0:
        raise Fail("run output failed validation")
    if inspect(n) != (s, ver): raise Fail("pin changed during execution")
    return s, ver, e


def check_receipt(k, r):
    keys = {"node_id", "version", "source_sha256", "value", "expected", "result_sha256",
            "extra_llm_calls", "evidence_sha256"}
    if not isinstance(r, dict) or set(r) != keys or r["node_id"] not in NODES or not isint(r["value"]):
        raise Fail("bad receipt")
    e = NODES[r["node_id"]](r["value"])
    body = {x: y for x, y in r.items() if x != "evidence_sha256"}
    if (k != "%s:%d" % (r["node_id"], r["value"]) or r["expected"] != e or r["result_sha256"] != sha(str(e))
            or r["extra_llm_calls"] != 0 or not isinstance(r["version"], str)
            or not HEX.match(str(r["source_sha256"])) or r["evidence_sha256"] != sha(canon(body))):
        raise Fail("receipt invariant violated")


def load(sd):
    p = sd / "state.json"
    if p.is_symlink(): raise Fail("state symlink rejected")
    if not p.exists():
        return {"receipts": {}, "links": {}, "graphs": {}}
    env = json.loads(p.read_text("utf-8"))
    if not isinstance(env, dict) or set(env) != {"sha256", "body"} or env["sha256"] != sha(canon(env["body"])):
        raise Fail("state envelope tampered")
    b = env["body"]
    if not isinstance(b, dict) or set(b) != {"receipts", "links", "graphs"}:
        raise Fail("bad state")
    for k, r in b["receipts"].items():
        check_receipt(k, r)
    for h, g in b["graphs"].items():
        if h != sha(canon(g)):
            raise Fail("graph hash mismatch")
    for l in b["links"].values():
        if l["version_sha256"] not in b["graphs"] or not isinstance(l["attached"], bool):
            raise Fail("bad link")
    return b


def save(sd, b):
    tmp = sd / "state.json.tmp"
    if tmp.is_symlink():raise Fail("temporary state symlink rejected")
    with tmp.open("x",encoding="utf-8") as f:
        f.write(canon({"sha256": sha(canon(b)), "body": b}));f.flush();os.fsync(f.fileno())
    os.replace(tmp, sd / "state.json")


@contextlib.contextmanager
def locked(sd):
    p, end = sd / "state.lock", time.monotonic() + 10
    while True:
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            if time.monotonic() > end:
                raise Fail("state lock busy")
            time.sleep(0.05)
    try:
        yield
    finally:
        os.close(fd)
        os.unlink(p)


def refs(b, h):
    return sum(1 for l in b["links"].values() if l["attached"] and l["version_sha256"] == h)


def capture(sd, plan):
    s, ver, e = execute(plan)
    n, v = plan["node_id"], plan["input"]["value"]
    r = {"node_id": n, "version": ver, "source_sha256": s, "value": v, "expected": e,
         "result_sha256": sha(str(e)), "extra_llm_calls": 0}
    r["evidence_sha256"] = sha(canon(r))
    slug = re.sub(r"[^a-z0-9]+", "-", ("%s-%s" % (n, v)).replace("-", "m").lower())
    rec = {"title": "wave1 synthetic capture", "domain": "synthetic", "slug": slug,
           "source_sha256": r["evidence_sha256"]}
    with locked(sd):
        b = load(sd)
        t14=cli(["universe.auto_capture.v1", "record", "--stdin", "--ledger", str(regular_ledger(sd / "capture.json"))], canon(rec))
        if t14.get("ok") is not True: raise Fail("capture ledger rejected")
        b["receipts"]["%s:%d" % (n, v)] = r
        save(sd, b)
    return {"status": "CAPTURED", "result_sha256": r["result_sha256"], "evidence_sha256": r["evidence_sha256"], "t14_ledger_sha256":t14["ledger_sha256"],"extra_llm_calls":0}


def reuse(sd, plan):
    n, v, e = plan_ok(plan)
    s, ver = inspect(n)
    r = load(sd)["receipts"].get("%s:%d" % (n, v))
    if r is None:
        raise Fail("no receipt (missing)")
    if (r["source_sha256"], r["version"]) != (s, ver):
        raise Fail("pin mismatch: source or version changed")
    t14=cli(["universe.auto_capture.v1","status","--ledger",str(regular_ledger(sd/"capture.json"))])
    ledger=json.loads(regular_ledger(sd/"capture.json").read_text("utf8"))
    if t14.get("ok") is not True or r["evidence_sha256"] not in {row["source_sha256"] for row in ledger.values()}:
        raise Fail("missing capture ledger evidence")
    pf=cli(["preflight","--workflow",canon({"signature":n,"completed_runs":1,"locale":"en"})])
    if pf.get("route")!="VERIFIED_REUSE" or pf.get("node_id")!=n or pf.get("extra_llm_calls")!=0:raise Fail("preflight rejected")
    if inspect(n)!=(s,ver):raise Fail("pin changed during reuse")
    return {"status": "HIT", "cache_hit": True, "output": e, "result_sha256": r["result_sha256"],
            "extra_llm_calls": 0}


def link(sd, p, upgrading=False):
    required={"project","group","nodes","edges"} | ({"expected_version_sha256"} if upgrading else set())
    if not isinstance(p, dict) or set(p) != required:
        raise Fail("bad link schema")
    pr, gr, nodes, edges = p["project"], p["group"], p["nodes"], p["edges"]
    if not (isinstance(pr, str) and NAME.match(pr) and isinstance(gr, str) and NAME.match(gr)):
        raise Fail("bad project/group")
    if not isinstance(nodes, list) or len(nodes) != 2 or set(nodes) != set(NODES):
        raise Fail("nodes must be the two allowlisted ids, no duplicates")
    if not isinstance(edges, list) or any(not isinstance(x, list) or len(x) != 2 or
                                          any(y not in nodes for y in x) for x in edges):
        raise Fail("dangling or malformed edge")
    if len({tuple(x) for x in edges}) != len(edges):
        raise Fail("duplicate edge")
    indeg = {n: 0 for n in nodes}
    for _, b in edges:
        indeg[b] += 1
    ready, order = sorted(n for n in indeg if not indeg[n]), []
    while ready:
        n = ready.pop(0)
        order.append(n)
        for a, b in edges:
            if a == n:
                indeg[b] -= 1
                if not indeg[b]:
                    ready.append(b)
        ready.sort()
    if len(order) != len(nodes):
        raise Fail("cycle detected")
    g = {"nodes": [dict(zip(("node_id", "source_sha256", "version"), (n, *inspect(n)))) for n in order],
         "edges": sorted(edges)}
    h = sha(canon(g))
    with locked(sd):
        b, key = load(sd), pr + "/" + gr
        previous=b["links"].get(key)
        if upgrading:
            if not previous or not previous["attached"] or previous["version_sha256"]!=p["expected_version_sha256"] or h==previous["version_sha256"]:
                raise Fail("upgrade requires attached exact old version and distinct new graph")
        elif previous and previous["version_sha256"] != h:
            raise Fail("graph changed for existing project/group")
        b["graphs"].setdefault(h, g)
        b["links"][key] = {"version_sha256": h, "attached": True}
        save(sd, b)
        out={"status":"UPGRADED" if upgrading else "LINKED","version_sha256":h,"refcount":refs(b,h)}
        if upgrading:out.update(previous_version_sha256=previous["version_sha256"],previous_refcount=refs(b,previous["version_sha256"]))
        return out

def upgrade(sd,p):
    return link(sd,p,True)


def detach(sd, p):
    if not isinstance(p, dict) or set(p) != {"project", "group"}:
        raise Fail("bad detach schema")
    if not all(type(p[k]) is str and NAME.fullmatch(p[k]) for k in ("project","group")): raise Fail("bad project/group")
    with locked(sd):
        b = load(sd)
        l = b["links"].get("%s/%s" % (p["project"], p["group"]))
        if not l or not l["attached"]:
            raise Fail("no attached link")
        l["attached"] = False
        save(sd, b)
        return {"status": "DETACHED", "version_sha256": l["version_sha256"],
                "refcount": refs(b, l["version_sha256"])}


def remote(sd, p):
    if not isinstance(p, dict) or set(p) != {"project", "group", "plan", "approved", "version_sha256"}:
        raise Fail("bad remote schema")
    if not all(type(p[k]) is str and NAME.fullmatch(p[k]) for k in ("project","group")): raise Fail("bad project/group")
    if p["approved"] is not True:
        raise Fail("remote not approved")
    # Serialize detach/upgrade with the local mock invocation only.
    with locked(sd):
        b = load(sd)
        l = b["links"].get("%s/%s" % (p["project"], p["group"]))
        if not l or not l["attached"]:
            raise Fail("link detached or missing: remote denied")
        if l["version_sha256"] != p["version_sha256"]:
            raise Fail("version mismatch")
        g = b["graphs"][l["version_sha256"]]
        n = plan_ok(p["plan"])[0]
        pins = {x["node_id"]: (x["source_sha256"], x["version"]) for x in g["nodes"]}
        if n not in pins or inspect(n) != pins[n]:
            raise Fail("node not in graph or pin changed")
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
        # Operator-owned synthetic host directory, no data copied into client state.
        host=sd/"mock-host"
        if not host.is_dir() or host.is_symlink() or getattr(host,"is_junction",lambda:False)():raise Fail("mock host unavailable")
        marker=host/"fixture.txt"
        if not marker.is_file() or marker.is_symlink():raise Fail("mock host fixture unavailable")
        before=hashlib.sha256(marker.read_bytes()).hexdigest()
        executed=execute(p["plan"],env,host)
        if executed[:2]!=pins[n] or inspect(n)!=pins[n]:raise Fail("mock pin changed during execution")
        if hashlib.sha256(marker.read_bytes()).hexdigest()!=before:raise Fail("mock host fixture changed")
        return {"status": "LOCAL_MOCK_REMOTE", "result_sha256": sha(str(p["plan"]["expected"])),
                "external_remote": "HOLD_EXTERNAL", "cached": False, "refcount": refs(b, l["version_sha256"]), "host_fixture_sha256":before,"materialized_bytes":0,"extra_llm_calls":0}


def status(sd, _=None):
    b = load(sd)
    member_counts={}
    for h,g in b["graphs"].items():
        for n in g["nodes"]:
            member=sha(canon(n))
            row=member_counts.setdefault(member,{"node":n,"refcount":0})
            row["refcount"]+=refs(b,h)
    return {"status": "OK", "receipts": sorted(b["receipts"]),
            "links": {k: dict(v) for k, v in sorted(b["links"].items())},
            "graph_refcounts": {h: refs(b, h) for h in sorted(b["graphs"])},
            "member_refcounts":member_counts}


CMDS = {"capture": capture, "reuse": reuse, "link": link, "upgrade": upgrade, "detach": detach, "remote": remote, "status": status}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--state-dir", required=True)
    ap.add_argument("cmd", choices=sorted(CMDS))
    a = ap.parse_args(argv)
    try:
        raw_sd=Path(a.state_dir)
        if raw_sd.is_symlink() or getattr(raw_sd,"is_junction",lambda:False)():raise Fail("state directory link rejected")
        sd = raw_sd.resolve()
        if not sd.is_dir():
            raise Fail("state-dir must be an existing directory")
        data = None
        if a.cmd != "status":
            raw = sys.stdin.read(65537)
            if len(raw) > 65536:
                raise Fail("stdin too large")
            data = json.loads(raw)
        print(json.dumps(CMDS[a.cmd](sd, data), sort_keys=True))
        return 0
    except Hold as x:
        print(json.dumps({"status":"HOLD","error":str(x),"retry_safe":False,"external_remote":"HOLD_EXTERNAL"}))
        return 1
    except (Fail, ValueError, KeyError, TypeError, OSError) as x:
        print(json.dumps({"status": "REJECT", "error": str(x)[:200]}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
