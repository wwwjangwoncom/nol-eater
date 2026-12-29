import os, sys, subprocess, tempfile, hashlib, json
from pathlib import Path
from v2.host import ROOT, raw, parse, write, commands, read, sha, call

proof = ROOT / "verification/v3"


def digest(b):
    return hashlib.sha256(b).hexdigest()


def run(cmd, b=b""):
    p = subprocess.run(cmd, input=b, capture_output=True, timeout=180)
    if not (p.returncode == 0):
        raise AssertionError((cmd, p.stderr[:500], p.stdout[:300]))
    return p.stdout


def gate(outputs):
    if not (set(outputs) == {"python", "js", "rust", "cpp"}):
        raise AssertionError('verification gate failed (baseline line 19)')
    langs = {k: dict(exit_code=0, output_sha256=digest(v)) for k, v in outputs.items()}
    result = run(
        [sys.executable, "nol.py", "run", "qa.require_4lang_parity.v1", "--input", "-"],
        raw(dict(languages=langs)),
    )
    if not (parse(result)["verified"] == 4 and len(set(outputs.values())) == 1):
        raise AssertionError('verification gate failed (baseline line 25)')
    return dict(languages=langs, gate=parse(result))


def kernels(qs, cmds=None):
    b = b"".join(map(raw, qs))
    outputs = {k: run(cmd, b) for k, cmd in (cmds or commands()).items()}
    rows = list(map(parse, outputs["python"].splitlines()))
    if not (len(rows) == len(qs)):
        raise AssertionError('verification gate failed (baseline line 33)')
    return (
        dict(
            operations=sorted(set(q["op"] for q in qs)),
            cases=len(qs),
            input_sha256=digest(b),
            **gate(outputs),
        ),
        rows,
    )


def p1(d):
    import grpc
    from urllib.request import urlopen
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import (
        Encoding,
        PrivateFormat,
        NoEncryption,
    )
    from v2.packs import sign
    from .hub import hub, validate

    key = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()
    )
    p = sign(
        dict(
            name="test",
            version="1.0.0",
            nodes=[dict(id="a", deps=[], op="sha", value="hello")],
        ),
        key,
    )
    with hub([p], p["public"]) as (h, g), grpc.insecure_channel(f"127.0.0.1:{g}") as ch:
        for method, q, expected in [
            ("Search", "q=test", ["test@1.0.0"]),
            ("Download", "pin=test@1.0.0", p),
        ]:
            with urlopen(f"http://127.0.0.1:{h}/{method.lower()}?{q}", timeout=5) as r:
                if not (parse(r.read())
                    == expected
                    == parse(
                        ch.unary_unary("/nol.Hub/" + method)(
                            raw(dict([q.split("=")])), timeout=5
                        )
                    )):
                    raise AssertionError('verification gate failed (baseline line 74)')
        if not (validate(p, p["public"]) == p["sha256"]):
            raise AssertionError('verification gate failed (baseline line 83)')
    rec, rows = kernels(
        [dict(op="verify_pack", **x) for x in (p, dict(p, signature="00" * 64))]
    )
    if not ([r["ok"] for r in rows] == [True, False]):
        raise AssertionError('verification gate failed (baseline line 87)')
    return rec


from .backend import native


def p2(d):
    from .version import migrate

    doc = dict(version="1.2.0", data=dict(text="hello"))
    r = migrate(doc, "3.0.0")
    if not (not r["compatible"] and migrate(r, "1.2.0")["data"] == doc["data"]):
        raise AssertionError('verification gate failed (baseline line 99)')
    if not (migrate(doc, "1.3.0")["compatible"]):
        raise AssertionError('verification gate failed (baseline line 100)')
    rec, rows = kernels(
        [dict(op="migrate", a=x["data"], b=b) for x, b in [(doc, [1, 3]), (r, [3, 1])]],
        native,
    )
    if not (rows == [
        [{"value": "hello"}, {"payload": "hello"}],
        [{"value": "hello"}, {"text": "hello"}],
    ]):
        raise AssertionError('verification gate failed (baseline line 105)')
    return rec


