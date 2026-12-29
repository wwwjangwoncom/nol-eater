import hashlib,json,os,pathlib,re,shutil,subprocess,sys,tempfile,unittest
from unittest import mock
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tools')]
import nol,patec_v31_framing as f
NODE=f.NODE
MOD,PIN=nol.automation_registry()[NODE]
def run(cmd,inp=b'',env=None):
 p=subprocess.run(cmd,input=inp,capture_output=True,cwd=ROOT,timeout=120,env=env)
 if p.returncode:raise AssertionError((cmd,p.returncode,p.stderr.decode(errors='replace')[:1200]))
 return p.stdout
def canonical(labels):return hashlib.sha256(b''.join(json.dumps({'label':l},separators=(',',':')).encode()+b'\n' for l in labels)).hexdigest()
def scripts(d):
 dot='.exe' if os.name=='nt' else ''
 rs=d/('rs'+dot);cpp=d/('cpp'+dot)
 run(['rustc','--edition=2021','-O',str(ROOT/'tools/patec_extract.rs'),'-o',str(rs)])
 if os.name=='nt':
  v=pathlib.Path(os.environ.get('ProgramFiles','C:/Program Files'))/'Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
  bat=d/'build.bat';bat.write_text(f'@call "{v}" >nul\n@if errorlevel 1 exit /b 1\n@cl /nologo /O2 /EHsc /std:c++17 /utf-8 "{ROOT/"tools/patec_extract.cpp"}" /Fe:"{cpp}" /Fo:"{d/"patec.obj"}"\n',encoding='ascii');run(['cmd','/d','/c',str(bat)])
 else:run(['g++','-std=c++17','-O2',str(ROOT/'tools/patec_extract.cpp'),'-o',str(cpp)])
 return {'python':[sys.executable,'-B',str(ROOT/'tools/patec_v31_framing.py')],'js':['node',str(ROOT/'tools/patec_extract.mjs'),'--hex-v1'],'rust':[str(rs),'--hex-v1'],'cpp':[str(cpp),'--hex-v1']}
class NativeV31(unittest.TestCase):
 def test_four_language_framing(self):
  fixture=[json.loads(x) for x in (ROOT/'fixtures/patec_1000.jsonl').read_text(encoding='utf8').splitlines()]
  base='intent=buy;machine=rolling_mill;verified=1'
  points=list(range(9,14))+list(range(28,33))+[133,160,5760]+list(range(8192,8203))+[8232,8233,8239,8287,12288]
  cases=[(x['task'],x['text']) for x in fixture]+[('lead',chr(i)+base+chr(i)) for i in points]+[('lead',base+'\tINVALID'),('lead',base+'\nINVALID'),('lead',base+'\r\n'),('lead','\ufeff'+base),('lead',base+'\u200b'),('lead',base+'\x00'),('lead','\u2003'*(4096-len(base))+base),('lead','\u2003'*(4097-len(base))+base),('quote','currency=USD;qty=9;unit=9900'),('lead','intent=buy\n;machine=rolling_mill;verified=1')]
  bad=[b'abc\t00\n',b'00\t00\t00\n',b'00\tff\n',b'00\tc080\n',b'00\teda080\n',b'00\tf4908080\n',b'00\tUP\n',b'no separator\n']
  expected=[MOD.extract(t,s) for t,s in cases]+['HOLD']*len(bad)
  payload=b''.join(f.encode(t,s) for t,s in cases)+b''.join(bad)
  with tempfile.TemporaryDirectory() as td:
   result={}
   for lang,cmd in scripts(pathlib.Path(td)).items():
    labels=run(cmd,payload).decode('ascii').splitlines()
    self.assertEqual(labels,expected,lang);result[lang]=canonical(labels)
   self.assertEqual(len(set(result.values())),1)
   print(json.dumps({'framed_cases':len(expected),'fixture':1000,'edge_and_invalid':len(expected)-1000,'sha':result}))
 def test_actual_cli_mcp_native(self):
  inp={'task':'quote','text':'currency=USD;qty=2;unit=1000'};raw=json.dumps(inp).encode()
  args=['run',NODE,'--input','-']
  py=json.loads(run([sys.executable,'-B','nol.py',*args],raw))
  self.assertEqual(py['native_receipt']['load_mode'],'pinned-prebuilt')
  strict=json.loads(run([sys.executable,'-B','nol.py',*args,'--backend','rust'],raw))
  ref=json.loads(run([sys.executable,'-B','nol.py',*args,'--backend','python'],raw))
  self.assertEqual(ref['backend'],'python-automation');self.assertEqual(strict['result_sha256'],ref['result_sha256'])
  js=json.loads(run(['node','nol.mjs',*args],raw))
  request={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'nol_run','arguments':{'node_id':NODE,'input':inp}}}
  mcp=json.loads(run(['node','nol-mcp.mjs'],json.dumps(request).encode()+b'\n'))['result']['structuredContent']
  for x in [py,js,mcp]:
   self.assertEqual(x['backend'],'rust-ffi');self.assertEqual(x['result']['value']['label'],'USD:2000');self.assertEqual(x['result_sha256'],py['result_sha256']);self.assertEqual(x['extra_llm_calls'],0)
   self.assertEqual(x['native_receipt']['reference_source_sha256'],PIN)
  print(json.dumps({'runtime_surfaces':['python-cli','js-cli','mcp'],'sha':py['result_sha256'],'actual_backend':'rust-ffi'}))
 def test_fallback_integrity_and_warm(self):
  data={'task':'lead','text':'intent=buy;machine=rolling_mill;verified=1'}
  with mock.patch('shutil.which',return_value=None), mock.patch('platform.machine',return_value='unsupported-test'):
   fallback=nol.run_patec_native(NODE,data,(MOD,PIN),'native-auto')
   self.assertEqual(fallback['backend'],'python-automation')
   self.assertEqual(fallback['native_receipt']['fallback_reason'],'platform_prebuilt_unavailable')
   with self.assertRaises(nol.CLIError):nol.run_patec_native(NODE,data,(MOD,PIN),'rust')
  a=nol.run_patec_native(NODE,data,(MOD,PIN),'rust')
  b=nol.run_patec_native(NODE,data,(MOD,PIN),'rust')
  self.assertEqual(a['native_receipt']['load_mode'],'pinned-prebuilt');self.assertTrue(a['native_receipt']['cold_start']);self.assertFalse(b['native_receipt']['cold_start']);self.assertEqual(a['result_sha256'],b['result_sha256'])
  with self.assertRaises(nol.CLIError):nol.run_patec_native(NODE,data,(MOD,'0'*64),'native-auto')
  adapter=nol._patec_adapter
  adapter.close()
if __name__=='__main__':unittest.main()

