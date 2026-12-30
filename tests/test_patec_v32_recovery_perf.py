"""V3.2 recovery: exact V3.1 semantic parity, source mutation and rollback."""
import copy, hashlib, json, pathlib, sys, tempfile, unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'));sys.path.insert(0,str(ROOT/'tests'))
import patec_v31_recovery as old
import patec_v32_recovery as new
from test_patec_v31_recovery import fixture

def projection(result):
    return {k:v for k,v in result.items() if k not in ('registry_sha256','plan_sha256')}

class RecoveryV32(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=pathlib.Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def locked(self, rows,m,p):
        plan=m.plan(rows,m.registry_read(p));return m.relock(rows,plan['approval_sha256'],p)
    def test_original_1000_and_blind_parity(self):
        rows=[json.loads(x) for x in (ROOT/'fixtures/patec_1000.jsonl').read_text(encoding='utf8').splitlines()]
        gold={x['id']:x['label'] for x in map(json.loads,(ROOT/'fixtures/gold.jsonl').read_text(encoding='utf8').splitlines())}
        a=self.locked(rows,old,self.p/'old.json');b=self.locked(rows,new,self.p/'new.json')
        self.assertEqual(projection(a),projection(b));self.assertEqual(b['remaining_holds'],87);self.assertEqual(b['reexecuted'],0);self.assertEqual({x['id']:x['label'] for x in b['rows']},gold)
        (self.p/'old.json').unlink();(self.p/'new.json').unlink()
        for seed in (5321,5322,5323,5324,5325):
            rows,gold,_=fixture(seed);before=copy.deepcopy(rows)
            a=self.locked(rows,old,self.p/'old.json');b=self.locked(rows,new,self.p/'new.json')
            self.assertEqual(projection(a),projection(b));self.assertEqual(b['remaining_holds'],120);self.assertEqual(b['reexecuted'],60)
            self.assertEqual({x['id']:x['label'] for x in b['rows']},gold);self.assertEqual(rows,before)
        a=old.execute_locked(rows,self.p/'old.json');b=new.execute_locked(rows,self.p/'new.json');self.assertEqual(a,b)
    def test_relock_single_classification_pass(self):
        rows,_,_=fixture();p=self.p/'registry.json';plan=new.plan(rows,new.registry_read(p))
        with patch.object(old,'classify',wraps=old.classify) as classify:
            new.relock(rows,plan['approval_sha256'],p)
            self.assertEqual(classify.call_count,1)
    def test_stale_original_and_registry_migration(self):
        rows,_,_=fixture();p=self.p/'registry.json';plan=new.plan(rows,new.registry_read(p));rows[0]['text']+=';'
        with self.assertRaises(ValueError):new.relock(rows,plan['approval_sha256'],p)
        self.assertFalse(p.exists())
        self.locked(rows,old,p)
        with self.assertRaises(ValueError):new.registry_read(p)
    def test_empty_registry_does_not_dry_run_unapproved(self):
        rows,_,_=fixture();p=self.p/'registry.json'
        with patch.object(old,'dry_run',wraps=old.dry_run) as dr:
            r=new.execute_locked(rows,p)
            self.assertEqual(r['reexecuted'],0);self.assertEqual(r['remaining_holds'],180)
            if dr.called: self.assertEqual(dr.call_args.args[1],[])
    def test_runtime_pin_change_rolls_back(self):
        rows,_,_=fixture();p=self.p/'registry.json';self.locked(rows,new,p);before=p.read_bytes();plan=new.plan(rows,new.registry_read(p));pin=new.source_pin()
        original=old.selective_reexecute
        def changed(*args,**kwargs):
            out=original(*args,**kwargs)
            state['changed']=True
            return out
        state={'changed':False}
        with patch.object(new,'source_pin',side_effect=lambda:('0'*64 if state['changed'] else pin)),patch.object(old,'selective_reexecute',side_effect=changed):
            with self.assertRaises(ValueError):new.relock(rows,plan['approval_sha256'],p)
        self.assertEqual(p.read_bytes(),before);self.assertEqual(list(p.parent.iterdir()),[p])
    def test_rollback_preserves_registry(self):
        rows,_,_=fixture();p=self.p/'registry.json';self.locked(rows,new,p);before=p.read_bytes();plan=new.plan(rows,new.registry_read(p))
        with patch.object(old,'selective_reexecute',side_effect=ValueError('injected')):
            with self.assertRaises(ValueError):new.relock(rows,plan['approval_sha256'],p)
        self.assertEqual(p.read_bytes(),before);self.assertEqual(list(p.parent.iterdir()),[p])
    def test_private_candidate_gate_parity(self):
        rows,_,_=fixture(5329);classified=old.classify(rows)
        expected=old.dry_run(classified,old.propose(classified))
        with patch.object(old,'candidate',wraps=old.candidate) as parser:
            actual=new._verified_candidates(classified)
            self.assertEqual(parser.call_count,180)
        self.assertEqual(actual,expected)
        policies={expected[0]["policy_sha256"]:expected[0]["profile"]}
        self.assertEqual(new._verified_candidates(classified,policies),[p for p in expected if p["policy_sha256"] in policies])

    def test_registry_tamper_and_concurrent_change(self):
        rows,_,_=fixture();p=self.p/'registry.json';self.locked(rows,new,p)
        before=p.read_bytes();valid=json.loads(before);plan=new.plan(rows,new.registry_read(p))
        pol=next(iter(valid["policies"]));bad=copy.deepcopy(valid);bad["policies"]["0"*64]=bad["policies"].pop(pol)
        p.write_text(json.dumps(bad));self.assertRaises(ValueError,new.registry_read,p)
        p.write_text('{"version":"fake",'+before.decode()[1:]);self.assertRaises(ValueError,new.registry_read,p)
        p.write_bytes(before);original=old.selective_reexecute
        def changed(*args,**kwargs):
            result=original(*args,**kwargs)
            v=copy.deepcopy(valid);v["policies"].pop(pol);p.write_text(json.dumps(v))
            return result
        with patch.object(old,'selective_reexecute',side_effect=changed):
            self.assertRaises(ValueError,new.relock,rows,plan["approval_sha256"],p)
        self.assertNotIn(pol,json.loads(p.read_bytes())["policies"])
        self.assertEqual(list(p.parent.iterdir()),[p])

    def test_large_batch_selective_reuse(self):
        rows=[];gold={}
        for seed in range(9000,9050):
            r,g,_=fixture(seed);rows+=r;gold.update(g)
        p=self.p/'reg.json';result=self.locked(rows,new,p)
        self.assertEqual(result['remaining_holds'],6000);self.assertEqual(result['reexecuted'],3000);self.assertEqual(result['cached_unchanged'],7000)
        self.assertEqual({x['id']:x['label'] for x in result['rows']},gold)
        self.assertEqual(new.execute_locked(rows,p)['rows'],result['rows'])

if __name__=='__main__':unittest.main()

