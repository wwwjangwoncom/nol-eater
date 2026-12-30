"""Synthetic local transaction fault injection; no external side effects."""
import os,pathlib,sys,tempfile,subprocess,unittest,json
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from v3 import cli, transaction, audit

TID="a"*32
class DurableLocalTransaction(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.tmp.name)
        self.env=patch.dict(os.environ,{"NOL_AUDIT_ROOT":str(self.root)})
        self.env.start()
        os.environ.pop("NOL_AUDIT_EXPECTED_HEAD",None)
        self.marker=self.root/"effect.txt"
        self.journal=self.root/".nol-v2/transactions"/(TID+".json")
    def tearDown(self):
        self.env.stop();self.tmp.cleanup()
    def good(self,*args):
        with self.marker.open("a",encoding="utf8") as f:f.write("effect\n")
        return {"outcome":"synthetic-result"}
    def test_complete_replay_and_digest_without_raw_payload(self):
        args=["secret-like-synthetic-argument"]
        r,code=cli.execute("snapshot",args,self.good,transaction_id=TID)
        self.assertEqual(code,0,r)
        self.assertEqual(r["transaction_status"],"COMPLETED")
        self.assertEqual(r["audit_status"],"RECORDED")
        r2,code2=cli.execute("snapshot",args,self.good,transaction_id=TID)
        self.assertEqual(code2,0,r2)
        self.assertTrue(r2["duplicate"])
        self.assertNotIn("result",r2)
        self.assertEqual(r2["result_sha256"],r["result_sha256"])
        self.assertEqual(self.marker.read_text(),"effect\n")
        journal=self.journal.read_text()
        self.assertNotIn(args[0],journal);self.assertNotIn("synthetic-result",journal)
    def test_real_interrupted_process_after_effect_marks_unknown(self):
        code = """
import os,pathlib,sys
from v3.cli import execute
def effect(*_):
    pathlib.Path(os.environ['NOL_AUDIT_ROOT'],'effect.txt').write_text('effect')
    os._exit(23)
execute('snapshot',['x'],effect,transaction_id='a'*32)
"""
        proc=subprocess.run([sys.executable,"-B","-c",code],cwd=ROOT,env=os.environ,capture_output=True)
        self.assertEqual(proc.returncode,23,proc.stderr)
        self.assertEqual(json.loads(self.journal.read_bytes())["state"],"PREPARED")
        self.assertEqual(self.marker.read_text(),"effect")
        r,c=cli.execute("snapshot",["x"],self.good,transaction_id=TID)
        self.assertEqual((r["transaction_status"],c),("UNKNOWN",4))
        self.assertFalse(r["retry_safe"])
        self.assertEqual(json.loads(self.journal.read_bytes())["state"],"UNKNOWN")
        self.assertEqual(self.marker.read_text(),"effect")
        r,c=cli.execute("snapshot",["x"],self.good,transaction_id=TID)
        self.assertEqual((r["transaction_status"],c),("UNKNOWN",4))
        self.assertEqual(self.marker.read_text(),"effect")
    def test_real_process_death_after_completed_before_audit(self):
        code="""
import os,pathlib
from unittest.mock import patch
from v3.cli import execute
def effect(*_):
    pathlib.Path(os.environ['NOL_AUDIT_ROOT'],'effect.txt').write_text('done')
    return {'secret':'do-not-persist'}
with patch('v3.audit.record',side_effect=lambda *a,**kw:os._exit(24)):
    execute('snapshot',['x'],effect,transaction_id='a'*32)
"""
        p=subprocess.run([sys.executable,"-B","-c",code],cwd=ROOT,env=os.environ,capture_output=True)
        self.assertEqual(p.returncode,24,p.stderr)
        j=json.loads(self.journal.read_bytes())
        self.assertEqual((j["state"],j["audit_status"]),("COMPLETED","PENDING"))
        self.assertNotIn("do-not-persist",self.journal.read_text())
        r,c=cli.execute("snapshot",["x"],self.good,transaction_id=TID)
        self.assertEqual((r["transaction_status"],r["audit_status"],c),("COMPLETED","PENDING",3))
        self.assertEqual(self.marker.read_text(),"done")
        self.assertNotIn("result",r)
    def test_same_id_different_request_refused(self):
        cli.execute("snapshot",["a"],self.good,transaction_id=TID)
        before=self.journal.read_bytes()
        r,c=cli.execute("snapshot",["b"],self.good,transaction_id=TID)
        self.assertEqual(c,2);self.assertEqual(r["error"],"TRANSACTION_ID_CONFLICT")
        self.assertEqual(self.journal.read_bytes(),before)
        self.assertEqual(self.marker.read_text(),"effect\n")
    def test_dispatch_error_unknown_and_reconciliation_no_repeat(self):
        def failed(*_):
            self.good();raise OSError("private-path")
        r,c=cli.execute("snapshot",["a"],failed,transaction_id=TID)
        self.assertEqual((r["transaction_status"],c),("UNKNOWN",4))
        with self.assertRaises(ValueError):transaction.reconcile(TID,"no-effect","bad")
        r=transaction.reconcile(TID,"no-effect","b"*64)
        self.assertEqual(r["resolution"],"operator_attested")
        self.assertEqual(r["transaction_status"],"RECONCILED_NO_EFFECT")
        r,c=cli.execute("snapshot",["a"],self.good,transaction_id=TID)
        self.assertEqual(c,4);self.assertFalse(r["retry_safe"])
        self.assertEqual(self.marker.read_text(),"effect\n")
    def test_audit_failure_after_dispatch_durable_completed(self):
        with patch.object(audit,"record",side_effect=OSError("private-path")):
            r,c=cli.execute("snapshot",["a"],self.good,transaction_id=TID)
        self.assertEqual((r["transaction_status"],r["audit_status"],c),("COMPLETED","HOLD",3))
        r,c=cli.execute("snapshot",["a"],self.good,transaction_id=TID)
        self.assertEqual(c,3);self.assertEqual(self.marker.read_text(),"effect\n")
        self.assertNotIn("private-path",self.journal.read_text())
    def test_invalid_id_and_live_external_op_refused(self):
        for tx,op,args in (("private-text","snapshot",[]),(TID,"watch",[]),(TID,"llm",["codex","private","folder","live"])):
            r,c=cli.execute(op,args,self.good,transaction_id=tx)
            self.assertEqual(c,2);self.assertFalse(self.marker.exists())
    def test_preflight_failure_does_not_prepare(self):
        with patch.dict(os.environ,{"NOL_AUDIT_EXPECTED_HEAD":"f"*64}):
            r,c=cli.execute("snapshot",["a"],self.good,transaction_id=TID)
        self.assertEqual((r["execution_status"],c),("NOT_STARTED",2))
        self.assertFalse(self.marker.exists());self.assertFalse(self.journal.exists())
    def test_cli_mock_transaction_entrypoint(self):
        argv=[sys.executable,"-B","nol_v2.py","--txid",TID,"llm","codex","synthetic",str(self.root/"cache"),"mock"]
        p=subprocess.run(argv,cwd=ROOT,env=os.environ,capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr+p.stdout)
        r=json.loads(p.stdout)
        self.assertEqual(r["transaction_status"],"COMPLETED")
        p=subprocess.run(argv,cwd=ROOT,env=os.environ,capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr+p.stdout)
        self.assertTrue(json.loads(p.stdout)["duplicate"])
        p=subprocess.run([sys.executable,"-B","nol_v2.py","txn-status",TID],cwd=ROOT,env=os.environ,capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr+p.stdout)
        self.assertEqual(json.loads(p.stdout)["transaction_status"],"COMPLETED")

if __name__=="__main__":unittest.main(verbosity=2)
