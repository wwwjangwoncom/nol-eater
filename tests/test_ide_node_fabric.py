"""Actual authenticated HTTP node fabric and connected read-only flow."""
import json,sys,tempfile,threading,unittest,http.client,hashlib
from pathlib import Path
from urllib.parse import urlencode
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src/ide'))
from server import Server
class Fabric(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(prefix='nol-fabric-test-');self.root=Path(self.tmp.name).resolve();self.file=self.root/'sample.py';self.secret='needle_synthetic_private';self.file.write_text(self.secret+' = 42\n',encoding='utf-8');self.s=Server(self.root,0,False);self.t=threading.Thread(target=self.s.serve_forever,daemon=True);self.t.start()
 def tearDown(self):
  self.s.shutdown();self.t.join(5);self.s.debugger.close();self.s.terminal.close();self.s.server_close();self.s.state.cleanup();self.tmp.cleanup()
 def req(self,path,body=None,auth=True,node=None,connection=None):
  headers={'Origin':self.s.origin,'Content-Type':'application/json'}
  if auth:headers['X-NOL-Session']=self.s.token
  if node is not None:headers['X-NOL-Node']=node
  if connection is not None:headers['X-NOL-Connection']=connection
  c=http.client.HTTPConnection('127.0.0.1',self.s.server_port,timeout=15)
  try:
   c.request('GET' if body is None else 'POST',path,body=None if body is None else json.dumps(body),headers=headers);r=c.getresponse();return r.status,json.loads(r.read())
  finally:c.close()
 def test_ports_guard_and_receipts(self):
  self.assertEqual(self.req('/api/fabric',auth=False)[0],403);v=self.req('/api/fabric')[1];self.assertEqual(v['counts']['registered'],len(v['nodes']));self.assertEqual(v['counts']['invoked'],0)
  read=next(n for n in v['nodes'] if n['node_id']=='ide.get.file.v1');write=next(n for n in v['nodes'] if n['node_id']=='ide.post.file.v1')
  self.assertEqual(self.req('/api/file?path=sample.py',node=write['address'])[0],400);self.assertEqual(self.req('/api/fabric')[1]['counts']['invoked'],0)
  status,result=self.req('/api/file?path=sample.py',node=read['address']);self.assertEqual(status,200);self.assertIn(self.secret,result['text'])
  self.assertEqual(self.req('/api/file',{'path':'sample.py','text':42,'expected_sha256':result['sha256']})[0],400);self.assertIn(self.secret,self.file.read_text())
  self.assertEqual(self.req('/api/terminal/start',{'command':'echo no','shell':'cmd'})[0],403)
  v=self.req('/api/fabric')[1];self.assertEqual(v['counts']['invoked'],2);self.assertEqual(v['edges'][-1]['http_status'],403);self.assertNotIn(self.secret,json.dumps(v));self.assertNotIn(self.s.token,json.dumps(v));self.assertNotIn('sample.py',json.dumps(v));self.assertNotIn('echo no',json.dumps(v))
 def test_latest_lsp_format_role_and_unapproved_capture(self):
  view=self.req('/api/fabric')[1];role=next(n for n in view['nodes'] if n['node_id']=='ide.post.lsp.format_preview.v1')
  self.assertEqual(role['inputs'],{'path':'str','text':'str?','line':'int?','column':'int?'})
  self.assertIn('rustfmt_provider.py',role['sources'])
  code,result=self.req('/api/lsp',{'action':'format_preview','path':'sample.py','text':'x=1','line':1,'column':1},node=role['address'])
  self.assertEqual(code,200);self.assertEqual(result['status'],'HOLD') # no configured provider, genuine host denial
  self.assertEqual(self.req('/api/lsp',{'action':'format_preview','path':5,'line':1})[0],400)
  code,result=self.req('/api/innovation/ai-capture',{'task_id':'mail-triage','approved':True})
  self.assertEqual(code,200);self.assertIn(result['status'],('REJECT','HOLD'));self.assertEqual(result['runtime_llm_calls'],0)
  v=self.req('/api/fabric')[1];self.assertEqual(v['edges'][0]['node_id'],role['node_id']);self.assertEqual(v['edges'][0]['status'],'HOLD');self.assertEqual(v['counts']['invoked'],2)
 def test_observed_role_count_survives_edge_eviction(self):
  from collections import deque
  self.s.fabric._edges=deque(maxlen=1) # bounded test-only ring, actual HTTP operations
  v=self.req('/api/fabric')[1];read=next(n for n in v['nodes'] if n['node_id']=='ide.get.file.v1')
  self.assertEqual(self.req('/api/file?path=sample.py')[0],200)
  self.assertEqual(self.req('/api/terminal/capabilities')[0],200)
  v=self.req('/api/fabric')[1];self.assertEqual(v['counts']['retained'],1);self.assertEqual(v['counts']['evicted'],1);self.assertEqual(v['counts']['by_node_address'][read['address']],1)
  self.assertEqual(read['connection_ports']['inputs']['source_position'],'verified_source_position.v1')
 def candidate(self):
  code,b=self.req('/api/project-snapshot/build',{'trusted_workspace':True});self.assertEqual(code,200,b)
  code,r=self.req('/api/project-snapshot/search',{'query':self.secret,'snapshot_id':b['snapshot_id']});self.assertEqual(code,200,r);self.assertEqual(len(r['matches']),1)
  return r,r['matches'][0],r['fabric_connections'][0]
 def test_actual_typed_connected_snapshot_open(self):
  r,hit,token=self.candidate();body={'query':self.secret,'snapshot_id':r['snapshot_id'],'hit':hit};bad=dict(body,hit=dict(hit,column=2))
  self.assertEqual(self.req('/api/project-snapshot/verify',bad,connection=token)[0],400)
  code,ver=self.req('/api/project-snapshot/verify',body,connection=token);self.assertEqual(code,200,ver);self.assertEqual(ver['status'],'OK');self.assertEqual(self.req('/api/project-snapshot/verify',body,connection=token)[0],400)
  cap=ver['fabric_open_connection'];q='/api/file?'+urlencode({'path':hit['path'],'line':hit['line'],'column':hit['column']});self.assertEqual(self.req(q.replace('column=1','column=2'),connection=cap)[0],400)
  code,file=self.req(q,connection=cap);self.assertEqual(code,200,file);self.assertEqual(file['sha256'],ver['sha256']);self.assertEqual(self.req(q,connection=cap)[0],400)
  v=self.req('/api/fabric')[1];self.assertEqual([e['type'] for e in v['connections']],['snapshot_hit.v1','verified_source_position.v1']);self.assertEqual(len(v['flow_plans'][0]['nodes']),3);self.assertNotIn(self.secret,json.dumps(v));self.assertNotIn(token,json.dumps(v));self.assertNotIn(cap,json.dumps(v));print(json.dumps({'registered':v['counts']['registered'],'actual_typed_connections':len(v['connections']),'flow_sha256':v['flow_plans'][0]['address'],'runtime_llm_calls':0}))
  r,hit,token=self.candidate();code,ver=self.req('/api/project-snapshot/verify',{'query':self.secret,'snapshot_id':r['snapshot_id'],'hit':hit},connection=token);self.assertEqual(ver['status'],'OK');self.file.write_text(self.secret+' = 43\n',encoding='utf-8');self.assertEqual(self.req(q,connection=ver['fabric_open_connection'])[0],400);self.assertEqual(len(self.req('/api/fabric')[1]['connections']),3)
if __name__=='__main__':unittest.main(verbosity=2)