def p3(d):
    import shutil

    sdk = ROOT / "v3/sdk"
    for lang in ("python", "node", "cpp", "rust"):
        shutil.copytree(sdk / lang, d / lang)
    (d / "main.py").write_text(
        "from nol_sdk import register,run\nregister('x',lambda v:v*2)\nprint(run('x',21))"
    )
    (d / "main.cjs").write_text(
        "const n=require('./node')\nn.register('x',v=>v*2)\nconsole.log(n.run('x',21))"
    )
    (d / "main.rs").write_text(
        'use nol_sdk::Nodes;\nfn main(){let mut n=Nodes::default();n.register("x",|v|v*2);\nprintln!("{}",n.run("x",21));}'
    )
    (d / "Cargo.toml").write_text(
        '[package]\nname="external"\nversion="0.1.0"\nedition="2021"\n[[bin]]\nname="external"\npath="main.rs"\n[dependencies]\nnol-sdk={path="rust"}'
    )
    (d / "main.cpp").write_text(
        '#include "cpp/nol.hpp"\n#include <cstdio>\nint main(){nol::Nodes n;n.add("x",[](long long x){return x*2;});printf("%lld",n.run("x",21));}'
    )

    def ext(*args):
        return subprocess.check_output(args, cwd=d, timeout=90).strip()

    ext(
        sys.executable,
        "-m",
        "pip",
        "install",
        "--no-build-isolation",
        "--no-index",
        "--target",
        ".",
        "./python",
    )
    if os.name == "nt":
        (d / "build.cmd").write_text(
            'call "C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\VC\\Auxiliary\\Build\\vcvars64.bat"\ncl /EHsc main.cpp'
        )
        ext("cmd", "/c", "build.cmd")
    else:
        ext("c++", "main.cpp", "-o", "main")
    out = dict(
        python=ext(sys.executable, "main.py"),
        js=ext("node", "main.cjs"),
        rust=ext("cargo", "run", "--offline", "--quiet"),
        cpp=ext(d / ("main.exe" if os.name == "nt" else "main")),
    )
    if not (set(out.values()) == {b"42"}):
        raise AssertionError('verification gate failed (baseline line 161)')
    return gate(out)


def cli(*args):
    return parse(run([sys.executable, ROOT / "nol_v2.py", *args]))


def p4(d):
    a, b = d / "a", d / "b"
    for p, v in [(a, "가"), (b, "각")]:
        write(p, dict(nodes=[dict(id="x", value=v)]))
    off = next(
        i for i, (x, y) in enumerate(zip(a.read_bytes(), b.read_bytes())) if x != y
    )
    for op in ("diff", "blame"):
        if not (cli(op, a, b) == dict(byte=off, nodes=["x"], first="x")):
            raise AssertionError('verification gate failed (baseline line 177)')
    rec, rows = kernels(
        [
            dict(op="diff", a=a.read_bytes().hex(), b=x.hex())
            for x in [b.read_bytes(), a.read_bytes(), b""]
        ],
        native,
    )
    if not (rows == [off, -1, 0]):
        raise AssertionError('verification gate failed (baseline line 185)')
    for p, v in [(a, "a"), (b, "b")]:
        write(
            p,
            dict(
                nodes=[
                    dict(id="end", deps=["src"], value=v),
                    dict(id="src", deps=[], value=v),
                ]
            ),
        )
    if not (cli("blame", a, b)["first"] == "src"):
        raise AssertionError('verification gate failed (baseline line 196)')
    return rec


import time
from .engine import Graph


def graph():
    return dict(
        nodes=[
            dict(id=k, op="sha", value=k, deps=deps)
            for k, deps in [("a", []), ("b", []), ("c", ["a"]), ("d", ["c", "b"])]
        ]
    )


