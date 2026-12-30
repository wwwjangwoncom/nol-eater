"""V3.1 contract gate: use real 4 kernels, no substitute or silent skip."""
import hashlib, json, os, pathlib, subprocess, sys, unittest, tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from v3.engine import Graph
from v2.core import core

def digest(b): return hashlib.sha256(b).hexdigest()
def enc(x): return json.dumps(x,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode()
def send(cmd, lines):
 raw=b''.join(s+b'\n' for s in lines)
 p=subprocess.run(cmd,input=raw,capture_output=True,cwd=ROOT,timeout=30)
 if p.returncode: raise AssertionError((cmd,p.returncode,p.stderr.decode(errors='replace')[:1500]))
 result=[json.loads(s) for s in p.stdout.splitlines()]
 if len(result)!=len(lines):raise AssertionError((cmd,len(result),len(lines)))
 return result

def cmdset(v):
 out=pathlib.Path(os.environ.get('NOL_V31_NATIVE_DIR',ROOT/'.git'/'build'/'release'))
 cpp=pathlib.Path(os.environ.get('NOL_V31_CPP_DIR',ROOT/'.git'/'bin'))
 ext='.exe' if os.name=='nt' else ''
 return {'python':[sys.executable,'-B','-m',f'{v}.core'],'js':['node',str(ROOT/v/'core.cjs')], 'rust':[str(out/('nol-'+v+ext))],'cpp':[str(cpp/(('core' if v=='v2' else 'v3')+ext))]}

def test_migration():
 valid={'op':'migrate','a':{'text':'한😀'},'b':[1,3]}
 bad=[{'op':'migrate','a':{'text':'x','extra':'must survive'},'b':[1,2]}, {'op':'migrate','a':{'text':4},'b':[1,2]}, {'op':'migrate','a':{'text':'x'},'b':[0,3]}, {'op':'migrate','a':{'text':'x'},'b':[1,4]}, {'op':'migrate','a':{'text':'x'},'b':[True,2]}, {'op':'migrate','a':{'text':'x'},'b':[1,2,3]}, {'op':'migrate','a':{'text':'x'},'b':[1.5,2]}, {'op':'migrate','a':{'value':'x'},'b':[1,1]}]
 lines=list(map(enc,[valid,*bad,valid])); expected=[{'value':'한😀'},{'payload':'한😀'}]; refs=None
 for lang,cmd in cmdset('v3').items():
  res=send(cmd,lines); assert res[0]==res[-1]==expected,(lang,res); assert all(x=={'ok':False,'error':'INVALID_MIGRATION'} for x in res[1:-1]),(lang,res)
  assert refs is None or res==refs; refs=res; print('migration',lang,len(lines),'PASS',digest(enc(res)))

def test_canonical_and_framing():
 normalized={'z':0,'a':[1,9007199254740991,-9007199254740991,False,None,'한😀\x00\n'], '～':1, '😀':2}
 canon=enc(normalized).decode(); vals=[{'op':'canonical.v1','value':normalized},{'op':'canonical.v1','value':dict(normalized,z=-0.0,a=[1.0,*normalized['a'][1:]])}]
 bad=[{'op':'canonical.v1','value':1.25},{'op':'canonical.v1','value':9007199254740992},{'op':'canonical.v1','value':[-9007199254740992]},{'op':'canonical.v1','value':{'x':0.1}}]
 def frame(v,ls): return b'NOL-EVAL-SHA-FRAME-V1:'+str(len(v.encode())).encode()+b':'+v.encode()+str(len(ls)).encode()+b':'+b''.join(str(len(t.encode())).encode()+b':'+t.encode() for t in ls)
 evals=[{'op':'eval','kind':'sha','value':v,'inputs':ls,**({'hash_version':ver} if ver else {})} for v,ls in [('a',['bc']),('ab',['c']),('한',['😀','']),('',[''])] for ver in [None,'framed-v1']]
 bad_hash={'op':'eval','kind':'sha','value':'a','inputs':['bc'],'hash_version':'unknown'}
 plan={'op':'plan','nodes':[{'id':'😀','deps':[]},{'id':'～','deps':[]}]}
 lines=list(map(enc,vals+bad))+[b'{"op":"canonical.v1","value":"\\ud800"}']+list(map(enc,evals+[bad_hash,plan])); refs=None
 for lang,cmd in cmdset('v2').items():
  res=send(cmd,lines); pos=2+len(bad)+1
  for r in res[:2]:assert r=={'ok':True,'value':{'canonical':canon,'sha256':digest(canon.encode())}},(lang,r)
  assert all(x.get('ok') is False for x in res[2:pos]),(lang,res[2:pos])
  for e,r in zip(evals,res[pos:]):
   v,ls=e['value'],e['inputs']; pre=frame(v,ls) if 'hash_version' in e else (v+''.join(ls)).encode(); assert r=={'ok':True,'value':digest(pre)},(lang,r,e)
  assert res[-2].get('ok') is False,(lang,res[-2]); assert res[-1]=={'ok':True,'value':[['～','😀']]},(lang,res[-1]); print('canonical/framing',lang,len(lines),'PASS',digest(enc(res)))
  # Invalid error codes may differ when parser rejects malformed Unicode before dispatch.
  normal=[*res[:2],*res[pos:-2],res[-1]];assert refs is None or normal==refs,(lang,res);refs=normal

def test_raw_adversarial():
 strict_ok=[(b'{"op":"canonical.v1","value":100e-2}',1),(b'{"op":"canonical.v1","value":-0}',0),(b'{"op":"canonical.v1","value":1.0}',1), (b'{"op":"canonical.v1","value":{"outer":{"key":1},"other":{"key":2}}}',{'outer':{'key':1},'other':{'key':2}})]
 strict_bad=[b'{"op":"canonical.v1","value":1.00000000000000001}',b'{"op":"canonical.v1","value":1e-999}',b'{"op":"canonical.v1","value":9007199254740991.1}',b'{"op":"canonical.v1","value":{"x":1,"x":2}}',b'{"op":"canonical.v1","value":{"x":[{"a":1,"\\u0061":2}]}}',b'{"op":"canonical.v1","value":NaN}',b'{"op":"canonical.v1","value":Infinity}',b'{"op":"canonical.v1","value":-Infinity}',b'{"op":"canonical.v1","value":"\\ud800"}',b'{"op":"canonical.v1","value":{"\\udc00":1}}',b'{"op":"eval","kind":"sha","hash_version":"framed-v1","value":"a","inputs":["b"],"inputs":["c"]}',b'{"op":"eval","kind":"sha","hash_version":"framed-v1","value":"\\ud800","inputs":[]}',b'{"op":"lock","canonical_version":"v1","manifest":{"x":1,"x":2}}',b'{"op":"cache_keys","canonical_version":"v1","rows":[{"x":1,"x":2}]}']
 lockq={'op':'lock','canonical_version':'v1','manifest':{'x':1.0}};cacheq={'op':'cache_keys','canonical_version':'v1','rows':[{'x':1.0}]};oldlock={'op':'lock','manifest':{'x':1}};oldcache={'op':'cache_keys','rows':[{'x':1}]}
 lines=[q for q,_ in strict_ok]+strict_bad+list(map(enc,[lockq,cacheq,oldlock,oldcache]));refs=None
 for lang,cmd in cmdset('v2').items():
  res=send(cmd,lines)
  for r,(_,v) in zip(res,strict_ok): assert r=={'ok':True,'value':{'canonical':enc(v).decode(),'sha256':digest(enc(v))}},(lang,r,v)
  assert all(r.get('ok') is False for r in res[len(strict_ok):-4]),(lang,res[len(strict_ok):-4])
  assert res[-4:]==[{'ok':True,'value':digest(b'{"x":1}')},{'ok':True,'value':[digest(b'v2.1:{"x":1}')]},{'ok':True,'value':digest(b'{"x":1}')},{'ok':True,'value':[digest(b'v2.1:{"x":1}')]}],(lang,res[-4:]);assert refs is None or res==refs,(lang,res);refs=res
  print('raw adversarial',lang,len(lines),'PASS',digest(enc(res)))
 for lang,cmd in cmdset('v3').items():
  q=b'{"op":"migrate","a":{"text":"x","text":"y"},"b":[1,2]}';valid=b'{"op":"migrate","a":{"text":"x"},"b":[1.0,2]}';r=send(cmd,[q,valid]);assert r==[{'ok':False,'error':'INVALID'},[{'value':'x'}]],(lang,r);print('migration raw',lang,2,'PASS',digest(enc(r)))

def test_graph():
 with tempfile.TemporaryDirectory() as t:
  d=pathlib.Path(t)
  n=[dict(id='a',op='sha',value='abc',deps=[]),dict(id='b',op='sha',value='x',deps=['a'])]
  legacy=Graph(dict(nodes=n),d);legacy.execute(); assert legacy.values['a']==digest(b'abc')
  g=Graph(dict(nodes=n,hash_version='framed-v1'),d);g.execute()
  for node in ['a','b']:assert g.values[node]==core(dict(op='eval',**g.task(node)))
  assert g.values['a']!=legacy.values['a']
 print('graph legacy/framed PASS')

if __name__=='__main__':
 test_migration();test_canonical_and_framing();test_raw_adversarial();test_graph()
