import pathlib,sys,tempfile,unittest,subprocess,json,urllib.request,urllib.error,time,hashlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src/ide'))
from workspace import Workspace
from lsp_workspace import Mirror,HoldError,ui_to_lsp,_pos_to_offset
import lsp_client
from unittest.mock import patch
from lsp_client import _safe_extract_pyright, _resolve_node, _trusted_node_for_launch
class Safety(unittest.TestCase):
 def test_utf16_and_mirror_cas(self):
  self.assertEqual(ui_to_lsp('😀x\r\ny',1,2),{'line':0,'character':2})
  self.assertEqual(_pos_to_offset('😀x\r\ny',{'line':1,'character':1}),5)
  with self.assertRaises(HoldError):_pos_to_offset('😀x',{'line':0,'character':1})
  with tempfile.TemporaryDirectory() as w,tempfile.TemporaryDirectory() as s:
   root=pathlib.Path(w).resolve(strict=True);(root/'a.py').write_text('abc\n',encoding='utf8');(root/'b.py').write_text('q=1\n',encoding='utf8')
   (root/'.git').mkdir();(root/'.git'/'ignore.py').write_text('bad',encoding='utf8')
   m=Mirror(Workspace(root),pathlib.Path(s).resolve(strict=True));m.snapshot();self.assertEqual(set(m.documents),{'a.py','b.py'})
   change={'range':{'start':{'line':0,'character':0},'end':{'line':0,'character':3}},'newText':'xyz'}
   e=m.preview_edit({'changes':{m.uri('a.py'):[change]}})
   self.assertEqual(e[0]['text'].strip(),'xyz');self.assertEqual((root/'a.py').read_text().strip(),'abc')
   with self.assertRaises((HoldError,ValueError)):m.preview_edit({'changes':{m.uri('a.py'):[change],m.uri('a.py').replace('a.py','%61.py'):[change]}})
   with self.assertRaises((HoldError,ValueError)):m.preview_edit({'changes':{'file:///outside.py':[change]}})
   with self.assertRaises(HoldError):m.preview_edit({'documentChanges':[{'kind':'rename','oldUri':m.uri('a.py')}]})
   (root/'b.py').write_text('changed=2\n',encoding='utf8')
   with self.assertRaises(HoldError):m.preview_edit({'changes':{m.uri('a.py'):[change]}})
 def test_node_executable_cap_and_pin(self):
  self.assertEqual(lsp_client.MAX_TAR_BYTES,100*1024*1024)
  self.assertEqual(lsp_client.MAX_NODE_BYTES,256*1024*1024)
  with tempfile.TemporaryDirectory() as w,tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(w).resolve(strict=True);node=pathlib.Path(d).resolve(strict=True)/'node'
   # Tiny fixtures exercise the exact streaming bounds without allocating 256 MiB in every CI job.
   with patch.object(lsp_client,'MAX_NODE_BYTES',8):
    node.write_bytes(b'12345678');path,pin=_resolve_node(node,root)
    self.assertEqual(_trusted_node_for_launch(path,pin),path)
    node.write_bytes(b'87654321')
    with self.assertRaises(HoldError):_trusted_node_for_launch(path,pin)
    node.write_bytes(b'123456789')
    with self.assertRaises(ValueError):_resolve_node(node,root)
    with self.assertRaises(ValueError):_trusted_node_for_launch(path,pin)
   inside=root/'node';inside.write_bytes(b'node')
   with self.assertRaises(ValueError):_resolve_node(inside,root)
 def test_bad_tarball_refused(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'fake.tgz';p.write_bytes(b'fake')
   with self.assertRaises(ValueError):_safe_extract_pyright(p,pathlib.Path(d)/'out')
def live(node,tar):
 with tempfile.TemporaryDirectory(prefix='nol-lsp-proof-') as w:
  root=pathlib.Path(w).resolve(strict=True)
  a='def greet(name: str) -> str:\n    return "Hi " + name\n'
  b='from a import greet\nvalue = greet(42)\n'
  (root/'a.py').write_text(a,encoding='utf8',newline='\n')
  (root/'b.py').write_text(b,encoding='utf8',newline='\n')
  p=subprocess.Popen([sys.executable,'-B',str(ROOT/'nol.py'),'ide',str(root),'--port','0','--no-browser',
     '--allow-lsp','--lsp-node',str(pathlib.Path(node).resolve()),'--lsp-pyright-tarball',str(pathlib.Path(tar).resolve())],
     stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8')
  try:
   launch=json.loads(p.stdout.readline());url=launch['url'];token=launch['token']
   def req(action,**kwargs):
    data=json.dumps({'action':action,**kwargs}).encode()
    h={'X-NOL-Session':token,'Origin':url,'Content-Type':'application/json'}
    with urllib.request.urlopen(urllib.request.Request(url+'/api/lsp',data=data,headers=h),timeout=45) as r:return json.loads(r.read())
   t=time.perf_counter()
   x=req('definition',path='b.py',line=2,column=10,text=b)
   assert x['status']=='OK' and x['locations'][0]['path']=='a.py',x
   first=time.perf_counter()-t
   x=req('references',path='b.py',line=2,column=10,text=b)
   assert x['status']=='OK' and len(x['locations'])>=3,x
   refs=len(x['locations'])
   x=req('diagnostics',path='b.py',text=b)
   assert x['status']=='OK' and x['diagnostics'] and any('Literal[42]' in d['message'] and 'str' in d['message'] for d in x['diagnostics']),x
   diag=len(x['diagnostics'])
   x=req('rename_preview',path='b.py',line=2,column=10,text=b,new_name='welcome')
   assert x['status']=='OK' and x['preview_only'] and {z['path'] for z in x['edits']}=={'a.py','b.py'},x
   assert all('welcome' in z['text'] for z in x['edits'])
   ren=len(x['edits'])
   x=req('completion',path='b.py',line=3,column=4,text=b+'gre')
   assert x['status']=='OK' and any(z.get('label')=='greet' for z in x['items']),x
   assert (root/'a.py').read_text()==a and (root/'b.py').read_text()==b
   print(json.dumps({'status':'PASS','engine':'Pyright 1.1.414','definition':'a.py','references':refs,'diagnostics':diag,'rename_files':ren,'completion':'greet','source_unchanged':True,'lazy_start_s':round(first,3)}))
   req('refresh')
  finally:
   p.terminate();p.wait(timeout=10)
   p.stdout.close();p.stderr.close()
if __name__=='__main__':
 if len(sys.argv)==4 and sys.argv[1]=='--live':
  node,tar=sys.argv[2:];result=unittest.main(argv=[sys.argv[0]],exit=False).result
  if not result.wasSuccessful():raise SystemExit(1)
  live(node,tar)
 else:unittest.main()
