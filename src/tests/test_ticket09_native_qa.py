#!/usr/bin/env python3
"""Independent subprocess CLI parity and QA failure-case verification."""
import json, hashlib, os, random, subprocess, sys, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
NOL=[sys.executable,str(ROOT/"nol.py")]

def cmd(argv):
    reply=subprocess.run(argv,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                         encoding="utf-8",timeout=20)
    return reply.returncode,json.loads(reply.stdout)

def cli(node,data,backend=None):
    return cmd(NOL+["run",node,"--input",json.dumps(data)]+(["--backend",backend] if backend else []))

class Ticket09(unittest.TestCase):
    def test_native_parity(self):
        rng=random.Random(45)
        values=[0,-0.0,7,13,-1,0.1,-2.5,5e-324,1e-7,1e-6,1e20,1e21,2**53-1,1.23e-200]
        values += [rng.uniform(-1e30,1e30) for _ in range(8)]
        selected=os.environ.get("NOL_NATIVE_BACKENDS","cpp,rust").split(",")
        for backend in selected:
            if not (ROOT/"src/cli/native/bin"/("nol_"+backend+(".exe" if os.name=="nt" else ""))).exists():
                self.skipTest("Native compiler/binary not available: "+backend)
        for node in ("demo.add_one.v1","demo.double.v1"):
            for value in values:
                data={"version":"1.0.0","value":value}
                rc,js=cmd(["node",str(ROOT/"nol.mjs"),"run",node,"--input",json.dumps(data)])
                self.assertEqual(rc,0,js)
                for backend in ["python"]+selected:
                    rc,other=cli(node,data,backend)
                    self.assertEqual(rc,0,other)
                    self.assertEqual(other["result"],js["result"],(backend,value))
                    self.assertEqual(other["result_sha256"],js["result_sha256"],(backend,value))
                    self.assertEqual(other["extra_llm_calls"],0)
    def test_expected_sha(self):
        rc,result=cli("demo.double.v1",{"version":"1.0.0","value":7})
        self.assertEqual(rc,0); self.assertEqual(result["result_sha256"],"8527a891e224136950ff32ca212b45bc93f69fbb801c3b1ebedac52775f99e61")
    def qa(self,node,data,valid=True):
        rc,r=cli(node,data);self.assertEqual(rc,0,r);self.assertEqual(r["result"]["value"]["valid"],valid)
        canonical=json.dumps(r["result"]["value"],sort_keys=True,ensure_ascii=False,separators=(",",":"))
        self.assertEqual(r["result_sha256"],hashlib.sha256(canonical.encode()).hexdigest())
        self.assertEqual(r["extra_llm_calls"],0)
        return r["result"]["value"]
    def rejects(self,node,data):
        rc,r=cli(node,data);self.assertNotEqual(rc,0,r);self.assertEqual(r["error"]["code"],"SCHEMA")
    def test_manifest(self):
        e={"name":"a.txt","size":2,"sha256":"a"*64}
        m={"expected":[e],"observed":[e]}
        self.qa("qa.verify.manifest.v1",m)
        self.assertEqual(self.qa("qa.verify.manifest.v1",{"expected":[e],"observed":[]},False)["missing"],["a.txt"])
        self.assertEqual(self.qa("qa.verify.manifest.v1",{"expected":[e],"observed":[dict(e,size=3)]},False)["mismatch"],["a.txt"])
        self.assertEqual(self.qa("qa.verify.manifest.v1",{"expected":[],"observed":[e]},False)["unexpected"],["a.txt"])
        self.rejects("qa.verify.manifest.v1",{"expected":[e,e],"observed":[]})
        self.rejects("qa.verify.manifest.v1",{"expected":[dict(e,name="../x")],"observed":[]})
    def test_ticket(self):
        n="notion.ticket.validate.v1"
        t={"id":"T9","speaker":"닷짱아","type":"보고","status":"완료","message":"검증",
           "evidence":[{"id":"E1","reference":"report","sha256":"a"*64}],
           "claims":[{"id":"C1","value":1,"evidence_id":"E1"}]}
        self.assertEqual(self.qa(n,t)["evidence_authenticity"],"UNVERIFIED")
        self.rejects(n,dict(t,evidence=[]))
        self.rejects(n,dict(t,claims=[]))
        self.rejects(n,dict(t,speaker="other"))
        self.rejects(n,dict(t,claims=[{"id":"C1","value":1,"evidence_id":"bogus"}]))
    def test_contract(self):
        n="qa.validate.contract.v1"
        self.qa(n,{"schema":{"a":"number"},"value":{"a":1}})
        self.qa(n,{"schema":{"a":"number"},"value":{"a":True}},False)
        self.qa(n,{"schema":{"a":"number"},"value":{"b":1}},False)
        self.rejects(n,{"schema":{"a":"arbitrary"},"value":{"a":1}})
    def test_data_dedup(self):
        n="qa.dedup.ids.v1"
        self.qa(n,{"records":[{"id":"A"},{"id":"B"}]})
        self.assertEqual(self.qa(n,{"records":[{"id":"A"},{"id":"A"}]},False)["duplicates"],["A"])
        self.rejects(n,{"records":[{"id":1}]})
    def test_native_qa_unsupported(self):
        rc,r=cli("qa.dedup.ids.v1",{"records":[]},"cpp")
        self.assertNotEqual(rc,0);self.assertEqual(r["error"]["code"],"UNSUPPORTED")
    def test_unsupported_missing_rust(self):
        binary=ROOT/"src/cli/native/bin"/("nol_rust"+(".exe" if os.name=="nt" else ""))
        if binary.exists():self.skipTest("Rust available, parity test applies")
        rc,r=cli("demo.double.v1",{"version":"1.0.0","value":7},"rust")
        self.assertNotEqual(rc,0);self.assertEqual(r["error"]["code"],"UNSUPPORTED")
if __name__=="__main__":unittest.main(verbosity=2)
