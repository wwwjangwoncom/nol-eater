"""Exact pure selection contract tests plus actual NOL CLI invocation."""
import json,sys,unittest,subprocess,pathlib,hashlib,itertools
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.cli.dev_test_selection import run
NODE='dev.test_selection.v1'
def h(v):return hashlib.sha256(v.encode()).hexdigest()
def row(p,v):return {'path':p,'sha256':h(v)}
class Tests(unittest.TestCase):
    def sample(self):
        return {'before':[row('a.py','1'),row('b.py','2'),row('test_a.py','a'),row('test_b.py','b')],
                'after':[row('a.py','3'),row('b.py','2'),row('test_a.py','a'),row('test_b.py','b')],
                'tests':[{'case_id':'test_a','dependency_paths':['a.py','test_a.py']},{'case_id':'test_b','dependency_paths':['b.py','test_b.py']}]}
    def test_selection_permutation_and_actual_cli(self):
        d=self.sample();z=run(NODE,d);self.assertEqual(z['status'],'READY')
        self.assertEqual([t['case_id'] for t in z['selected_cases']],['test_a'])
        self.assertEqual([t['case_id'] for t in z['unaffected_cases']],['test_b'])
        for b,a,t in itertools.product(itertools.permutations(d['before']),itertools.permutations(d['after']),itertools.permutations(d['tests'])):
            self.assertEqual(z,run(NODE,{'before':list(b),'after':list(a),'tests':list(t)}))
        p=subprocess.run([sys.executable,'-B',str(ROOT/'nol.py'),'run',NODE,'--input',json.dumps(d)],capture_output=True,encoding='utf-8')
        self.assertEqual(p.returncode,0,p.stderr);r=json.loads(p.stdout);self.assertEqual(r['result']['value'],z);self.assertEqual(r['extra_llm_calls'],0)
    def test_unknown_deletion_ambiguous_path_and_missing(self):
        d=self.sample();d['after'].append(row('uncovered.py','x'));self.assertEqual(run(NODE,d)['status'],'HOLD')
        d=self.sample();d['after']=[x for x in d['after'] if x['path']!='a.py'];self.assertEqual(run(NODE,d)['status'],'HOLD')
        d=self.sample();d['after'][0]['path']='A.py';self.assertEqual(run(NODE,d)['status'],'HOLD')
        d=self.sample();d['after'][0]['path']='../a.py';self.assertEqual(run(NODE,d)['status'],'HOLD')
        d=self.sample();d['tests'][0]['dependency_paths'].append('unknown.py');self.assertEqual(run(NODE,d)['status'],'HOLD')
    def test_addition_and_no_change_not_fake_test_pass(self):
        d=self.sample();d['before']=[x for x in d['before'] if x['path']!='a.py'];self.assertEqual(run(NODE,d)['status'],'READY')
        d=self.sample();d['before']=d['after'];r=run(NODE,d);self.assertEqual(r['status'],'READY');self.assertEqual(r['selected_cases'],[]);self.assertNotIn('PASS',json.dumps(r).replace('cache PASS',''))
if __name__=='__main__':unittest.main(verbosity=2)