def p5(d):
    doc = graph()
    doc["nodes"][0]["file"] = "input"
    f = d / "input"
    f.write_text("start")
    g = Graph(doc, d)
    g.execute()
    samples = []
    for i in range(100):
        f.write_text(str(i))
        start = time.perf_counter_ns()
        if not (g.poll() == ["a", "c", "d"]):
            raise AssertionError('verification gate failed (baseline line 224)')
        samples.append(time.perf_counter_ns() - start)
        if not (not g.poll()):
            raise AssertionError('verification gate failed (baseline line 226)')
    if not (max(samples) < 10000000):
        raise AssertionError('verification gate failed (baseline line 227)')
    rec, rows = kernels(
        [dict(op="plan", **doc)] + [dict(op="eval", **g.task(k)) for k in g.nodes]
    )
    if not ([r["value"] for r in rows] == [g.layers, *g.values.values()]):
        raise AssertionError('verification gate failed (baseline line 231)')
    write(d / "g", doc)
    outputs = {}
    latency = {}
    for lang in commands():
        f.write_text("start")
        env = dict(os.environ, NOL_BACKEND=lang, NOL_AUDIT_ROOT=str(d))
        with subprocess.Popen(
            [sys.executable, ROOT / "nol_v2.py", "watch", d / "g", "20"],
            cwd=d,
            env=env,
            stdout=subprocess.PIPE,
        ) as p:
            import threading

            timer = threading.Timer(10, p.kill)
            timer.daemon = True
            timer.start()
            result = [p.stdout.readline()]
            times = []
            for j in range(20):
                time.sleep(0.03)
                temp = d / "changed"
                temp.write_text(str(j))
                start = time.perf_counter_ns()
                for attempt in range(10):
                    try:
                        temp.replace(f)
                        break
                    except PermissionError:
                        time.sleep(0.001)
                else:
                    raise AssertionError("replace failed")
                line = p.stdout.readline()
                times.append(time.perf_counter_ns() - start)
                if not (set(parse(line)) == {"a", "c", "d"}):
                    raise AssertionError((lang, result[0], line))
                result.append(line)
            if not (p.wait(5) == 0):
                raise AssertionError('verification gate failed (baseline line 268)')
            timer.cancel()
            outputs[lang] = b"".join(result)
            latency[lang] = times
    return dict(
        rec,
        watch_gate=gate(outputs),
        watch_ns=latency,
        target_10ms="PASS" if max(map(max, latency.values())) < 10000000 else "HOLD",
        poll_ns=samples,
        scope="Python, write completion through poll, no sleep",
    )


def p6(d):
    write(d / "g", graph())
    x = cli("snapshot", d / "g", d)
    p = d / (x["sha256"] + ".json")
    y = cli("replay", p, "c")
    if not (y["values"] == x["values"] and y["rerun"] == ["c", "d"]):
        raise AssertionError('verification gate failed (baseline line 287)')
    rec, rows = kernels([dict(op="lock", manifest=read(p))])
    if not (rows[0]["value"] == x["sha256"]):
        raise AssertionError('verification gate failed (baseline line 289)')
    write(p, dict(read(p), values={}))
    from .replay import replay

    try:
        replay(p)
    except ValueError as e:
        if not (str(e) == "TAMPER"):
            raise AssertionError('verification gate failed (baseline line 296)')
    else:
        raise AssertionError()
    return rec


def p7(d):
    from .workers import worker

    write(d / "g", graph())
    g = Graph(graph(), d)
    g.execute()
    with worker() as a, worker() as b:
        if not (cli("schedule", d / "g", str(a), str(b))
            == cli("schedule", d / "g")
            == g.values):
            raise AssertionError('verification gate failed (baseline line 309)')
    rec, rows = kernels([dict(op="eval", **g.task(k)) for k in g.nodes])
    if not ([x["value"] for x in rows] == list(g.values.values())):
        raise AssertionError('verification gate failed (baseline line 315)')
    return rec


def p8(d):
    from .limits import guarded

    spec = dict(
        tokens=3,
        cost_micro=4,
        limits=dict(
            tokens=3, cost_micro=4, cpu_ms=2000, memory_bytes=256 << 20, timeout_ms=4000
        ),
        task=dict(kind="join", inputs=[], value="ok"),
    )
    rows = [
        guarded(spec),
        guarded(dict(spec, tokens=4)),
        guarded(dict(spec, cost_micro=5)),
    ]
    for k in ["timeout_ms", "memory_bytes", "cpu_ms"]:
        rows.append(
            guarded(
                dict(
                    spec,
                    limits=dict(
                        spec["limits"], **{k: 1048576 if k == "memory_bytes" else 1}
                    ),
                )
            )
        )
    if not ([r["ok"] for r in rows] == [True] + [False] * 5):
        raise AssertionError(rows)
    rec, out = kernels([dict(op="limit", a=r["usage"], b=[3, 4]) for r in rows], native)
    if not (out[:3] == [-1, 0, 1]):
        raise AssertionError('verification gate failed (baseline line 348)')
    return dict(rec, runs=rows)


