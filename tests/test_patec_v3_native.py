import pathlib, sys,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from patec_v3_native import Native,b
class NativeParity(unittest.TestCase):
 def test_fixture_and_edges(self):
  with tempfile.TemporaryDirectory() as d:
   n=Native(d)
   cases=b.rows(ROOT/'fixtures/patec_1000.jsonl')
   mod,_=b.nol.automation_registry()[b.NODE]
   for c in cases:
    self.assertEqual(n.extract(c['task'],c['text']),mod.run(b.NODE,{'task':c['task'],'text':c['text']})['label'],c['id'])
   items=[('lead','intent=buy;machine=rolling_mill;verified=1\tINVALID'),('lead','intent=buy;machine=rolling_mill;verified=1\t'),('lead','\x1cintent=buy;machine=rolling_mill;verified=1\u2003'),('lead','intent=buy;machine=rolling_mill'),('lead','intent=buy;machine=rolling_mill;verified=1;verified=1'),('lead','intent=buy;machine=rolling_mill;verified=1;extra=X'),('x','a=b'),('quote','currency=EUR;qty=9;unit=9900'),('quote','currency=EUR;qty=09;unit=9900'),('quote','currency=EUR;qty=1;unit=0990'),('lead','intent=buy;machine=rolling_mill;verified=1'+' '*4100),('lead','intent=buy;machine=rolling_mill;verified=1\nINVALID')]
   for task,text in items:
    self.assertEqual(n.extract(task,text),mod.run(b.NODE,{'task':task,'text':text})['label'],repr(text))
   n.close()
if __name__=='__main__':unittest.main()

