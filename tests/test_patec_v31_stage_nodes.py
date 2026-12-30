"""V3.1 pure role nodes via real NOL CLI subprocess; no registry writes."""
import subprocess,sys,pathlib,json,unittest,copy
ROOT=pathlib.Path(__file__).resolve().parents[1]
PREFIX='p_bench.recovery_'
ROWS=[{'id':'1','task':'lead','text':'intent=buy;intent=buy;machine=rolling_mill;verified=1'},{'id':'2','task':'lead','text':'intent=buy;machine=rolling_mill'}]
PIN='ec7c711e473c65fce3d7eec130f0cbb4f130e51f4f1a7c042bb5024dc2733252'
REG={'version':'patec.v31.recovery.v1','source_sha256':PIN,'policies':{}}
def node(name,data,ok=True):
    p=subprocess.run([sys.executable,'-B',str(ROOT/'nol.py'),'run',PREFIX+name+'.v1','--input',json.dumps(data)],capture_output=True,text=True)
    if not ok:
        assert p.returncode!=0,(name,p.stdout,p.stderr);return
    assert p.returncode==0,(name,p.stdout,p.stderr)
    r=json.loads(p.stdout);assert r['extra_llm_calls']==0;return r
class StageTest(unittest.TestCase):
    def test_five_stage_chain(self):
        a=node('classify',{'records':ROWS}); c=a['result']['value']['classified'];self.assertEqual([x['old_label'] for x in c],['HOLD','HOLD'])
        b=node('propose',{'classified':c}); p=b['result']['value']['proposals'];self.assertEqual(len(p),1)
        d=node('dry_run',{'classified':c,'proposals':p}); checked=d['result']['value']['checked'];self.assertEqual(checked[0]['new_label'],'qualified')
        plan=node('plan',{'records':ROWS,'registry':REG})['result']['value'];self.assertEqual(plan['source_sha256'],PIN);self.assertEqual(plan['unresolved_ids'],['2'])
        locked={**REG,'policies':{checked[0]['policy_sha256']:checked[0]['profile']}}
        base={'classified':c,'checked':checked,'registry':locked};r=node('replay',base);result=r['result']['value'];self.assertEqual([x['label'] for x in result['rows']],['qualified','HOLD']);self.assertEqual(result['reexecuted'],1);self.assertEqual(r['result_sha256'],node('replay',base)['result_sha256'])
        self.assertEqual(node('replay',{**base,'registry':REG})['result']['value']['reexecuted'],0)
    def test_tampered_classification_and_registry(self):
        c=node('classify',{'records':ROWS})['result']['value']['classified'];c[0]['old_label']='qualified';node('propose',{'classified':c},False)
        node('plan',{'records':ROWS,'registry':{**REG,'source_sha256':'wrong'}},False)
    def test_bad_candidate(self):
        c=node('classify',{'records':ROWS})['result']['value']['classified'];p=node('propose',{'classified':c})['result']['value']['proposals'];p[0]['canonical']='intent=invalid';node('dry_run',{'classified':c,'proposals':p},False)
if __name__=='__main__':unittest.main()