def p9(d):
    from .llm import measure

    rows = []
    for name in ("claude", "codex", "gemini"):
        a = measure(name, "hello", d)
        b = measure(name, "hello", d, "replay")
        if not (a["result"] == b["result"] and b["drift"] == 0):
            raise AssertionError('verification gate failed (baseline line 359)')
        rows.extend([a, b])
    it = iter("abb")
    if not (measure("codex", "hi", d, "live", lambda *_: dict(text=next(it), tokens=1))[
            "drift"
        ]
        == 2):
        raise AssertionError('verification gate failed (baseline line 362)')
    rec, out = kernels([dict(op="lock", manifest=r["result"]) for r in rows])
    if not ([r["value"] for r in out] == [r["rows"][0]["hash"] for r in rows]):
        raise AssertionError('verification gate failed (baseline line 369)')
    return dict(rec, runs=rows)


def p10(d):
    from PIL import Image
    from .packs import prepare, pack

    Image.new("RGB", (4, 5)).save(d / "a.png")
    cases = dict(
        logs=("a\na\nb", [["a", 2], ["b", 1]]),
        etl=("z,a\nx,y", [["a", "z"], ["y", "x"]]),
        images=('["a.png"]', [["a.png", 4, 5, 20]]),
        qa=("ok\n<<<<<<< HEAD\na ", [1, 2]),
        sql=("drop table x;", [0]),
        api=('[{"paths":{"/x":{"get":{}}}},{"paths":{}}]', [["GET /x"], []]),
        index=("One two\none", [["one", [0, 1]], ["two", [0]]]),
        release=("Merge a\nfix", ["- fix"]),
        secrets=("ok\nAPI_KEY = example", [1]),
        flaky=('[["pass","fail"],["pass"]]', [0]),
    )
    receipts = {}
    for op, (s, expected) in cases.items():
        f = d / (op + ".csv")
        f.write_text(s, encoding="utf8")
        q = prepare(op, f)
        if not (pack(op, f) == expected):
            raise AssertionError((op, pack(op, f)))
        rec, out = kernels([q], native)
        if not (out == [expected]):
            raise AssertionError('verification gate failed (baseline line 397)')
        receipts[op] = rec
    write(d / "in.json", [dict(z="x", a="y")])
    if not (pack("etl", d / "in.json") == cases["etl"][1]):
        raise AssertionError('verification gate failed (baseline line 400)')
    return receipts


def p11(d):
    import random, tracemalloc, gc
    from concurrent.futures import ThreadPoolExecutor
    from v2.host import safe

    rng = random.Random(331)
    qs = []
    errors = []
    for i in range(10000):
        n = rng.randint(2, 10)
        nodes = [
            dict(id=str(j), deps=[str(k) for k in range(j) if rng.randrange(4) == 0])
            for j in range(n)
        ]
        if i % 3 == 0:
            nodes[-1]["deps"].append(str(n - 1))
        rng.shuffle(nodes)
        qs.append(dict(op="plan", nodes=nodes))
        errors.append(i % 3 == 0)
        path = rng.choice(["../", "xx/../", "C:/", "/", "a\\", "nul/", ".git/"]) + str(
            i
        )
        try:
            safe(d, path)
        except ValueError:
            pass
        else:
            raise AssertionError(path)
        data = raw(nodes)
        pos = rng.randrange(len(data))
        try:
            parse(data[:pos] + bytes([255]) + data[pos + 1 :])
        except ValueError:
            pass
        else:
            raise AssertionError()
    rec, out = kernels(qs)
    if not ([not r["ok"] for r in out] == errors):
        raise AssertionError('verification gate failed (baseline line 441)')
    # Ten thousand writes contending on a common in-memory cache
    import functools

    @functools.lru_cache(64)
    def lookup(i):
        return call("eval", kind="sha", value=str(i), inputs=[])

    ids = [rng.randrange(125) for _ in range(10000)]
    with ThreadPoolExecutor(8) as ex:
        if not (list(ex.map(lookup, ids)) == [sha(str(i)) for i in ids]):
            raise AssertionError('verification gate failed (baseline line 451)')
    tracemalloc.start()
    samples = []
    for i in range(10000):
        lookup(i)
        if i % 1000 == 999:
            gc.collect()
            samples.append(tracemalloc.get_traced_memory()[0])
    tracemalloc.stop()
    if not (samples[-1] - samples[0] < 65536):
        raise AssertionError('verification gate failed (baseline line 460)')
    return dict(
        rec,
        seed=331,
        cases_per_category=10000,
        categories=["topology", "path", "bytes", "cache_threads", "cache_memory"],
        retained_bytes=samples,
    )


