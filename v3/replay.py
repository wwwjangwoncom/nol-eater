from .engine import Graph
from v2.host import read, write, call, check


def snapshot(path, out):
    g = Graph(read(path), path.parent)
    g.execute()
    data = dict(
        nodes=[{k: v for k, v in n.items() if k != "file"} for n in g.nodes.values()],
        values=g.values,
    )
    # The hash contract is part of graph identity. Legacy snapshots remain unchanged.
    if g.hash_version is not None:
        data["hash_version"] = g.hash_version
    h = call("lock", manifest=data)
    write(out / (h + ".json"), data)
    return dict(sha256=h, values=g.values, execution_environment=g.last_execution_receipt)


def replay(path, *ids):
    data = read(path)
    check(path.stem == call("lock", manifest=data), "TAMPER")
    check(all("file" not in n for n in data["nodes"]))
    g = Graph(data, path.parent)
    check(set(ids) <= g.nodes.keys())
    g.values = data["values"].copy()
    done = g.execute(ids or None)
    check(g.values == data["values"], "DIVERGED")
    return dict(sha256=path.stem, rerun=done, values=g.values, execution_environment=g.last_execution_receipt)
