import pathlib, sys, tempfile, subprocess, threading, unittest, json
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'cli'))
import model_cli_router as r
class Test(unittest.TestCase):
 def test_all(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d); exe=root/'official-test-executable';exe.write_bytes(b'fixture')
   a=root/'a';b=root/'b';a.mkdir();b.mkdir()
   cfg=r.Provider(str(exe),r.file_sha(exe),{'a':str(a),'b':str(b)})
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
    return subprocess.CompletedProcess(args,0,'{"type":"turn.completed"}\n','')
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
   out=call([j1,j2],{'a':rec(j1),'b':rec(j2)})
   self.assertEqual(out['parallel_jobs_dispatched'],2)
   self.assertTrue(all(x['status']=='COMPLETED' for x in out['results']))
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
if __name__=='__main__':unittest.main()
