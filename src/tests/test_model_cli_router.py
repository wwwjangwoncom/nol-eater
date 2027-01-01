import pathlib, sys, tempfile, subprocess, threading, unittest, json
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'cli'))
import model_cli_router as r
class Test(unittest.TestCase):
 def test_all(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d).resolve(strict=True); exe=root/'official-test-executable';exe.write_bytes(b'fixture')
   a=root/'a';b=root/'b';a.mkdir();b.mkdir()
   cfg=r.Provider(str(exe),r.file_sha(exe),{'a':str(a),'b':str(b)},True)
   def job(i,ws='a',provider='codex'):
    return dict(id=i,provider=provider,workspace=ws,prompt='Read only.',approval=True,cost_cap_usd=0)
   def rec(j,**overrides):
    v=dict(job_sha256=r.digest(j),provider='codex',subscription_verified=True,auth_verified=True,
           quota_reserved=True,no_overage_verified=True,issued_epoch=100,expires_epoch=400,evidence_id=j['id'])
    v.update(overrides);return r.Receipt(**v)
   consumed=set(); actual=[]; barrier=threading.Barrier(2)
   def consume(x):
    if x.evidence_id in consumed:return False
    consumed.add(x.evidence_id);return True
   def mock(args,**kw):
    self.assertEqual(args[1:],['exec','--sandbox','read-only','--ephemeral','--ignore-user-config','--json','--cd',kw['cwd'],'-'])
    self.assertNotIn('OPENAI_API_KEY',kw['env']);self.assertNotIn('ANTHROPIC_API_KEY',kw['env'])
    actual.append(args);barrier.wait(timeout=5)
    return subprocess.CompletedProcess(args,0,'{"type":"turn.completed","private":"SYNTHETIC_SECRET"}\n','')
   def probe(*a,**b):return {'ok':True}
   def call(jobs,receipts=None,cons=consume,**kw):
    return r.run_jobs(jobs,providers={'codex':cfg},receipts=receipts,consume_receipt=cons,now=101,run=mock,probe=probe,**kw)
   j1,j2=job('a'),job('b','b')
   self.assertEqual(call([j1])['results'][0]['reason'],'trusted_host_approval_or_provider_missing')
   self.assertEqual(call([job('d',provider='dot')])['results'][0]['status'],'DIRECT_DOT_REQUIRED')
   self.assertEqual(call([job('c',provider='claude')])['results'][0]['status'],'HOLD')
   self.assertEqual(call([j1],{'a':rec(j1,no_overage_verified=False)})['results'][0]['reason'],'receipt_invalid_or_stale')
   self.assertEqual(call([j1],{'a':rec(j1,issued_epoch=0,expires_epoch=100)})['results'][0]['reason'],'receipt_invalid_or_stale')
   self.assertEqual(call([j1],{'a':rec(j1,job_sha256='0'*64)})['results'][0]['reason'],'receipt_invalid_or_stale')
   self.assertEqual(call([j1],{'a':rec(j1)},None)['results'][0]['reason'],'trusted_host_approval_or_provider_missing')
   self.assertEqual(call([j1],{'a':rec(j1)},lambda x:False)['results'][0]['reason'],'approval_consumption_failed')
   self.assertEqual(actual,[])
   private=[]
   out=call([j1,j2],{'a':rec(j1),'b':rec(j2)},private_sink=lambda jid,events: private.append((jid,events)))
   self.assertEqual(out['parallel_jobs_dispatched'],2)
   self.assertTrue(all(x['status']=='COMPLETED' for x in out['results']))
   self.assertTrue(all('private_events' not in x for x in out['results']))
   self.assertNotIn('SYNTHETIC_SECRET',json.dumps(out));self.assertEqual(len(private),2)
   self.assertEqual(len(actual),2)
   self.assertEqual(call([j1],{'a':rec(j1)})['results'][0]['reason'],'approval_consumption_failed')
   with self.assertRaises(ValueError):call([j1,j1])
   with self.assertRaises(ValueError):call([{**j1,'approval':False}])
   with self.assertRaises(ValueError):call([{**j1,'cost_cap_usd':1}])
   with self.assertRaises(ValueError):call([{**j1,'command':'bad'}])
   # No real CLI executed: injected mock uses barrier to require concurrent dispatch.
 def test_routing_handoff(self):
  root=pathlib.Path(__file__).resolve().parents[2]
  data=json.loads((root/'fixtures/cli_route/synthetic.json').read_text())
  job=dict(id='dot1',provider='dot',workspace='local',prompt='Read',approval=True,cost_cap_usd=0)
  result=r.run_routed_jobs([dict(routing=data,job=job)])
  self.assertEqual(result['results'][0]['status'],'DIRECT_DOT_REQUIRED')
  self.assertEqual(result['parallel_jobs_dispatched'],0)
  result=r.run_routed_jobs([dict(routing=data,job={**job,'provider':'codex'})])
  self.assertEqual(result['results'][0]['status'],'HOLD')
  data['task']['simple']=False
  data['clis']=[{**data['clis'][0],'id':'codex'}]
  result=r.run_routed_jobs([dict(routing=data,job={**job,'provider':'codex'})])
  self.assertEqual(result['results'][0]['reason'],'trusted_host_approval_or_provider_missing')
 def test_bounded_real_process(self):
  import dataclasses
  old=r.MAX_OUTPUT
  try:
   r.MAX_OUTPUT=8192
   args=[sys.executable,'-c',"import sys;sys.stdout.write('x'*1000000)"]
   with self.assertRaises(r.OutputLimitExceeded):r._bounded_run(args,env={},timeout=4)
   args=[sys.executable,'-c',"import sys;sys.stdout.write('x'*5000);sys.stderr.write('y'*5000)"]
   with self.assertRaises(r.OutputLimitExceeded):r._bounded_run(args,env={},timeout=4)
   args=[sys.executable,'-c',"import sys;print(sys.stdin.read());print('err',file=sys.stderr)"]
   p=r._bounded_run(args,env={},timeout=4,input='ok')
   self.assertEqual((p.returncode,p.stdout.strip(),p.stderr.strip()),(0,'ok','err'))
   args=[sys.executable,'-c',"import time;time.sleep(5)"]
   with self.assertRaises(subprocess.TimeoutExpired):r._bounded_run(args,env={},timeout=.1)
  finally:r.MAX_OUTPUT=old
 def test_path_race_and_alias(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d).resolve(strict=True); exe=root/'test';exe.write_text('x');a=root/'a';a.mkdir()
   job=dict(id='a',provider='codex',workspace='a',prompt='read',approval=True,cost_cap_usd=0)
   receipt=r.Receipt(r.digest(job),'codex',True,True,True,True,100,200,'r')
   cfg=r.Provider(str(exe),r.file_sha(exe),{'a':str(a)},True)
   def no_run(*a,**b):raise AssertionError('unexpected dispatch')
   def changed(x):
    a.rename(root/'old');a.mkdir();return True
   kw=dict(providers={'codex':cfg},receipts={'a':receipt},now=101,run=no_run,probe=lambda *x,**k:{'ok':True})
   out=r.run_jobs([job],consume_receipt=changed,**kw)
   self.assertEqual(out['results'][0]['reason'],'workspace_or_executable_changed_before_launch')
   link=root/'alias'
   try:link.symlink_to(a,target_is_directory=True)
   except OSError:return  # Windows symlink creation can require privileges
   self.assertIsNone(r._path_identity(link,directory=True))
   child=a/'child';child.mkdir();outside=root/'indirect'
   outside.symlink_to(a,target_is_directory=True)
   self.assertIsNone(r._path_identity(outside/'child',directory=True))
 def test_package_import(self):
  root=pathlib.Path(__file__).resolve().parents[2]
  sys.path.insert(0,str(root))
  from src.cli import model_cli_router as package_router
  data=json.loads((root/'fixtures/cli_route/synthetic.json').read_text())
  job=dict(id='a',provider='dot',workspace='a',prompt='read',approval=True,cost_cap_usd=0)
  self.assertEqual(package_router.run_routed_jobs([dict(routing=data,job=job)])['results'][0]['status'],'DIRECT_DOT_REQUIRED')
if __name__=='__main__':unittest.main()
