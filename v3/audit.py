import os, tempfile, stat, re
from pathlib import Path
from v2.host import Project, exclusive, check, raw, parse
from v2.core import core


def call(op, **kw):
    return core(dict(op=op, **kw))


ZERO = "0" * 64
_SHA = re.compile(r"[0-9a-f]{64}\Z")


def _is_sha(value):
    return isinstance(value, str) and _SHA.fullmatch(value) is not None


def root(prev, op, result):
    def hash_node(kind, *values):
        return call("lock", manifest=[kind, *values])
    return hash_node("branch", prev, hash_node("leaf", op, result))


def _regular(path):
    if os.path.lexists(path):
        info = path.lstat()
        check(stat.S_ISREG(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 1024, "PATH")


def verify(path, expected=None):
    """Verify a chain; only a separately retained caller-supplied head is an anchor.

    The unanchored chain detects accidental corruption, not a consistent rewrite,
    truncation, or deletion. The caller must keep its trusted head off this log.
    """
    path = Path(path)
    check(expected is None or _is_sha(expected), "ANCHOR_FORMAT")
    _regular(path)
    head = ZERO
    count = 0
    if path.exists():
        with path.open("rb") as f:
            for line in f:
                r = parse(line)
                check(isinstance(r, dict) and raw(r) == line and set(r) == {"op", "result_sha256", "root"}, "TAMPER")
                check(isinstance(r["op"], str) and bool(r["op"]) and _is_sha(r["result_sha256"]) and _is_sha(r["root"]), "TAMPER")
                head = root(head, r["op"], r["result_sha256"])
                check(r["root"] == head, "TAMPER")
                count += 1
    check(expected is None or expected == head, "ANCHOR_MISMATCH")
    return dict(head=head, count=count, anchored=expected is not None,
                assurance="PINNED_HEAD_VERIFIED" if expected is not None else "UNANCHORED_CHAIN_ONLY")


def current(expected=None):
    """Read-only preflight. No lock file or audit directory is created here."""
    project = Project(os.environ.get("NOL_AUDIT_ROOT", "."))
    expected = os.environ.get("NOL_AUDIT_EXPECTED_HEAD") if expected is None else expected
    return verify(project.dir / "audit.jsonl", expected)


def record(op, result, expected=None):
    """Atomic append. The optionally supplied external head is checked while locked."""
    check(isinstance(op, str) and bool(op), "AUDIT_OP")
    project = Project(os.environ.get("NOL_AUDIT_ROOT", "."))
    expected = os.environ.get("NOL_AUDIT_EXPECTED_HEAD") if expected is None else expected
    with exclusive(project):
        path = project.dir / "audit.jsonl"
        prev = verify(path, expected)["head"]
        digest = call("lock", manifest=result)
        head = root(prev, op, digest)
        with tempfile.NamedTemporaryFile(dir=project.dir, delete=False) as f:
            temp = Path(f.name)
            try:
                if path.exists():
                    f.write(path.read_bytes())
                f.write(raw(dict(op=op, result_sha256=digest, root=head)))
                f.flush()
                os.fsync(f.fileno())
                f.close()
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)
        return head
