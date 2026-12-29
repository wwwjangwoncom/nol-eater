"""Blind synthetic drift vectors; gold defined from latent fields before adapter execution."""
import hashlib,json,pathlib,sys,tempfile,unittest,copy,random
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
import patec_v31_recovery as m

def fixture(seed=3131):
    rng=random.Random(seed);rows=[];gold={}; classes={}
    for i in range(200):
        task=('lead','notice','mail','quote')[i%4]
        if task=='lead':
            fields={'intent':rng.choice(('buy','sell')),'machine':rng.choice(('rolling_mill','press','slitter')),'verified':str(rng.randrange(2))}; label='qualified' if (fields['intent'],fields['machine'],fields['verified'])==('buy','rolling_mill','1') else 'other'
        elif task=='notice':
            fields={'action':rng.choice(('buy','sell','award')),'state':rng.choice(('open','closed')),'machine':rng.choice(('rolling_mill','press'))};label=fields['action'] if fields['action'] in ('buy','sell') and fields['state']=='open' and fields['machine']=='rolling_mill' else 'other'
        elif task=='mail':
            fields={'purpose':rng.choice(('rfq','followup','spam','receipt')),'machine':rng.choice(('rolling_mill','press')),'attachment':str(rng.randrange(2))};label='opportunity' if fields['purpose'] in ('rfq','followup') and fields['machine']=='rolling_mill' else 'other'
        else:
            fields={'currency':rng.choice(('USD','EUR')),'qty':str(rng.randrange(1,10)),'unit':str(rng.randrange(10,100)*100)};label=f"{fields['currency']}:{int(fields['qty'])*int(fields['unit'])}"
        pairs=[k+'='+v for k,v in fields.items()]; rng.shuffle(pairs)
        # use block index, so each task sees every pattern independently
        mode=(i//4)%10; ident=f'BLIND-{seed}-{i:03d}'; expected=label
        if mode==0:text=';'.join(pairs)
        elif mode==1:text=';'.join(pairs+[pairs[0]])
        elif mode==2:text='\n'.join(pairs)
        elif mode==3:text='\n'.join(pairs+[pairs[0]])
        elif mode==4:text=';'.join(pairs[:-1]);expected='HOLD'
        elif mode==5:text=';'.join(pairs+[pairs[0].split('=')[0]+'=invalid']);expected='HOLD'
        elif mode==6:text=';'.join(pairs[:-1]+[pairs[-1].split('=')[0]+'=invalid']);expected='HOLD'
        elif mode==7:text=';'.join(pairs+['extra=1']);expected='HOLD'
        elif mode==8:text=';'.join(pairs[:2])+'\n'+pairs[2];expected='HOLD'
        else:text='\n'.join(pairs)+'\n';expected='HOLD'
        rows.append({'id':ident,'task':task,'text':text});gold[ident]=expected;classes[ident]=mode
    return rows,gold,classes

class Proof(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.p=pathlib.Path(self.tmp.name)/'reg.json'
    def tearDown(self):self.tmp.cleanup()
    def test_original_1000_preserved(self):
        rows=[json.loads(x) for x in (ROOT/'fixtures/patec_1000.jsonl').read_text().splitlines()]
        expected={x['id']:x['label'] for x in map(json.loads,(ROOT/'fixtures/gold.jsonl').read_text().splitlines())}
        plan=m.plan(rows,m.registry_read(self.p));self.assertEqual(plan['old_holds'],87);self.assertEqual(plan['recovery_candidates'],[])
        result=m.relock(rows,plan['approval_sha256'],self.p);self.assertEqual(result['reexecuted'],0);self.assertEqual({x['id']:x['label'] for x in result['rows']},expected)
    def test_blind_recovery_and_reuse(self):
        rows,gold,_=fixture(); before=copy.deepcopy(rows); plan=m.plan(rows,m.registry_read(self.p));self.assertEqual(plan['old_holds'],180);self.assertEqual(len(plan['recovery_candidates']),60);self.assertEqual(len(plan['unresolved_ids']),120)
        result=m.relock(rows,plan['approval_sha256'],self.p);self.assertEqual(result['reexecuted'],60);self.assertEqual(result['cached_unchanged'],140);self.assertEqual(result['remaining_holds'],120)
        self.assertEqual({x['id']:x['label'] for x in result['rows']},gold);self.assertEqual(rows,before)
        new,gold,_=fixture(3132);rep=m.execute_locked(new,self.p);self.assertEqual(rep['reexecuted'],60);self.assertEqual({x['id']:x['label'] for x in rep['rows']},gold)
    def test_stale_approval_and_lock(self):
        rows,_,_=fixture();plan=m.plan(rows,m.registry_read(self.p));rows[0]['text']+=';';self.assertRaises(ValueError,m.relock,rows,plan['approval_sha256'],self.p);self.assertFalse(self.p.exists())
        lock=self.p.with_name('reg.json.lock');lock.write_text('held');self.assertRaises(FileExistsError,m.relock,rows,'x',self.p);self.assertEqual(lock.read_text(),'held')
    def test_transaction_validation_rollback(self):
        rows,_,_=fixture();r=m.plan(rows,m.registry_read(self.p));m.relock(rows,r['approval_sha256'],self.p);old=self.p.read_bytes();r=m.plan(rows,m.registry_read(self.p))
        with patch.object(m,'selective_reexecute',side_effect=ValueError('injected')):self.assertRaises(ValueError,m.relock,rows,r['approval_sha256'],self.p)
        self.assertEqual(old,self.p.read_bytes());self.assertFalse(self.p.with_name('reg.json.lock').exists())
        with patch.object(m.os,'replace',side_effect=OSError('injected commit failure')):self.assertRaises(OSError,m.relock,rows,r['approval_sha256'],self.p)
        self.assertEqual(old,self.p.read_bytes());self.assertEqual(list(self.p.parent.iterdir()),[self.p])
    def test_mutated_candidate_and_bad_registry(self):
        rows,_,_=fixture();cl=m.classify(rows);p=m.propose(cl);p[0]['canonical']='intent=invalid';self.assertRaises(ValueError,m.dry_run,cl,p)
        self.p.write_text(json.dumps({'version':m.VERSION,'source_sha256':'bad','policies':{}}));self.assertRaises(ValueError,m.registry_read,self.p)
    def test_unknown_and_conflicts(self):
        for bad in ('intent=buy;intent=sell;machine=rolling_mill;verified=1','intent=buy;machine=rolling_mill;verified=1;','intent=buy\nmachine=rolling_mill\nverified=1\n','intent=buy;machine=rolling_mill;verified=1\n','intent=buy;machine=rolling_mill;verified=1;x=1'):
            self.assertIsNone(m.candidate('lead',bad,m.strict.CONTRACT))
    def test_duplicate_row_id(self):
        rows,_,_=fixture();self.assertRaises(ValueError,m.classify,rows+[rows[0]])

if __name__=='__main__':unittest.main()
