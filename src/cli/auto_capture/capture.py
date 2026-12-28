"""Offline handoff content index. Store titles, relative sources and hashes only."""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

NODE = "universe.auto_capture.v1"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def atomic(dest, data):
    tmp = dest.with_name(dest.name + ".tmp")
    f = tmp.open("xb")
    try:
        with f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def check(ok):
    if not ok:
        raise ValueError()


def row(x, source, digest):
    check(isinstance(x, dict))
    title = x["title"]
    check(isinstance(title, str) and title.strip())
    domain = x.get("domain", "other")
    slug = x.get("slug") or re.sub("[^a-z0-9]+", "-", title.lower(), flags=re.ASCII).strip("-")[:64] or "task"
    for token in (domain, slug):
        check(isinstance(token, str) and re.fullmatch("[a-z0-9_-]{1,64}", token))
    h = x.get("source_sha256", digest)
    check(isinstance(h, str) and re.fullmatch("[a-f0-9]{64}", h))
    sources = x.get("sources", [x.get("source", source)])
    parents = x.get("parents", [x["parent_id"]] if "parent_id" in x else [])
    for a in (sources, parents):
        check(isinstance(a, list) and all(isinstance(v, str) and v for v in a))
    check(sources)
    return dict(node_id=f"{domain}.{slug}.{h[:12]}", domain=domain, slug=slug, title=title,
                source_sha256=h, sources=sorted(set(sources)), parents=sorted(set(parents)))


def scan(root, base, excluded):
    check(root.is_dir() and not root.is_symlink() and not root.is_junction())
    for p in root.iterdir():
        if p.is_symlink() or p.is_junction():
            continue
        if p.is_dir() and p.name != ".git":
            yield from scan(p, base, excluded)
        elif p.is_file() and p.suffix.lower() in (".md", ".json") and p.resolve() not in excluded:
            data = p.read_bytes()
            if p.suffix.lower() == ".md":
                x = {}
                for line in data.decode().split("\n"):
                    m = re.fullmatch(r"(status|title|domain|slug|parent_id):[ \t]*(.*)", line.rstrip("\r"))
                    if m:
                        x[m[1]] = m[2].strip()
                    elif line.startswith("# "):
                        x.setdefault("title", line[2:].strip())
            else:
                x = json.loads(data.decode())
            yield x, p.relative_to(base).as_posix(), sha(data)


def graph(rows):
    nodes, edges = [], []
    for i, (key, r) in enumerate(rows.items()):
        nodes.append(dict(id=key, domain=r["domain"], title=r["title"], ring=i%3+1,
                          angle_mdeg=(i//3)*360000//((len(rows)+2-i%3)//3)))
        for parent in r["parents"]:
            if parent in rows and parent != key:
                edges.append({"from": parent, "to": key, "kind": "PARENT"})
    return dict(nodes=nodes, edges=edges)


def run(args):
    def option(flag, fallback):
        if flag not in args:
            return fallback
        i = args.index(flag)
        path = Path(args[i+1])
        del args[i:i+2]
        return path

    ledger = option("--ledger", Path("capture.json"))
    out = option("--out", None)
    cmd = args[0]
    check(not ledger.is_symlink() and (not out or (cmd == "export-graph" and not out.is_symlink()
                                                 and out.resolve() != ledger.resolve())))
    excluded = {ledger.resolve()}
    old = ledger.read_bytes() if ledger.exists() else b"{}\n"
    rows = json.loads(old.decode())
    check(isinstance(rows, dict) and encode(rows) == old)
    by_hash = {}
    for key, r in rows.items():
        check(row(r, "", "") == r and r["node_id"] == key and r["source_sha256"] not in by_hash)
        by_hash[r["source_sha256"]] = r
    if args == ["record", "--stdin"]:
        data = sys.stdin.buffer.read()
        events = [(json.loads(data.decode()), "stdin", sha(data))]
    elif cmd == "scan-handoffs" and len(args) <= 2:
        root = Path(args[1] if len(args) == 2 else "handoffs")
        events = sorted(scan(root, root, excluded), key=lambda e:e[1])
    else:
        check(args in (["status"], ["export-graph"]))
        events = []
    scanned = completed = added = updated = reused = 0
    for x, source, digest in events:
        scanned += 1
        check(isinstance(x, dict))
        if cmd == "scan-handoffs" and x.get("status") not in ("completed", "done", "완료"):
            continue
        completed += 1
        r = row(x, source, digest)
        h = r["source_sha256"]
        if h in by_hash:
            prev = by_hash[h]
            merged = sorted(set(prev["sources"] + r["sources"]))
            if prev["sources"] == merged:
                reused += 1
            else:
                prev["sources"] = merged
                updated += 1
        else:
            check(r["node_id"] not in rows)
            rows[r["node_id"]] = by_hash[h] = r
            added += 1
    raw = encode(rows)
    if raw != old:
        atomic(ledger, raw)
    result = dict(ok=True, node_id=NODE, added=added, updated=updated, reused=reused,
                  scanned=scanned, completed=completed, total=len(rows), ledger_written=raw!=old,
                  ledger_sha256=sha(raw))
    if cmd == "export-graph":
        g = graph(rows)
        result.update(graph_sha256=sha(encode(g)), orphan_edges=0)
        if out:
            atomic(out, encode(g))
        else:
            result["graph"] = g
    return result


def cli(args):
    try:
        sys.stdout.buffer.write(encode(run(args)))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError) as e:
        print('{"ok":false}')
        sys.exit(3 if isinstance(e, OSError) else 2)


if __name__ == "__main__":
    cli(sys.argv[1:])
