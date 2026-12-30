"""Independent regression of graph planning/index against the frozen V3.1 behavior."""
import hashlib
import json
import os
import pathlib
import random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from v2.core import core, enc
from v2.host import call, commands, raw, parse
from v3.engine import Graph
from v3.replay import snapshot, replay


def reference_plan(nodes):
    deps = {n["id"]: set(n["deps"]) for n in nodes}
    if len(deps) != len(nodes):
        raise ValueError("DUPLICATE")
    if not all(d <= deps.keys() for d in deps.values()):
        raise ValueError("ORPHAN")
    layers = []
    while deps:
        ready = sorted(k for k, v in deps.items() if not v)
        if not ready:
            raise ValueError("CYCLE")
        layers.append(ready)
        for k in ready:
            del deps[k]
        for d in deps.values():
            d.difference_update(ready)
    return layers


def node(k, deps=(), op="sha", value=None):
    return dict(id=k, op=op, value=k if value is None else value, deps=list(deps))


def expected_dirty(layers, nodes, dirty):
    by_id = {n["id"]: n for n in nodes}
    changed = set(dirty)
    done = []
    for layer in layers:
        ks = [k for k in layer if k in changed or not changed.isdisjoint(by_id[k]["deps"])]
        done.extend(ks)
        changed.update(ks)
    return done


def fixtures():
    rng = random.Random(20261229)
    yield [node("a"), node("b"), node("c", ["a","b","a"]), node("d", ["c","b"])]
    yield [node("😀"),node("é"),node("한"),node("𐀀"),node("z")]
    yield []
    for case in range(30):
        ns = [node(str(i), rng.choices([str(j) for j in range(i)], k=min(i, rng.randrange(5))) if i else ())
              for i in range(60)]
        rng.shuffle(ns)
        yield ns


class GraphTests(unittest.TestCase):
    def test_reference_random_parity_and_dirty_order(self):
        rng = random.Random(20261229)
        with tempfile.TemporaryDirectory() as tmp:
            for ns in fixtures():
                layers = reference_plan(ns)
                self.assertEqual(core(dict(op="plan",nodes=ns)),layers)
                g = Graph(dict(nodes=ns), pathlib.Path(tmp))
                self.assertEqual(g.execute(), [k for layer in layers for k in layer])
                baseline = g.values.copy()
                for _ in range(6):
                    dirty = rng.sample(list(g.nodes), min(5,len(g.nodes)))+["unknown"]
                    self.assertEqual(g.execute(dirty), expected_dirty(layers, ns, dirty))
                    self.assertEqual(g.values, baseline)

    def test_errors_and_deep_chain(self):
        for ns, err in [([node("a"),node("a",["unknown"])],"DUPLICATE"),
                        ([node("a",["unknown"]),node("b",["b"])],"ORPHAN"),
                        ([node("a",["b"]),node("b",["a"])],"CYCLE")]:
            with self.assertRaisesRegex(ValueError,err):
                core(dict(op="plan",nodes=ns))
        n = 5000
        ns = [node(str(i), [str(i-1)] if i else ()) for i in range(n)]
        with tempfile.TemporaryDirectory() as tmp:
            g=Graph(dict(nodes=ns),pathlib.Path(tmp))
            self.assertEqual(g.layers,[[str(i)] for i in range(n)])
            g.execute()
            self.assertEqual(g.execute(["4999"]),["4999"])

    def test_topology_snapshot_and_fault_no_partial_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp)
            ns=[node("a"),node("b",["a"]),node("c",["b"])]
            g=Graph(dict(nodes=ns),root);g.execute()
            before=g.values.copy()
            ns[1]["deps"].clear()
            g.layers[0].append("bogus")
            self.assertEqual(g.execute(["a"]),["a","b","c"])
            with self.assertRaises(TypeError):g.nodes["b"]["deps"]=[]
            with self.assertRaises(TypeError):g.nodes["b"].update(deps=[])
            with self.assertRaises(TypeError):g.nodes["b"]=dict(g.nodes["b"])
            g.nodes["a"]["value"]="new"
            g.nodes["c"]["op"]="fail"
            with self.assertRaisesRegex(ValueError,"FAULT"):g.execute(["a"])
            self.assertEqual(g.values,before)
            with self.assertRaisesRegex(ValueError,"FAULT"):g.execute()
            self.assertEqual(g.values,before)

    def test_framed_snapshot_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp)
            from v2.host import write
            doc=dict(hash_version="framed-v1",nodes=[node("a"),node("b",["a"])])
            write(root/"graph.json",doc)
            out=snapshot(root/"graph.json",root)
            again=replay(root/(out["sha256"]+".json"),"a")
            self.assertEqual(again["values"],out["values"])
            self.assertEqual(again["rerun"],["a","b"])

    def test_fault_poll_rollback_and_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp)
            (root/"source").write_text("x",encoding="utf-8")
            doc=dict(nodes=[dict(node("a", op="join"),file="source"),
                            node("b",["a"],op="check",value="x")])
            g=Graph(doc,root);g.execute(); prev=g.values.copy()
            (root/"source").write_text("y",encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"FAULT"):g.poll()
            self.assertEqual(g.values,prev)
            self.assertEqual(g.sources["a"],b"x")
            self.assertEqual(g.nodes["a"]["value"],"x")
            with self.assertRaisesRegex(ValueError,"FAULT"):g.poll()


def four_language_gate():
    queries = [dict(op="plan",nodes=n) for n in fixtures()]
    queries += [dict(op="plan",nodes=[node("a"),node("a",["missing"])]),
                dict(op="plan",nodes=[node("a",["missing"]),node("b",["b"])]),
                dict(op="plan",nodes=[node("a",["b"]),node("b",["a"])])]
    queries += [dict(op="plan",nodes=[node(str(i),[str(i-1)] if i else ()) for i in range(5000)])]
    b = b"".join(map(raw,queries))
    outputs={}
    for lang,cmd in commands().items():
        run=subprocess.run(cmd,input=b,capture_output=True,check=True,timeout=30)
        rows=[parse(line) for line in run.stdout.splitlines()]
        assert len(rows)==len(queries),(lang,len(rows))
        if lang=="python":
            for q,row in zip(queries,rows):
                try: expected=dict(ok=True,value=reference_plan(q["nodes"]))
                except ValueError as e: expected=dict(ok=False,error=str(e))
                assert row==expected,(lang,row)
        outputs[lang]=run.stdout
    assert len(set(outputs.values()))==1,{k:hashlib.sha256(v).hexdigest() for k,v in outputs.items()}
    print(json.dumps(dict(cases=len(queries),input_sha256=hashlib.sha256(b).hexdigest(),
                          languages={k:hashlib.sha256(v).hexdigest() for k,v in outputs.items()})))


if __name__=="__main__":
    if "--4lang" in sys.argv:
        four_language_gate()
    else:
        unittest.main()
