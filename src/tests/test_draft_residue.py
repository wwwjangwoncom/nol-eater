import hashlib,json,os,subprocess,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
POS=['pending owner review','AI-assisted draft; pending Owner REVIEW','owner review required','PRIVATE HUMAN WRITING BRIEF','DO NOT POST','TODO','TBD','[placeholder]',
     'pending\u00a0owner\u3000review','\u7d50\u8ad6\u306f\uff34\uff2f\u200b\uff24\uff2f\u3067\u3059','**DO** **NOT** **POST**','\u005b placeholder \u005d','&#91;placeholder&#93;','DO&nbsp;NOT&nbsp;POST','&#84;ODO','_TODO_']
NEG=['Ready to ship.','mastodon and orthodoxy','TODOist and subtodo','caf\u00e9todo','https://example.com/todo','https://example.com/path_TBD','A private human wrote a brief.']
def sha(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
def payload(node,body,title='',links=None):
 if node=='social.text_weight_check.v1':return {'platform':'peerlist','title':title,'body':body,'policy_sha256':'da2fec7663039fba7841823707057dcc7af8eefb62e47d8b932653778773ee7d','ai_assisted':False,'self_promotional':False}
 draft={'channel':'peerlist','title':title,'body':body,'links':links or [],'images':[],'author':'human'}
 return {'as_of':'2026-12-28','drafts':[{**draft,'source_sha256':sha(draft),'source_approved':True,'rules':{'checked_on':'2026-12-28','rules_sha256':'ab'*32,'source_url':'https://peerlist.io/rules','promotion_allowed':True,'author_allowed':True,'source_verified':True}}],'previous_content_sha256':[]}
NODE1='social.text_weight_check.v1';NODE2='promo.publish_pack.v1'
def verdict(node,v):
 if node==NODE1:return 'hold:forbidden_draft_residue' in v['reasons']
 r=next(x for x in v['channels'] if x['channel']=='peerlist')
 if 'forbidden_draft_residue' in r['reasons']:
  assert r['status']=='HOLD' and r['draft'] is None
  return True
 return False
class ResidueCLI(unittest.TestCase):
 def test_vectors(self):
  # All exact cases on both nodes, both title and body across designated examples.
  backends=[('python',[sys.executable,'-B','nol.py'],[]),('javascript',['node','nol.mjs'],[]),('rust',[sys.executable,'-B','nol.py'],['--backend','rust'])]
  if os.environ.get('NOL_TEST_CPP')=='1':backends.append(('cpp',[sys.executable,'-B','nol.py'],['--backend','cpp']))
  count=0
  for node in [NODE1,NODE2]:
   cases=[(v,True,'') for v in POS]+[(v,False,'') for v in NEG]+[('Ready.',True,'TODO')]
   for body,bad,title in cases:
    d=payload(node,body,title,[body] if body.startswith('https://') else None);expected=None
    for backend,cmd,extra in backends:
     with self.subTest(node=node,backend=backend,body=body,title=title):
      p=subprocess.run(cmd+['run',node,'--input','-']+extra,input=json.dumps(d).encode(),capture_output=True,cwd=ROOT,timeout=45)
      self.assertEqual(p.returncode,0,p.stdout.decode('utf8','replace'));value=json.loads(p.stdout);v=value['result']['value'];self.assertEqual(verdict(node,v),bad,v)
      if node==NODE1 and bad:self.assertNotEqual(v['status'],'PASS')
      self.assertEqual(value['extra_llm_calls'],0)
      if expected is None:expected=(v,value['result_sha256'])
      else:self.assertEqual((v,value['result_sha256']),expected)
      count+=1
  print('Actual CLI backend evaluations:',count)
if __name__=='__main__':unittest.main()
