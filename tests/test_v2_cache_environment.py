"""Actual V2 persistent cache transition, legacy migration, MCP cache domain."""
import io,json,os,pathlib,subprocess,sys,tempfile,unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from v2 import host,graph,mcp
class CacheEnvironment(unittest.TestCase):
    def call(self,root,backend,args,data=None):
        env={k:os.environ[k] for k in ('SystemRoot','WINDIR','PATH','TEMP','TMP','HOME','USERPROFILE') if k in os.environ};env['NOL_BACKEND']=backend;env['NOL_CACHE_RECEIPT']='1';env['SYNTHETIC_SECRET']='CANARY_UNLISTED_123'
        p=subprocess.run([sys.executable,'-B',str(ROOT/'nol_v2.py'),*args],input=host.raw(data) if data is not None else b'',cwd=root,env=env,capture_output=True,timeout=40)
        self.assertEqual(p.returncode,0,p.stderr.decode(errors='replace')[-400:]);return host.parse(p.stdout)
    def test_project_persistent_same_env_change_backend_and_legacy(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d).resolve();(root/'source.txt').write_text('fixture')
            self.call(root,'python',['init',str(root)]);self.call(root,'python',['lock',str(root)])
            run=lambda backend:self.call(root,backend,['run',str(root)])
            a=run('python');b=run('python');self.assertFalse(a['cache_hit']);self.assertTrue(b['cache_hit']);self.assertEqual(a['results'],b['results'])
            c=run('js');self.assertFalse(c['cache_hit']);self.assertEqual(c['results'],a['results']);self.assertNotEqual(c['environment_sha256'],a['environment_sha256']);self.assertTrue(run('js')['cache_hit'])
            f=root/'.nol-v2/run.json';st=host.read(f);host.write(f,{k:st[k] for k in ('lock','rows','sha')})
            self.assertFalse(run('js')['cache_hit']);self.assertTrue(run('js')['cache_hit']);self.assertNotIn('CANARY_UNLISTED_123',f.read_text())
    def test_graph_persistent_env_change_and_affected_only(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d).resolve();nodes=[dict(id='a',op='sha',value='x',deps=[]),dict(id='b',op='sha',value='y',deps=['a']),dict(id='z',op='sha',value='z',deps=[])]
            run=lambda backend:self.call(root,backend,['graph','run'],dict(nodes=nodes))
            a=run('python');self.assertEqual(run('python')['reused'],3);b=run('js');self.assertEqual(b['reused'],0);self.assertEqual(a['values'],b['values']);self.assertNotEqual(a['environment_sha256'],b['environment_sha256']);self.assertEqual(run('js')['reused'],3)
            nodes[0]['value']='changed';c=run('js');self.assertEqual(set(c['executed']),{'a','b'});self.assertEqual(c['reused'],1)
            f=root/'.nol-v2/graph.json';old=host.read(f);old={k:old[k] for k in ('keys','values')};old['digest']=host.sha(host.enc([old['keys'],old['values']]));host.write(f,old)
            self.assertEqual(run('js')['reused'],0);self.assertEqual(run('js')['reused'],3)
    def test_default_graph_and_mcp_stdout_parity(self):
        nodes=[dict(id='a',op='join',value='A',deps=[])]
        calls=[('initialize',{}),('tools/list',{})]+[('tools/call',{'name':'nol_sha','arguments':{'text':'x'}})]*2
        payload=b''.join(host.raw(dict(jsonrpc='2.0',id=i,method=m,params=p)) for i,(m,p) in enumerate(calls))
        outputs={}
        with tempfile.TemporaryDirectory() as tmp:
            for backend in ('python','js'):
                root=pathlib.Path(tmp)/backend;root.mkdir()
                env={**os.environ,'NOL_BACKEND':backend};env.pop('NOL_CACHE_RECEIPT',None)
                def go(args,data):
                    proc=subprocess.run([sys.executable,'-B',str(ROOT/'nol_v2.py'),*args],input=data,cwd=root,env=env,capture_output=True,timeout=40,check=True)
                    return proc.stdout
                graph_out=go(['graph','run'],host.raw(dict(nodes=nodes)))
                mcp_out=go(['mcp','serve'],payload)
                self.assertEqual(set(host.parse(graph_out)),{'ok','layers','values','executed','reused'})
                self.assertNotIn(b'environment_sha256',mcp_out)
                outputs[backend]=(graph_out,mcp_out)
        self.assertEqual(outputs['python'],outputs['js'])
    def test_mcp_actual_backend_switch_in_one_session(self):
        output=io.BytesIO();calls=[('python','initialize',{}),('python','tools/call',{'name':'nol_sha','arguments':{'text':'x'}}),('python','tools/call',{'name':'nol_sha','arguments':{'text':'x'}}),('js','tools/call',{'name':'nol_sha','arguments':{'text':'x'}}),('js','tools/call',{'name':'nol_sha','arguments':{'text':'x'}})]
        def inputs():
            for i,(backend,method,params) in enumerate(calls):
                os.environ['NOL_BACKEND']=backend;yield host.raw(dict(jsonrpc='2.0',id=i,method=method,params=params))
        class Stream:pass
        stdin=Stream();stdin.buffer=inputs();stdout=Stream();stdout.buffer=output
        with patch.dict(os.environ,{'NOL_BACKEND':'python','NOL_CACHE_RECEIPT':'1'}),patch.object(sys,'stdin',stdin),patch.object(sys,'stdout',stdout):mcp.serve()
        rows=[json.loads(x)['result']['content'][0]['text'] for x in output.getvalue().splitlines()[1:]];rows=list(map(json.loads,rows))
        self.assertEqual([r['cache_hit'] for r in rows],[False,True,False,True]);self.assertNotEqual(rows[0]['environment_sha256'],rows[2]['environment_sha256'])
        self.assertEqual(len({host.enc({k:v for k,v in r.items() if k not in ('cache_hit','cache_schema','environment_sha256')}) for r in rows}),1)
if __name__=='__main__':unittest.main(verbosity=2)