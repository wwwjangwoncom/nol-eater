"""Independent recovery tests. Gold labels are used only after prediction."""
import json, pathlib, sys, unittest, tempfile, copy
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT)); sys.path.insert(0,str(ROOT/'tools'))
from patec_v3_recovery import analyze,relock,apply_locked_normalization

def row(i,text,task='lead'):
    return {'id':str(i),'task':task,'text':text}

def labels(report):
    records=report.get('rows',report.get('records',report.get('results',report.get('labels'))))
    return {r['id']:r['label'] for r in records}

class RecoveryTest(unittest.TestCase):
    def test_full_fixture(self):
        cases=[json.loads(x) for x in (ROOT/'fixtures/patec_1000.jsonl').read_text().splitlines()]
        redacted=[{k:v for k,v in x.items() if k!='variant'} for x in cases]
        report=analyze(redacted)
        actual=labels(report)
        expected={x['id']:x['label'] for x in map(json.loads,(ROOT/'fixtures/gold.jsonl').read_text().splitlines())}
        self.assertEqual(actual,expected); self.assertEqual(sum(v=='HOLD' for v in actual.values()),87)
    def test_safe_order_and_spacing(self):
        data=[row(1,'intent=buy;machine=rolling_mill;verified=1'),row(2,' VERIFIED = 1 ; INTENT = buy ; machine=rolling_mill ')]
        self.assertEqual(labels(analyze(data)),{'1':'qualified','2':'qualified'})
    def test_ambiguous(self):
        data=[row(1,'intent=buy;machine=rolling_mill'),row(2,'intent=buy;machine=rolling_mill;verified=1;intent=invalid'),row(3,'intent=invalid;machine=rolling_mill;verified=1'),row(4,'intent=buy;machine=rolling_mill;verified=1;x=1')]
        self.assertEqual(labels(analyze(data)),{str(i):'HOLD' for i in range(1,5)})
    def test_same_inputs_same_results(self):
        data=[row(1,'intent=buy;machine=rolling_mill;verified=1'),row(2,'intent=buy;machine=rolling_mill')]
        self.assertEqual(analyze(data),analyze(copy.deepcopy(data)))
    def test_input_unchanged(self):
        data=[row(1,' VERIFIED = 1 ; INTENT = buy ; machine=rolling_mill ')]
        before=copy.deepcopy(data); analyze(data); self.assertEqual(data,before)
    def test_no_variant_or_gold_dependence(self):
        a=row(1,'intent=invalid;machine=rolling_mill;verified=1'); b={**a,'variant':'normal','label':'qualified'}
        self.assertEqual(labels(analyze([a])),labels(analyze([b])))

    def test_same_violation_group(self):
        data=[row(1,'intent=buy;machine=rolling_mill'),row(2,'intent=sell;machine=press')]
        r=analyze(data); self.assertEqual(r['held'],2); self.assertEqual(r['group_count'],1)
    def test_duplicate_id_rejected(self):
        with self.assertRaises(ValueError): analyze([row(1,'x'),row(1,'y')])
    def test_relock_stale_and_transaction(self):
        data=[row(1,' VERIFIED = 1 ; INTENT = buy ; machine=rolling_mill '),row(2,'intent=buy;machine=rolling_mill')]
        proposal=analyze(data)
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/'registry.json'
            with self.assertRaises(ValueError): relock(data,'0'*64,p)
            self.assertFalse(p.exists())
            r=relock(data,proposal['approval_sha256'],p); self.assertEqual(r['status'],'COMMITTED'); self.assertEqual(r['holds_still_unresolved'],1)
            prev=p.read_bytes()
            with self.assertRaises(ValueError): relock(data+[row(3,'x')],proposal['approval_sha256'],p)
            self.assertEqual(p.read_bytes(),prev)
            self.assertEqual(apply_locked_normalization('lead',data[0]['text'],p)['state'],'LOCKED_NORMALIZATION')
            self.assertEqual(apply_locked_normalization('lead',data[1]['text'],p)['state'],'HOLD')
            self.assertEqual(relock(data,proposal['approval_sha256'],p),r)
    def test_invalid_text_and_unknown(self):
        data=[row(1,None),row(2,'x'*4097),row(3,'x','unknown')]
        self.assertEqual(labels(analyze(data)),{str(i):'HOLD' for i in range(1,4)})

if __name__=='__main__': unittest.main()

