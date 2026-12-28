import os, tempfile, stat
from pathlib import Path
from v2.host import Project, exclusive, check, raw, parse
from v2.core import core


def call(op, **kw):
    return core(dict(op=op, **kw))


ZERO = "0" * 64


def root(prev, op, result):
    def hash_node(kind, *values):
        return call("lock", manifest=[kind, *values])

    return hash_node("branch", prev, hash_node("leaf", op, result))


def verify(path, expected=None):
    head = ZERO
    count = 0
    if path.exists():
        with path.open("rb") as f:
            for line in f:
                r = parse(line)
                check(raw(r) == line and set(r) == {"op", "result_sha256", "root"})
                head = root(head, r["op"], r["result_sha256"])
                check(r["root"] == head, "TAMPER")
                count += 1
    check(expected is None or expected == head, "ANCHOR_MISMATCH")
    return dict(head=head, count=count)


def record(op, result):
    project = Project(os.environ.get("NOL_AUDIT_ROOT", "."))
    with exclusive(project):
        # Sync clients may hard-link the old inode. Never modify that inode.
        path = project.dir / "audit.jsonl"
        if os.path.lexists(path):
            info = path.lstat()
            check(
                stat.S_ISREG(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 1024,
                "PATH",
            )
        prev = verify(path)["head"]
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
