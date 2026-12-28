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
        src, dst = b
        step = 1 if src < dst else -1
        fields = ["", "text", "value", "payload"]
        out = []
        for i in range(src + step, dst + step, step):
            a = {fields[i]: a[fields[i - step]]}
            out.append(a)
        return out
    raise ValueError()


if __name__ == "__main__":
    for line in sys.stdin.buffer:
        sys.stdout.buffer.write((enc(core(json.loads(line))) + "\n").encode())
