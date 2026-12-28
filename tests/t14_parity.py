"""Run four independent CLIs in separate temporary directories."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NODE = "universe.auto_capture.v1"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def encode(x):
    return (json.dumps(x, ensure_ascii=False, separators=(",", ":"), sort_keys=True)+"\n").encode()


def exercise(name, command, root):
    ledger = root/"ledger.json"
    graph = root/"graph.json"
    folder = root/"인수인계"
    folder.mkdir()
    results = []

    def run(*args, data=b"", code=0):
        p = subprocess.run([*command, *args, "--ledger", ledger], input=data,
                           cwd=root, capture_output=True, timeout=30)
        assert p.returncode == code, (name, args, p.returncode, p.stdout[:250], p.stderr[:250])
        r = json.loads(p.stdout)
        assert r["ok"] == (code == 0)
        if code == 0:
            assert r["ledger_sha256"] == sha(ledger.read_bytes() if ledger.exists() else b"{}\n")
        results.append(r)
        return r

    assert run("status")["total"] == 0 and not ledger.exists()
    for i in range(205):
        (folder/f"{i:03}.json").write_bytes(encode(dict(
            title=f'문서 "{i}" 📁', slug=f"item-{i}", domain="docs",
            status="completed" if i < 200 else "pending")))
    md = "# 빌드 완료\r\nstatus: 완료\r\ndomain: build\r\nslug: compile\r\n".encode()
    (folder/"빌드.md").write_bytes(md)
    first = run("scan-handoffs", folder)
    assert (first["scanned"], first["completed"], first["added"]) == (206,201,201)
    mtime = ledger.stat().st_mtime_ns
    second = run("scan-handoffs", folder)
    assert (second["added"], second["updated"], second["reused"]) == (0,0,201)
    assert not second["ledger_written"] and mtime == ledger.stat().st_mtime_ns
    assert first["ledger_sha256"] == second["ledger_sha256"]
    parent = "build.compile."+sha(md)[:12]
    assert parent in json.loads(ledger.read_bytes())
    (folder/"copy.md").write_bytes(md)
    assert run("scan-handoffs",folder)["updated"] == 1
    assert json.loads(ledger.read_bytes())[parent]["sources"] == ["copy.md","빌드.md"]
    child = encode(dict(title="Test Child", parents=[parent, "absent",parent], sources=["unit","unit"]))
    assert run("record","--stdin",data=child)["added"] == 1
    assert run("record","--stdin",data=child)["added"] == 0
    assert run("status")["total"] == 202
    export = run("export-graph","--out",graph)
    g = json.loads(graph.read_bytes())
    assert export["graph_sha256"] == sha(graph.read_bytes()) and export["orphan_edges"] == 0
    assert len(g["nodes"]) == 202 and {n["ring"] for n in g["nodes"]} == {1,2,3}
    assert g["edges"] == [{"from":parent,"kind":"PARENT","to":"other.test-child."+sha(child)[:12]}]
    assert run("export-graph")["graph"] == g
    original = ledger.read_bytes()
    for bad in (b"", b"{", b"[]", b'{"title":""}', b'{"title":"x","source_sha256":"bad"}'):
        run("record","--stdin",data=bad,code=2)
    (folder/"bad.json").write_bytes(b"{")
    run("scan-handoffs",folder,code=2)
    run("export-graph","--out",ledger,code=2)
    tmp = root/"ledger.json.tmp"
    assert not tmp.exists()
    tmp.write_bytes(b"busy")
    run("record","--stdin",data=encode({"title":"collision"}),code=3)
    assert tmp.read_bytes()==b"busy" and ledger.read_bytes()==original
    ledger.write_bytes(b"{")
    run("record","--stdin",data=child,code=2)
    assert ledger.read_bytes()==b"{"
    print(name, "PASS",len(results),"calls",json.dumps({"first":first,"repeat":second,"export":export}))
    return results, original, graph.read_bytes()


if __name__ == "__main__":
    rust, cpp = [str(Path(p).resolve()) for p in sys.argv[1:]]
    commands = {"Python":[sys.executable,"-I","-S",ROOT/"nol.py",NODE],
                "JS":["node",ROOT/"nol.mjs",NODE],"Rust":[rust],"C++":[cpp]}
    outputs = []
    for name, cmd in commands.items():
        with tempfile.TemporaryDirectory() as d:
            outputs.append(exercise(name,cmd,Path(d)))
    assert all(o==outputs[0] for o in outputs)
    print("4/4 PASS synthetic, identical responses and bytes", "ledger_sha256", sha(outputs[0][1]),
          "graph_sha256",sha(outputs[0][2]))
