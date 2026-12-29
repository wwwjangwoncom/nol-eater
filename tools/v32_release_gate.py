"""V3.2 release gate: fresh receipt generation and independent verification.

Read-only with respect to code: historical gates (v2 p15, v3 p15/p20, v3.1 preflight) are
executed as-is, never edited or weakened. Verdicts:
  PASS  every gate ran and passed, legacy refs resolve, redistribution rights are established
  HOLD  nothing failed, but proof is unavailable (missing legacy ref, OS limit, rights not cleared)
  FAIL  a gate failed/errored
Uncommitted tracked changes, untracked files outside --evidence-dir, changed protected bytes
or a tree mutated by a gate make `generate` raise (no receipt). No network, no push.
"""
import argparse, hashlib, json, os, pathlib, platform, re, subprocess, sys, time
from collections import namedtuple

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCHEMA = "nol-v32-release-receipt/1"
BASELINE = BASE = "c0539dbf803005da9cce8789d57559150e3b99a4"  # exact pre-upgrade public ancestor
# Original refs are NOT available in this clone and are never invented: probed at run time.
LEGACY_REFS = ("b705c2e", "468f69d")
PROTECTED = ("03b", "verified-03b", "NOL_TASK", "src/grader", "frontend")
PINNED = (
    ("src/grader/grader_worker.mjs","16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208"),
    ("fixtures/patec_1000.jsonl","172d82114a9623e3a09ba9e298c83ba85354ec70c28fad9aa70beecfce60d570"),
    ("fixtures/gold.jsonl","ede1a70e7d35a30b5665225cf6bf860687f70a566ee65dd9c0e99884be536726"),
    ("tests/fixtures/v3_regression_entrypoints.json","957fa750f6b7ba17fd025e15a746e7fb42fb0fb6df24041cf5b0a31e45f8d5ba"),
)
GEOMETRY_SOURCE = "src/engine/nol_geo_native.rs"
RIGHTS_FILE = "src/engine/NATIVE_GEOMETRY_SOURCE_ORIGIN.md"
RIGHTS_HOLD = "PUBLIC RELEASE HOLD"
RIGHTS_OK = "Redistribution-Rights: CONFIRMED"
SLACK_NS = 2_000_000_000
TIMEOUT_S = 1800
RAN = ("PASS", "FAIL", "ERROR")
SKIPPED = ("SKIPPED_OS", "SKIPPED_LEGACY_REF")
ENV_KEEP = ("PATH", "SYSTEMROOT", "SystemDrive", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "HOME",
            "USERPROFILE", "LOCALAPPDATA", "CARGO_HOME", "RUSTUP_HOME", "LANG", "LC_ALL", "NOL_V31_NATIVE_DIR",
            "NOL_V31_CPP_DIR", "NOL_BACKEND")

Gate = namedtuple("Gate", "id args os ref")  # args follow the interpreter; os/ref None = unrestricted
Policy = namedtuple("Policy", "baseline base protected legacy_refs rights_file gates pins", defaults=((),))
# Execute the original p15 function directly with a temp directory: no mutation of historical
# verification receipts. The original legacy CLI remains unchanged; unavailable refs are HOLD.
PHASE15 = ("-c", "import json,tempfile,pathlib; from v3.verify import p15; d=tempfile.TemporaryDirectory(); print(json.dumps(p15(pathlib.Path(d.name)),sort_keys=True)); d.cleanup()")
MIGRATION_V3 = ("-c", "import runpy; runpy.run_path('tests/test_v31_contracts_4lang.py')['test_migration']()")
GATES = (
    Gate("v31-release-unit", ("tests/test_v31_release_preflight.py",), None, None),
    Gate("v31-transaction", ("tests/test_v31_durable_transaction.py",), None, None),
    Gate("v31-provenance", ("tests/test_v31_provenance_audit_transaction.py",), None, None),
    Gate("v32-unit", ("tests/test_v32_release_gate.py",), None, None),
    Gate("v3-contract-migration", MIGRATION_V3, None, None),
    Gate("v31-contracts-4lang", ("tests/test_v31_contracts_4lang.py",), ("windows",), None),
    Gate("v3-p15", PHASE15, ("windows",), None),
    Gate("v2-p15", ("tests/v2_verify.py", "15"), ("windows",), "b705c2e"),
    Gate("v3-p20", ("-m", "v3.verify", "20"), ("windows",), "468f69d"),
)
POLICY = Policy(BASELINE, BASE, PROTECTED, LEGACY_REFS, RIGHTS_FILE, GATES, PINNED)
HEX40, HEX64 = re.compile(r"[0-9a-f]{40}\Z"), re.compile(r"[0-9a-f]{64}\Z")


