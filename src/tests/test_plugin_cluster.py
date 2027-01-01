import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"src/cli"))
import plugin_manifest as m
import plugin_host as host


def sample(cluster="sample"):
    a,b=cluster+".json",cluster+".sha"
    return {"format":"nol-node-cluster/1","id":cluster,"version":"1.0.0",
            "nodes":[{"id":n,"tool_id":t,"tool_sha256":m.sha(m.TOOLS[t]),"capabilities":[]}
                     for n,t in ((a,"local.json_format.v1"),(b,"local.text_sha256.v1"))],
            "edges":[{"from":a,"to":b}],"signature":None}


def trust(s):
    return {"mode":"unsigned-local-pinned","manifest_sha256":m.sha(m.payload(s)),"public_key":None}


GRANTS=sorted(m.TOOLS)


class PluginTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="nol-plugin-test-")
        # tempfile may return the OS-owned /var alias on macOS; resolve only
        # this trusted, newly created fixture root, never a caller-supplied path.
        self.root=Path(self.tmp.name).resolve(strict=True)
        self.s=sample()
        self.pin=m.sha(m.payload(self.s))
        self.file=self.root/"manifest.json"
        self.write(self.s)
    def tearDown(self):
        self.tmp.cleanup()
    def write(self,s):
        self.file.write_bytes(m.canonical(s))
    def cli(self,*args,success=True):
        p=subprocess.run([sys.executable,"-I","-B","-X","utf8",str(ROOT/"src/cli/plugin_host.py"),
                          "--state-dir",str(self.root),*args],capture_output=True,encoding="utf-8",timeout=20)
        self.assertEqual(p.returncode==0,success,p.stdout+p.stderr)
        return json.loads(p.stdout)
    def add_args(self):
        return ["attach","--manifest",str(self.file),"--pin",self.pin,"--trust-unsigned-local",
                "--grant",GRANTS[0],"--grant",GRANTS[1]]
    def run_args(self,text):
        return ["run","sample","--pin",self.pin,"--input-text",text,"--grant",GRANTS[0],"--grant",GRANTS[1]]
    def attach(self):
        return self.cli(*self.add_args())
    def test_canonical_fixture_root_and_alias_rejected(self):
        self.assertEqual(host.safe_path(self.root,directory=True),self.root)
        real=self.root/"real-dir";real.mkdir()
        alias=self.root/"alias-dir"
        try:alias.symlink_to(real,target_is_directory=True)
        except OSError:self.skipTest("directory symlink privilege unavailable")
        with self.assertRaisesRegex(ValueError,"symlink or reparse"):
            host.safe_path(alias,directory=True)
        p=subprocess.run([sys.executable,"-I","-B","-X","utf8",str(ROOT/"src/cli/plugin_host.py"),"--state-dir",str(alias),"list"],capture_output=True,encoding="utf8")
        self.assertNotEqual(p.returncode,0)
        self.assertFalse((real/host.STATE_FILE).exists())
    def test_cli_lifecycle_actual_tools(self):
        a=self.attach()
        self.assertTrue(self.cli("list")["clusters"][0]["attached"])
        self.assertEqual(self.attach()["status"],"already_attached")
        value='{"z":1,"a":"; cmd /c echo NO"}'
        r=self.cli(*self.run_args(value))
        oracle=subprocess.run([sys.executable,"-I","-S","-B","-X","utf8","-m","json.tool"],
                              input=value.encode(),capture_output=True,check=True).stdout
        self.assertEqual(r["output"],hashlib.sha256(oracle).hexdigest())
        self.assertEqual(len(r["receipts"]),2)
        self.assertEqual(r["receipts"][0]["output_sha256"],r["receipts"][1]["input_sha256"])
        self.assertEqual(r["extra_llm_calls"],0)
        self.assertEqual(self.cli("verify","sample","--pin",self.pin)["status"],"verified")
        d=self.cli("remove","sample","--pin",self.pin)
        self.assertFalse(self.cli("list")["clusters"][0]["attached"])
        self.cli(*self.run_args(value),success=False)
        b=self.attach()
        self.assertEqual(b["status"],"reused")
        self.assertEqual(a["store_sha256"],b["store_sha256"])
        data={"manifest":self.s,"trust":trust(self.s),"grants":GRANTS,
              "receipts":[x["lifecycle_receipt"] for x in (a,d,b)]}
        proof=m.run(m.VERIFY,data)
        self.assertTrue(proof["structural_lifecycle_verified"])
        self.assertTrue(proof["reuse_identity_verified"])
        self.assertEqual(m.run(m.VERIFY,data),proof)
        r2=self.cli(*self.run_args(value))
        self.assertEqual(r2["output_sha256"],r["output_sha256"])
        print(json.dumps({"actual_cli_receipt":r,"structural_proof":proof,
                          "attach_detach_reuse":[x["lifecycle_receipt"] for x in (a,d,b)]},sort_keys=True))
        for field,value2 in [("after_graph_sha256","0"*64),("node_ids",[]),("edges",[]),("manifest_sha256","0"*64)]:
            bad=copy.deepcopy(data);bad["receipts"][2][field]=value2
            with self.assertRaises(ValueError):m.run(m.VERIFY,bad)
    def test_bad_graphs_and_pins(self):
        cases=[]
        for change in ("extra_edge","missing_node","bad_pin","dangling","duplicate_id","extra_command",
                       "permissions","unknown_tool","cycle","traversal","trailing_dot","device"):
            s=copy.deepcopy(self.s)
            if change=="extra_edge":s["edges"].append(s["edges"][0])
            elif change=="missing_node":s["nodes"].pop()
            elif change=="bad_pin":s["nodes"][0]["tool_sha256"]="0"*64
            elif change=="dangling":s["edges"][0]["to"]="external.ref"
            elif change=="duplicate_id":s["nodes"][1]["id"]=s["nodes"][0]["id"]
            elif change=="extra_command":s["nodes"][0]["command"]="cmd /c echo NO"
            elif change=="permissions":s["nodes"][0]["capabilities"]=["network"]
            elif change=="unknown_tool":s["nodes"][0]["tool_id"]="unknown.v1"
            elif change=="cycle":s["edges"][0]["to"]=s["edges"][0]["from"]
            elif change=="traversal":s["id"]="../evil"
            elif change=="trailing_dot":s["id"]="sample."
            elif change=="device":s["id"]="con"
            with self.subTest(change=change),self.assertRaises(ValueError):
                m.validate(s,trust(s),GRANTS)
        self.cli(*[("0"*64 if x==self.pin else x) for x in self.add_args()],success=False)
        self.assertFalse((self.root/host.STATE_FILE).exists())
        self.assertRaises(ValueError,m.validate,self.s,trust(self.s),[GRANTS[0]])
    def test_privilege_deny_fixture_and_minimal_env(self):
        for caps in (["network"],["file"],["process"],[""],None,"",{}):
            s=copy.deepcopy(self.s);s["nodes"][1]["capabilities"]=caps
            with self.subTest(caps=caps),self.assertRaises(ValueError):m.validate(s,trust(s),GRANTS)
        s=copy.deepcopy(self.s);s["nodes"][0]["permissions"]=["file"]
        with self.assertRaises(ValueError):m.validate(s,trust(s),GRANTS)
        for grants in (GRANTS+["local.extra.v1"],GRANTS+[GRANTS[0]],GRANTS[:1],[],"all"):
            with self.subTest(grants=grants),self.assertRaises(ValueError):m.validate(self.s,trust(self.s),grants)
        self.assertEqual(m.describe(m.NODE)["capabilities"],{"file":False,"network":False,"process":False})
        result=m.validate(self.s,trust(self.s),GRANTS)
        with patch.object(host.subprocess,"run") as denied:
            for grants in (GRANTS[:1],[],GRANTS+[GRANTS[0]]):
                with self.assertRaises(ValueError): host.execute(result,'{"a":1}',grants)
            denied.assert_not_called()
        seen=[]
        real=subprocess.run
        def spy(argv,**kw):
            seen.append(kw);return real(argv,**kw)
        with patch.dict(os.environ,{"NOL_TEST_SECRET":"canary","PYTHONPATH":"x","PATH":"y"}),patch.object(host.subprocess,"run",spy):
            host.execute(result,'{"a":1}',GRANTS)
        self.assertEqual(len(seen),2)
        for kw in seen:
            self.assertFalse(kw["shell"])
            self.assertLessEqual(set(kw["env"]),{"SystemRoot","WINDIR","PYTHONUTF8","PYTHONIOENCODING"})
            self.assertNotIn("canary",json.dumps(kw["env"]))
    def test_signed(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
        key=Ed25519PrivateKey.from_private_bytes(bytes(range(32))) # synthetic test only
        pub=key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
        s=copy.deepcopy(self.s)
        s["signature"]={"algorithm":"ed25519","value":key.sign(m.SIGN_DOMAIN+m.canonical(m.payload(s))).hex()}
        self.write(s)
        args=["add","--manifest",str(self.file),"--pin",self.pin,"--signer",pub,
              "--grant",GRANTS[0],"--grant",GRANTS[1]]
        self.assertTrue(self.cli(*args)["cluster"]["verified_signature"])
        self.cli(*self.add_args(),success=False) # no downgrade
        self.cli("detach","sample","--pin",self.pin)
        s["signature"]["value"]="0"*128;self.write(s)
        self.cli(*args,success=False)
        self.assertFalse(self.cli("list")["clusters"][0]["attached"])
    def test_tamper_rollback_and_lock(self):
        self.attach()
        p=self.root/host.STATE_FILE
        old=p.read_bytes()
        self.cli("remove","sample","--pin","0"*64,success=False)
        self.assertEqual(p.read_bytes(),old)
        (self.root/host.LOCK_FILE).write_text("busy")
        self.cli("detach","sample","--pin",self.pin,success=False)
        self.assertEqual(p.read_bytes(),old)
        (self.root/host.LOCK_FILE).unlink()
        with patch.object(host.os,"replace",side_effect=OSError("synthetic failure")):
            with self.assertRaises(OSError):host.save(self.root,{"synthetic":True})
        self.assertEqual(p.read_bytes(),old)
        x=json.loads(old)
        x["clusters"]["sample"]["manifest"]["nodes"][0]["tool_sha256"]="0"*64
        p.write_bytes(m.canonical(x))
        self.cli("list",success=False)
        self.cli(*self.run_args("{}"),success=False)
    def test_no_arbitrary_args(self):
        self.attach()
        self.cli("run","sample","--pin",self.pin,"--input-text","{}","--grant",GRANTS[0],success=False)
        self.cli(*self.run_args("not JSON; echo NO"),success=False)
        # SHA tool alone must hash literal path and metacharacters, never open it.
        s=sample("literal")
        s["nodes"]=[s["nodes"][1]];s["edges"]=[]
        self.write(s)
        p=m.sha(m.payload(s))
        g="local.text_sha256.v1"
        self.cli("add","--manifest",str(self.file),"--pin",p,"--trust-unsigned-local","--grant",g)
        val="C:/Windows/win.ini ; --version"
        x=self.cli("run","literal","--pin",p,"--input-text",val,"--grant",g)
        self.assertEqual(x["output"],hashlib.sha256(val.encode()).hexdigest())
    def test_path_and_duplicate_json(self):
        self.file.write_text('{"id":"a","id":"b"}',encoding="utf8")
        self.cli(*self.add_args(),success=False)
        self.write(self.s)
        self.assertRaises(ValueError,host.safe_path,self.root/".."/self.root.name/"manifest.json")
        link=self.root/"hardlink"
        os.link(self.file,link)
        self.assertRaises(ValueError,host.safe_path,link)
        link.unlink()
        try:
            link.symlink_to(self.file)
        except OSError:
            return # Windows privilege unavailable; hardlink rejection tested above
        self.assertRaises(ValueError,host.safe_path,link)
    def test_detached_pin_immutable(self):
        self.attach()
        self.cli("detach","sample","--pin",self.pin)
        s=copy.deepcopy(self.s);s["nodes"].reverse()
        self.write(s);new_pin=m.sha(m.payload(s))
        self.cli(*[new_pin if x==self.pin else x for x in self.add_args()],success=False)
        self.assertFalse(self.cli("list")["clusters"][0]["attached"])


if __name__=="__main__":unittest.main()
