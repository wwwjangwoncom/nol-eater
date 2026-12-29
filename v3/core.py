import sys, json
from v2.core import enc


def core(q):
    op = q["op"]
    a = q["a"]
    b = q.get("b")
    if op == "diff":
        return next(
            (i // 2 for i, (x, y) in enumerate(zip(a, b)) if x != y),
            -1 if len(a) == len(b) else min(len(a), len(b)) // 2,
        )
    if op == "limit":
        return next((i for i, x in enumerate(a) if x > b[i]), -1)
    if op == "logs":
        out = []
        for x in a:
            if out and out[-1][0] == x:
                out[-1][1] += 1
            else:
                out.append([x, 1])
        return out
    if op == "etl":
        return [[row[i] for i in b] for row in a]
    if op == "images":
        return [[name, w, h, w * h] for name, w, h in a]
    if op == "qa":
        return [
            i
            for i, x in enumerate(a)
            if x.endswith((" ", "\t")) or x.startswith(("<<<<<<<", ">>>>>>>"))
        ]
    if op == "sql":
        return [i for i, x in enumerate(a) if x in b]
    if op == "api":
        return [[x for x in a if x not in b], [x for x in b if x not in a]]
    if op == "index":
        return [[word, [i for i, row in enumerate(a) if word in row]] for word in b]
    if op == "release":
        return ["- " + x for x in a if not x.startswith("Merge ")]
    if op == "secrets":
        return [i for i, x in enumerate(a) if any(k in x for k in b)]
    if op == "flaky":
        return [i for i, row in enumerate(a) if "pass" in row and "fail" in row]
    if op == "migrate":
        if not (
            isinstance(b, list)
            and len(b) == 2
            and all(type(x) in (int,float) and x in (1,2,3) for x in b)
        ):
            raise ValueError("INVALID_MIGRATION")
        src, dst = map(int,b)
        fields = ["", "text", "value", "payload"]
        if not (
            isinstance(a, dict)
            and len(a) == 1
            and fields[src] in a
            and type(a[fields[src]]) is str
            and not any(0xD800 <= ord(c) <= 0xDFFF for c in a[fields[src]])
        ):
            raise ValueError("INVALID_MIGRATION")
        step = 1 if src < dst else -1
        out = []
        for i in range(src + step, dst + step, step):
            a = {fields[i]: a[fields[i - step]]}
            out.append(a)
        return out
    raise ValueError()


def strict_pairs(pairs):
    obj={}
    for k,v in pairs:
        if k in obj: raise ValueError('INVALID')
        obj[k]=v
    return obj
def reject_constant(_): raise ValueError('INVALID')

if __name__ == "__main__":
    for line in sys.stdin.buffer:
        try:
            out = enc(core(json.loads(line.decode("utf-8"),object_pairs_hook=strict_pairs,parse_constant=reject_constant)))
        except ValueError as e:
            err = str(e) if str(e) == "INVALID_MIGRATION" else "INVALID"
            out = enc({"ok": False, "error": err})
        except Exception:
            out = enc({"ok": False, "error": "INVALID"})
        sys.stdout.buffer.write((out + "\n").encode("utf-8"))
        sys.stdout.buffer.flush()