class GateError(ValueError):
    pass


def need(cond, msg):
    if not cond:
        raise GateError(msg)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def git(root, *args):
    p = subprocess.run(["git", *args], cwd=root, capture_output=True)
    return p


def git_ok(root, *args):
    p = git(root, *args)
    need(p.returncode == 0, "GIT_FAILED:" + " ".join(args[:2]))
    return p.stdout


def child_env():
    env = {k: os.environ[k] for k in ENV_KEEP if k in os.environ}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHON"] = sys.executable
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["CARGO_NET_OFFLINE"] = "true"
    return env


def run_cmd(argv, root):
    t = time.perf_counter_ns()
    try:
        p = subprocess.run(argv, cwd=root, capture_output=True, timeout=TIMEOUT_S, env=child_env())
        rc, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        rc, out, err = -1, e.stdout or b"", (e.stderr or b"") + b"\nTIMEOUT"
    except OSError as e:
        rc, out, err = -1, b"", repr(e).encode()
    return rc, out, err, max(1, time.perf_counter_ns() - t)


def norm_evidence(root, ev, policy):
    p = pathlib.PurePosixPath(ev) if isinstance(ev, str) else None
    need(p is not None and ev and p.parts and "\\" not in ev and ":" not in ev and not p.is_absolute()
         and ".." not in p.parts and "." not in p.parts and p.parts[0] != ".git", "BAD_EVIDENCE_DIR")
    candidate = root.joinpath(*p.parts)
    need(candidate.resolve().is_relative_to(root.resolve()), "EVIDENCE_DIR_ESCAPES_ROOT")
    for component in (candidate,*candidate.parents):
        if component == root: break
        need(not component.is_symlink() and not getattr(component,"is_junction",lambda:False)(), "EVIDENCE_DIR_REPARSE")
    for x in (*policy.protected, *(n for n,_ in policy.pins)):
        q = pathlib.PurePosixPath(x)
        need(not (p == q or q in p.parents or p in q.parents), "EVIDENCE_DIR_OVERLAPS_PROTECTED")
    need(not git_ok(root, "ls-files", "-z", "--", p.as_posix()), "EVIDENCE_DIR_HAS_TRACKED_FILES")
    return p.as_posix()