def p12(d):
    from .bench import bench, dataset

    summary = bench(d, proof)
    rec, out = kernels(
        [dict(op="plan", **dataset(n)) for n in (100, 1000, 10000, 50000)]
    )
    if not ([sum(map(len, x["value"])) for x in out] == [100, 1000, 10000, 50000]):
        raise AssertionError('verification gate failed (baseline line 477)')
    return dict(rec, summary=summary)


def p13(d):
    import ast
    from pathlib import PurePosixPath, PureWindowsPath
    from v2.host import safe

    rel = "한글/" + "long/" * 55 + "end.txt"
    p = safe(d, rel)
    p.parent.mkdir(parents=True)
    p.write_bytes("서울\r\n".encode())
    if not (p.read_bytes().decode() == "서울\r\n" and len(str(p)) > 260):
        raise AssertionError('verification gate failed (baseline line 490)')
    if not (PureWindowsPath(rel).parts == PurePosixPath(rel).parts):
        raise AssertionError('verification gate failed (baseline line 491)')
    for f in (ROOT / "v3").glob("*.py"):
        ast.parse(f.read_bytes())
    rec, out = kernels(
        [
            dict(op="eval", kind="sha", value=x, inputs=[])
            for x in (rel, p.read_bytes().decode(), "서울\n")
        ]
    )
    if not (out[1] != out[2]):
        raise AssertionError('verification gate failed (baseline line 500)')
    return dict(rec, os=os.name, path_length=len(str(p)), linux="simulated only")


def p14(d):
    from .audit import verify, record, ZERO
    from unittest.mock import patch

    with patch.dict(os.environ, NOL_AUDIT_ROOT=str(d)):
        results = [record("run", i) for i in range(3)]
    path = d / ".nol-v2/audit.jsonl"
    if not (verify(path, results[-1])["count"] == 3):
        raise AssertionError('verification gate failed (baseline line 511)')
    b = path.read_bytes()
    for corrupt in (b.replace(b"run", b"bun"), b.splitlines(True)[0]):
        path.write_bytes(corrupt)
        try:
            verify(path, results[-1])
        except ValueError:
            pass
        else:
            raise AssertionError()
    leaf = call("lock", manifest=["leaf", "run", call("lock", manifest=0)])
    rec, out = kernels([dict(op="lock", manifest=["branch", ZERO, leaf])])
    if not (out[0]["value"] == results[0]):
        raise AssertionError('verification gate failed (baseline line 523)')
    return rec


def p15(d):
    import yaml

    job = yaml.safe_load((ROOT / ".github/workflows/nol-v3.yml").read_text())
    if not (job["permissions"] == {"contents": "read"}
        and job["jobs"]["verify"]["runs-on"] == "windows-2022"):
        raise AssertionError('verification gate failed (baseline line 531)')
    p = ROOT / ".devcontainer/devcontainer.json"
    docker = (p.parent / parse(p.read_bytes())["build"]["dockerfile"]).read_text()
    if not ('ENTRYPOINT ["python","nol_v2.py"]' in docker and docker.count("FROM ") == 2):
        raise AssertionError('verification gate failed (baseline line 537)')
    rec, out = kernels([dict(op="lock", manifest=docker)])
    return dict(rec, docker="static", actions="static")


def p16(d):
    files = ["CONTRIBUTING", "SECURITY", "CODE_OF_CONDUCT", "CHANGELOG", "SPEC-v3.0"]
    docs = [(ROOT / (f + ".md")).read_text(encoding="utf8") for f in files]
    if not (all(s.startswith("# ") and len(s) > 200 for s in docs)):
        raise AssertionError('verification gate failed (baseline line 545)')
    return kernels([dict(op="lock", manifest=docs)])[0]


