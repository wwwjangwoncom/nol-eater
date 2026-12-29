"""V3.1 provenance, independent anchor, and audit-result failure-injection gates."""
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from v3 import audit, cli, llm
from v2.host import raw, read, write

class BillingAndReplay(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.folder=pathlib.Path(self.temp.name)
    def tearDown(self):
        self.temp.cleanup()
    def test_mock_no_estimated_rate_and_zero_replay(self):
        a=llm.measure('claude','hello',self.folder,runs=2)
        b=llm.measure('claude','hello',self.folder,'replay',runs=2)
        self.assertEqual(a['result'],b['result'])
        self.assertEqual(a['evidence_kind'],'synthetic_mock')
        self.assertIsNone(a['rows'][0]['cost_micro'])
        self.assertEqual(a['source_billing']['status'],'not_applicable')
        self.assertEqual(b['rows'][0]['cost_micro'],0)
        self.assertEqual(b['adapter_calls'],0)
    def test_live_without_adapter_refuses(self):
        with self.assertRaises(ValueError):
            llm.measure('codex','p',self.folder,'live')
        self.assertEqual(list(self.folder.iterdir()),[])
    def test_injected_adapter_anonymous_identity_no_disk(self):
        it=iter('abb')
        a=llm.measure('codex','hi',self.folder,'live',lambda *_:dict(text=next(it),tokens=1))
        self.assertEqual(a['drift'],2)
        self.assertEqual(a['evidence_kind'],'injected_adapter_unverified')
        self.assertFalse(a['replayable'])
        self.assertIsNone(a['paid_live_call'])
        self.assertEqual(list(self.folder.iterdir()),[])
    def test_mock_cannot_alias_live_or_wrong_model(self):
        llm.measure('codex','p',self.folder,runs=1)
        with self.assertRaises(ValueError):
            llm.measure('codex','p',self.folder,'replay',model='m1',contract='c1',source='live',runs=1)
        with self.assertRaises(ValueError):
            llm.measure('codex','p',self.folder,'replay',model='m1',contract='c1',runs=1)
    def test_explicit_adapter_reported_cost_and_model_version(self):
        def fixture(*_): return dict(text='fixture',tokens=1,cost_micro=5,cost_unit='micro_usd',cost_source='estimated')
        a=llm.measure('gemini','p',self.folder,'live',fixture,1,model='m1',contract='c1')
        b=llm.measure('gemini','p',self.folder,'replay',runs=1,model='m1',contract='c1',source='live')
        self.assertEqual(a['source_billing']['source'],'estimated')
        self.assertEqual(b['source_billing']['cost_micro'],5)
        self.assertEqual(b['rows'][0]['cost_micro'],0)
        self.assertIsNone(a['paid_live_call'])
        self.assertEqual(a['direct_provider_calls'],0)
        with self.assertRaises(ValueError):
            llm.measure('gemini','p',self.folder,'replay',runs=1,model='m2',contract='c1',source='live')
        with self.assertRaises(ValueError):
            llm.measure('gemini','p',self.folder,'replay',runs=1,model='m1',contract='c2',source='live')
    def test_immutable_cache_and_tampered_billing(self):
        kwargs=dict(model='m1',contract='c1',runs=1)
        llm.measure('gemini','p',self.folder,'live',lambda *_:dict(text='a',tokens=1),**kwargs)
        file=next(self.folder.glob('*.json')); before=file.read_bytes()
        with self.assertRaises(AssertionError):
            llm.measure('gemini','p',self.folder,'live',lambda *_:dict(text='b',tokens=1),**kwargs)
        self.assertEqual(file.read_bytes(),before)
        data=read(file); data['billing']={'status':'reported','cost_micro':1000,'source':'measured','unit':'micro_usd'};write(file,data)
        with self.assertRaises(ValueError):
            llm.measure('gemini','p',self.folder,'replay',source='live',**kwargs)
    def test_legacy_unversioned_cache_is_not_replayed(self):
        key=llm.call("lock",manifest=['claude','x'])
        write(self.folder/(key+'.json'),{'key':key,'result':{'text':'legacy','tokens':1},'hash':'x'})
        with self.assertRaises(ValueError):
            llm.measure('claude','x',self.folder,'replay',runs=1)

class AnchorAndExec(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.d=pathlib.Path(self.temp.name)
        self.env=patch.dict(os.environ,{'NOL_AUDIT_ROOT':str(self.d)})
        self.env.start()
        os.environ.pop('NOL_AUDIT_EXPECTED_HEAD',None)
        self.log=self.d/'.nol-v2/audit.jsonl'
    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()
    def test_external_anchor_rollback_and_consistent_rewrite(self):
        h1=audit.record('run',1)
        h2=audit.record('run',2,expected=h1)
        self.assertTrue(audit.verify(self.log,h2)['anchored'])
        self.assertFalse(audit.verify(self.log)['anchored'])
        full=self.log.read_bytes()
        for altered in (full.splitlines(True)[0], b''):
            self.log.write_bytes(altered)
            self.assertFalse(audit.verify(self.log)['anchored'])
            with self.assertRaises(ValueError):
                audit.verify(self.log,h2)
        forged_digest=audit.call('lock',manifest='forged')
        self.log.write_bytes(raw(dict(op='run',result_sha256=forged_digest,root=audit.root(audit.ZERO,'run',forged_digest))))
        self.assertFalse(audit.verify(self.log)['anchored'])
        with self.assertRaises(ValueError):
            audit.verify(self.log,h2)
        with self.assertRaises(ValueError):
            audit.record('run',3,expected=h2)
    def test_anchor_format_and_missing(self):
        with self.assertRaises(ValueError):
            audit.verify(self.log,'bad')
        self.assertTrue(audit.verify(self.log,audit.ZERO)['anchored'])
        h=audit.record('run',1)
        self.log.unlink()
        with self.assertRaises(ValueError):
            audit.verify(self.log,h)
    def test_preflight_anchor_mismatch_no_dispatch(self):
        with patch.dict(os.environ,{'NOL_AUDIT_EXPECTED_HEAD':'f'*64}):
            dispatcher=unittest.mock.Mock()
            r,code=cli.execute('snapshot',[],dispatcher)
        self.assertEqual(code,2)
        self.assertEqual(r['execution_status'],'NOT_STARTED')
        dispatcher.assert_not_called()
    def test_execution_completed_audit_failed_no_retry(self):
        target=self.d/'snapshot-created'
        def create(*_):
            target.write_text('done')
            return {'created':True}
        dispatcher=unittest.mock.Mock(side_effect=create)
        with patch.object(audit,'record',side_effect=OSError('private path')):
            r,code=cli.execute('snapshot',[],dispatcher)
        self.assertEqual(code,3)
        self.assertEqual(r['execution_status'],'COMPLETED')
        self.assertEqual(r['audit_status'],'HOLD')
        self.assertTrue(r['ok'])
        self.assertFalse(r['retry_safe'])
        self.assertEqual(r['result'],{'created':True})
        self.assertEqual(target.read_text(),'done')
        dispatcher.assert_called_once()
        self.assertNotIn('private path',str(r))
    def test_stale_compare_append_reports_completion_not_failure(self):
        def another_writer(*_):
            audit.record('other',1)
            return {'done':True}
        r,code=cli.execute('snapshot',[],another_writer)
        self.assertEqual(code,3)
        self.assertEqual(r['execution_status'],'COMPLETED')
        self.assertEqual(r['audit_error'],'ANCHOR_MISMATCH')
        self.assertEqual(audit.verify(self.log)['count'],1)
    def test_success_compat_output_and_failure_separate(self):
        r,code=cli.execute('migrate',[],lambda *_:{'data':'x'})
        self.assertEqual((r,code),({'data':'x'},0))
        def failed(*_):raise RuntimeError('private file path')
        r,code=cli.execute('snapshot',[],failed)
        self.assertEqual(code,2)
        self.assertEqual(r['execution_status'],'FAILED_OR_UNKNOWN')
        self.assertFalse(r['retry_safe'])
        self.assertNotIn('private file path',str(r))
    def test_cli_live_refuses_actual_provider(self):
        result=subprocess.run([sys.executable,'-B','nol_v2.py','llm','codex','synthetic',str(self.d),'live'],cwd=ROOT,env=os.environ,capture_output=True,text=True)
        self.assertEqual(result.returncode,2,result.stderr)
        self.assertIn('FAILED_OR_UNKNOWN',result.stdout)
        self.assertFalse(any(self.d.glob('*.json')))

if __name__=='__main__': unittest.main(verbosity=2)