def check_clean(root, ev):
    out = git_ok(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    bad = []
    for e in out.split(b"\0"):
        if not e:
            continue
        path = e[3:].decode("utf-8", "surrogateescape")
        if e[:2] == b"??" and path.startswith(ev + "/"):
            continue
        bad.append(path)
    ignored=git_ok(root,"ls-files","--others","--ignored","--exclude-standard","-z")
    bad.extend(x.decode("utf8","surrogateescape") for x in ignored.split(b"\0") if x and not x.decode("utf8","surrogateescape").startswith(ev+"/"))
    need(not bad, "DIRTY_TREE:" + ",".join(sorted(bad)[:10]))


def bind(root, policy):
    for c in (policy.baseline, policy.base):
        need(HEX40.fullmatch(c) and git(root, "cat-file", "-e", c + "^{commit}").returncode == 0, "PINNED_COMMIT_MISSING")
    head = git_ok(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    tree = git_ok(root, "rev-parse", "--verify", "HEAD^{tree}").decode().strip()
    for a, b in ((policy.base, policy.baseline), (policy.baseline, head)):
        need(git(root, "merge-base", "--is-ancestor", a, b).returncode == 0, "NOT_DESCENDANT:" + a[:7])
    return head, tree


def protected_files(root, policy):
    """Raw-byte compare against the base commit; no newline/text normalisation anywhere."""
    names = lambda rev: sorted(x.decode("utf-8") for x in git_ok(root, "ls-tree", "-r", "--name-only", "-z", rev,
                                                                   "--", *policy.protected).split(b"\0") if x)
    base_names = names(policy.base)
    need(base_names == names("HEAD"), "PROTECTED_FILESET_CHANGED")
    rows = []
    for n in base_names:
        raw = git_ok(root, "cat-file", "blob", policy.base + ":" + n)
        f = root.joinpath(*n.split("/"))
        need(f.is_file() and f.read_bytes() == raw, "PROTECTED_RAW_BYTES_CHANGED:" + n)
        rows.append(dict(path=n, sha256=sha(raw), size=len(raw)))
    for name,digest in policy.pins:
        f=root.joinpath(*name.split("/"))
        need(f.is_file() and not f.is_symlink() and sha(f.read_bytes())==digest, "PINNED_FILE_CHANGED:"+name)
        if name.endswith("v3_regression_entrypoints.json"):
            m=load_json(f.read_bytes())
            paths=m.get("entrypoints")
            need(isinstance(paths,list) and len(paths)==74 and len(set(paths))==74 and all(isinstance(x,str) and root.joinpath(*x.split("/")).is_file() for x in paths),"BASELINE_74_MISSING")
        if name not in base_names: rows.append(dict(path=name,sha256=digest,size=f.stat().st_size))
    return sorted(rows,key=lambda x:x["path"])


def legacy_probes(root, policy):
    rows = []
    for ref in policy.legacy_refs:
        argv = ["git", "cat-file", "-e", ref + "^{commit}"]
        rc, _, _, dur = run_cmd(argv, root)
        rows.append(dict(ref=ref, argv=argv, returncode=rc, available=rc == 0, duration_ns=dur))
    return rows


def rights_status(root, policy):
    f = root.joinpath(*policy.rights_file.split("/"))
    geometry=root.joinpath(*GEOMETRY_SOURCE.split("/"))
    # Public candidate may proceed on the narrower rights scope ONLY by omitting
    # the privately restored geometry blob and its internal origin note altogether.
    # An editable text marker is not independent evidence of a license grant.
    data=f.read_bytes() if f.is_file() else b""
    return dict(file=policy.rights_file,sha256=sha(data),cleared=not f.exists() and not geometry.exists())


def os_name():
    return platform.system().lower()


def planned_argv(gate):
    return [sys.executable, *gate.args]


def run_gate(root, gate, run_rel, available, system):
    rec = dict(id=gate.id, argv=planned_argv(gate), status="PASS", returncode=None, stdout_sha256=None,
               stderr_sha256=None, duration_ns=0, artifacts=[])
    if gate.os and system not in gate.os:
        rec["status"] = "SKIPPED_OS"
    elif gate.ref and not available.get(gate.ref):
        rec["status"] = "SKIPPED_LEGACY_REF"
    else:
        rc, out, err, dur = run_cmd(rec["argv"], root)
        rec.update(returncode=rc, stdout_sha256=sha(out), stderr_sha256=sha(err), duration_ns=dur,
                   status="PASS" if rc == 0 else ("ERROR" if rc == -1 else "FAIL"))
        for suffix, data in (("stdout", out), ("stderr", err)):
            rel = f"{run_rel}/{gate.id}.{suffix}"
            root.joinpath(*rel.split("/")).write_bytes(data)
            rec["artifacts"].append(dict(path=rel, sha256=sha(data)))
    return rec


def judge(r):
    reasons, fail = [], False
    for g in r["gates"]:
        if g["status"] in ("FAIL", "ERROR"):
            fail = True
        elif g["status"] == "SKIPPED_OS":
            reasons.append("OS_LIMIT:" + g["id"])
        elif g["status"] == "SKIPPED_LEGACY_REF":
            reasons.append("LEGACY_PROOF_NOT_RUN:" + g["id"])
    reasons += ["LEGACY_REF_MISSING:" + x["ref"] for x in r["legacy_refs"] if not x["available"]]
    if not r["rights"]["cleared"]:
        reasons.append("REDISTRIBUTION_RIGHTS_NOT_ESTABLISHED")
    return ("FAIL" if fail else "HOLD" if reasons else "PASS"), sorted(set(reasons))


def canonical(r):
    return (json.dumps(r, sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")


def generate(root, evidence_dir, policy=POLICY):
    root = pathlib.Path(root).resolve()
    ev = norm_evidence(root, evidence_dir, policy)
    started = time.time_ns()
    check_clean(root, ev)
    head, tree = bind(root, policy)
    protected = protected_files(root, policy)
    legacy = legacy_probes(root, policy)
    rights = rights_status(root, policy)
    run_rel = f"{ev}/{head[:12]}"
    root.joinpath(*run_rel.split("/")).mkdir(parents=True, exist_ok=False)
    available = {x["ref"]: x["available"] for x in legacy}
    gates = [run_gate(root, g, run_rel, available, os_name()) for g in policy.gates]
    check_clean(root, ev)  # a gate that rewrote tracked/untracked files invalidates the run
    need(bind(root,policy)==(head,tree),"CANDIDATE_CHANGED_DURING_RUN")
    need(protected_files(root,policy)==protected,"PROTECTED_CHANGED_DURING_RUN")
    r = dict(schema=SCHEMA, baseline_commit=policy.baseline, base_commit=policy.base, candidate_commit=head,
             candidate_tree=tree, evidence_dir=ev, os=os_name(), python=platform.python_version(),
             started_ns=started, completed_ns=0, protected=protected, legacy_refs=legacy, rights=rights, gates=gates)
    r["verdict"], r["hold_reasons"] = judge(r)
    r["completed_ns"] = time.time_ns()
    data = canonical(r)
    root.joinpath(*run_rel.split("/"), "receipt.json").write_bytes(data)
    return dict(verdict=r["verdict"], hold_reasons=r["hold_reasons"], receipt=f"{run_rel}/receipt.json",
                receipt_sha256=sha(data))


# ---------------------------------------------------------------- verification

def load_json(data):
    def pairs(p):
        d = dict(p)
        need(len(d) == len(p), "DUPLICATE_JSON_KEY")
        return d
    def bad(_):
        raise GateError("NONFINITE_JSON")
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=pairs, parse_constant=bad)
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise GateError("BAD_JSON") from e


def is_int(x):
    return type(x) is int


def validate_schema(r, policy):
    top = {"schema", "baseline_commit", "base_commit", "candidate_commit", "candidate_tree", "evidence_dir", "os",
           "python", "started_ns", "completed_ns", "protected", "legacy_refs", "rights", "gates", "verdict",
           "hold_reasons"}
    need(isinstance(r, dict) and set(r) == top and r["schema"] == SCHEMA, "SCHEMA_KEYS")
    for k in ("baseline_commit", "base_commit", "candidate_commit", "candidate_tree"):
        need(isinstance(r[k], str) and HEX40.fullmatch(r[k]), "SCHEMA_" + k.upper())
    need(all(isinstance(r[k], str) and r[k] for k in ("evidence_dir", "os", "python")), "SCHEMA_STRINGS")
    need(is_int(r["started_ns"]) and is_int(r["completed_ns"]) and 0 < r["started_ns"] < r["completed_ns"]
         <= time.time_ns(), "SCHEMA_WINDOW")
    need(r["verdict"] in ("PASS", "HOLD", "FAIL") and isinstance(r["hold_reasons"], list)
         and all(isinstance(x, str) for x in r["hold_reasons"]), "SCHEMA_VERDICT")
    need(isinstance(r["protected"], list) and all(
        isinstance(x, dict) and set(x) == {"path", "sha256", "size"} and isinstance(x["path"], str)
        and isinstance(x["sha256"], str) and HEX64.fullmatch(x["sha256"]) and is_int(x["size"]) and x["size"] >= 0
        for x in r["protected"]), "SCHEMA_PROTECTED")
    need(isinstance(r["rights"], dict) and set(r["rights"]) == {"file", "sha256", "cleared"}
         and isinstance(r["rights"]["file"], str) and HEX64.fullmatch(str(r["rights"]["sha256"]))
         and type(r["rights"]["cleared"]) is bool, "SCHEMA_RIGHTS")
    need(isinstance(r["legacy_refs"], list) and all(
        isinstance(x, dict) and set(x) == {"ref", "argv", "returncode", "available", "duration_ns"}
        and isinstance(x["ref"], str) and isinstance(x["argv"], list) and is_int(x["returncode"])
        and type(x["available"]) is bool and x["available"]==(x["returncode"]==0) and is_int(x["duration_ns"]) and x["duration_ns"] > 0
        for x in r["legacy_refs"]), "SCHEMA_LEGACY")
    gk = {"id", "argv", "status", "returncode", "stdout_sha256", "stderr_sha256", "duration_ns", "artifacts"}
    need(isinstance(r["gates"], list) and len(r["gates"]) == len(policy.gates), "SCHEMA_GATE_COUNT")
    for g in r["gates"]:
        need(isinstance(g, dict) and set(g) == gk and isinstance(g["argv"], list) and all(isinstance(a, str) for a in g["argv"])
             and isinstance(g["artifacts"], list) and all(isinstance(a,dict) and set(a)=={"path","sha256"} and isinstance(a["path"],str) and isinstance(a["sha256"],str) and HEX64.fullmatch(a["sha256"]) for a in g["artifacts"]), "SCHEMA_GATE")
        if g["status"] in RAN:
            need(is_int(g["returncode"]) and is_int(g["duration_ns"]) and g["duration_ns"] > 0
                 and all(isinstance(g[k], str) and HEX64.fullmatch(g[k]) for k in ("stdout_sha256", "stderr_sha256"))
                 and (g["status"] == "PASS") == (g["returncode"] == 0), "SCHEMA_GATE_RAN")
        else:
            need(g["status"] in SKIPPED and g["returncode"] is None and g["stdout_sha256"] is None
                 and g["stderr_sha256"] is None and g["duration_ns"] == 0 and g["artifacts"] == [], "SCHEMA_GATE_SKIPPED")


def verify(root, receipt_path, trusted_sha256, policy=POLICY):
    """Independent verification. `trusted_sha256` must come from outside the receipt/evidence."""
    root = pathlib.Path(root).resolve()
    need(isinstance(trusted_sha256, str) and HEX64.fullmatch(trusted_sha256), "TRUSTED_SHA256_REQUIRED")
    data = pathlib.Path(receipt_path).read_bytes()
    need(sha(data) == trusted_sha256, "TRUSTED_SHA256_MISMATCH")
    r = load_json(data)
    validate_schema(r, policy)
    need(data == canonical(r), "NON_CANONICAL_RECEIPT")
    need(r["baseline_commit"] == policy.baseline and r["base_commit"] == policy.base, "PINNED_COMMIT_MISMATCH")
    ev = norm_evidence(root, r["evidence_dir"], policy)
    check_clean(root, ev)
    head, tree = bind(root, policy)
    need(r["candidate_commit"] == head and r["candidate_tree"] == tree, "CANDIDATE_MISMATCH")
    need(r["protected"] == protected_files(root, policy), "PROTECTED_MISMATCH")
    need([x["ref"] for x in r["legacy_refs"]] == list(policy.legacy_refs), "LEGACY_REF_SET_MISMATCH")
    for x in r["legacy_refs"]:  # re-probe here, never trust the producer's claim
        need(x["argv"] == ["git", "cat-file", "-e", x["ref"] + "^{commit}"], "LEGACY_ARGV_MISMATCH")
        need(x["available"] == (git(root, "cat-file", "-e", x["ref"] + "^{commit}").returncode == 0), "LEGACY_CLAIM_MISMATCH")
    need(r["rights"] == rights_status(root, policy), "RIGHTS_MISMATCH")
    run_rel = f"{ev}/{head[:12]}"
    need(pathlib.Path(receipt_path).resolve()==root.joinpath(*run_rel.split("/"),"receipt.json").resolve(),"RECEIPT_PATH_MISMATCH")
    need(r["os"] in ("windows", "linux", "darwin"), "SCHEMA_OS")
    for g, want in zip(r["gates"], policy.gates):
        need(g["id"] == want.id and g["argv"][1:] == list(want.args) and g["argv"][0], "GATE_ARGV_MISMATCH:" + want.id)
        if g["status"] == "SKIPPED_OS":
            need(want.os and r["os"] not in want.os, "SKIP_NOT_JUSTIFIED:" + want.id)
        elif g["status"] == "SKIPPED_LEGACY_REF":
            need(want.ref and not next(x for x in r["legacy_refs"] if x["ref"] == want.ref)["available"],
                 "SKIP_NOT_JUSTIFIED:" + want.id)
        else:
            need(not (want.os and r["os"] not in want.os), "GATE_RAN_ON_UNSUPPORTED_OS:" + want.id)
            names = [f"{run_rel}/{want.id}.stdout", f"{run_rel}/{want.id}.stderr"]
            need([a["path"] for a in g["artifacts"]] == names, "ARTIFACT_PATHS")
            for a, key in zip(g["artifacts"], ("stdout_sha256", "stderr_sha256")):
                f = root.joinpath(*a["path"].split("/"))
                need(f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(root.resolve()), "ARTIFACT_MISSING")
                body = f.read_bytes()
                need(sha(body) == a["sha256"] == g[key], "ARTIFACT_HASH_MISMATCH:" + want.id)
                need(r["started_ns"] - SLACK_NS <= f.stat().st_mtime_ns <= r["completed_ns"] + SLACK_NS, "STALE_ARTIFACT")
    verdict, reasons = judge(r)
    need(r["verdict"] == verdict and r["hold_reasons"] == reasons, "VERDICT_MISMATCH")
    return dict(verdict=verdict, hold_reasons=reasons, candidate_commit=head, candidate_tree=tree)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--evidence-dir", required=True, help="repo-relative, untracked, isolated")
    v = sub.add_parser("verify")
    v.add_argument("--receipt", required=True)
    v.add_argument("--trusted-sha256", required=True, help="receipt digest recorded out-of-band")
    a = ap.parse_args(argv)
    try:
        out = generate(ROOT, a.evidence_dir) if a.cmd == "generate" else verify(ROOT, a.receipt, a.trusted_sha256)
    except GateError as e:
        print(json.dumps(dict(verdict="REJECTED", reason=str(e)), sort_keys=True))
        return 1
    print(json.dumps(out, sort_keys=True, indent=2))
    return {"PASS": 0, "HOLD": 2}.get(out["verdict"], 1)


if __name__ == "__main__":
    sys.exit(main())
