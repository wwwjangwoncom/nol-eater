import csv, re
from v2.host import parse, check, safe
from .backend import compute


def prepare(op, path):
    text = path.read_text(encoding="utf-8-sig")
    a = text.splitlines()
    b = []
    if op == "etl":
        if path.suffix == ".csv":
            with path.open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
        else:
            rows = parse(path.read_bytes())
        fields = sorted(rows[0])
        check(
            all(
                set(r) == set(fields) and all(isinstance(v, str) for v in r.values())
                for r in rows
            )
        )
        a = [list(rows[0])] + [[r[k] for k in rows[0]] for r in rows]
        b = [a[0].index(k) for k in fields]
    elif op == "images":
        from PIL import Image

        a = []
        for name in parse(path.read_bytes()):
            with Image.open(safe(path.parent, name)) as im:
                a.append([name, *im.size])
                im.verify()
    elif op == "sql":
        a = re.findall("[A-Z_]+", text.upper())
        b = ["DROP", "DELETE", "TRUNCATE"]
    elif op == "api":

        def endpoints(doc):
            return sorted(
                m.upper() + " " + p
                for p, row in doc["paths"].items()
                for m in row
                if m.lower()
                in ("get", "post", "put", "patch", "delete", "head", "options", "trace")
            )

        a, b = map(endpoints, parse(path.read_bytes()))
    elif op == "index":
        a = [re.findall(r"\w+", line.casefold()) for line in a]
        b = sorted({w for row in a for w in row})
    elif op == "secrets":
        a = [line.lower().replace(" ", "") for line in a]
        b = ["password=", "api_key=", "-----beginprivatekey", "ghp_", "sk-", "akia"]
    elif op == "flaky":
        a = parse(path.read_bytes())
        check(
            all(
                isinstance(row, list) and set(row) <= {"pass", "fail", "skip"}
                for row in a
            )
        )
    else:
        check(op in ("logs", "release", "qa"))
    return dict(op=op, a=a, b=b)


def pack(op, path):
    return compute(prepare(op, path))