def p17(d):
    import runpy

    v2 = runpy.run_path(str(ROOT / "tests/v2_verify.py"))
    qs = []
    for i in (1, 2, 3, 4, 6, 7, 8, 9):
        folder = d / str(i)
        folder.mkdir()
        qs.extend(v2["p" + str(i)](folder))
    qs.append(dict(op="trace_localize", steps=[]))
    base, out = kernels(qs)
    if not (len(base["operations"]) == 16):
        raise AssertionError(base["operations"])
    results = dict(base=base)
    for i in (2, 3, 4, 8, 10):
        folder = d / ("new" + str(i))
        folder.mkdir()
        results[str(i)] = globals()["p" + str(i)](folder)
    return results


def p18(d):
    from .profile_run import compare
    from .bench import dataset
    from unittest.mock import patch

    rec = compare(d)
    doc = dataset(1000)
    outputs = {}
    for lang in commands():
        with patch.dict(os.environ, NOL_BACKEND=lang):
            g = Graph(doc, d)
            g.execute()
            outputs[lang] = raw(g.values)
    return dict(rec, **gate(outputs))


def p19(d):
    bad = [
        "../out",
        "a/../../out",
        "/root",
        "a//b",
        ".git/config",
        "./a",
        "a/.",
        "b/..",
        "a/",
        "C:/x",
        "file:ads",
        "a\\b",
        "x.",
        "a b",
        "%2e%2e",
        "nul",
        "con.txt",
        "prn",
        "com1",
        "lpt9",
        "aux",
        "NUL.bin",
        "a/*",
        "x?",
        "a|b",
        '"x"',
        "<a",
        "b>",
        "a\x00b",
        "tab\tx",
        "line\nx",
        "-a/.git",
        "~home",
        "@root",
        "a/+b",
        "a/#b",
        "a/!b",
        "a/$b",
        "a/[b]",
        "a/{b}",
    ]
    qs = [dict(op="guard", paths=[p], kind="sha") for p in bad]
    for x in ["shell", "exec", "file", "network", ""]:
        qs.append(dict(op="guard", kind=x, paths=["ok"]))
    qs.extend(
        [dict(op="plan", nodes=[dict(id="x", deps=[v])]) for v in ["x", "missing"]]
    )
    qs.extend(
        [
            dict(op="eval", kind=k, inputs=[], value="x")
            for k in ["check", "fail", "exec"]
        ]
    )
    rec, out = kernels(qs)
    if not (len(out) == 50 and all(not x["ok"] for x in out)):
        raise AssertionError([
        q for q, r in zip(qs, out) if r["ok"]
    ])
    write(
        proof / "invalid-input.json",
        [dict(input=q, expected=r) for q, r in zip(qs, out)],
    )
    warm = [
        x
        for x in read(proof / "p12.json")["evidence"]["summary"]
        if x["state"] == "warm"
    ]
    lines = [
        "# Kamal / Chenghan",
        "",
        "The 50 invalid requests and expected errors are in invalid-input.json. All four kernels returned identical bytes.",
        "",
        "Python warm cache, 30 trials per size. Each hit checks the graph and stored result digests. Nearest-rank latency in ms. RSS sampled after calls.",
        "",
        "Nodes | p50 | p95 | p99 | max RSS bytes | cache bytes",
        "---|---|---|---|---|---",
    ]
    for r in warm:
        lines.append(
            " | ".join(
                map(
                    str,
                    [
                        r["nodes"],
                        *[round(r[k] / 1e6, 4) for k in ("p50", "p95", "p99")],
                        r["rss"],
                        r["disk"],
                    ],
                )
            )
        )
    (proof / "feedback.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    return dict(rec, warm=warm)


def p20(d):
    from .release import preflight

    return preflight()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("verification CLI requires non-optimized Python")
    for num in sys.argv[1:]:
        with tempfile.TemporaryDirectory() as t:
            os.environ["NOL_AUDIT_ROOT"] = t
            rec = globals()["p" + num](Path(t))
            write(
                proof / f"p{num}.json",
                dict(phase=int(num), status="PASS", evidence=rec),
            )
            print("PASS", num)
