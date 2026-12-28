from v2.host import parse, enc, check
from .backend import compute


def nodes(doc):
    if "values" in doc:
        return doc["values"]
    rows = doc.get("nodes", doc.get("results"))
    if rows is None:
        return doc
    out = {n["id"]: n for n in rows}
    check(len(rows) == len(out))
    return out


def compare(left, right, blame=False):
    a, b = left.read_bytes(), right.read_bytes()
    x, y = map(lambda z: nodes(parse(z)), (a, b))
    changed = [
        k
        for k in dict.fromkeys([*x, *y])
        if k not in x or k not in y or enc(x[k]) != enc(y[k])
    ]
    if blame:
        from v2.host import call

        doc = parse(b)
        graph = doc.get("nodes", [])
        if graph and all("deps" in n for n in graph):
            order = [k for layer in call("plan", nodes=graph) for k in layer]
            rank = {k: i for i, k in enumerate(order)}
            changed.sort(key=lambda k: rank.get(k, -1))
    return dict(
        byte=compute(dict(op="diff", a=a.hex(), b=b.hex())),
        nodes=changed,
        first=changed[0] if changed else None,
    )
