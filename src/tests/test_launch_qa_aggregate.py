import copy,json,subprocess,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'src/cli'))
import launch_qa_aggregate as py
NODE_JS="import fs from 'node:fs';import {run} from './src/cli/launch_qa_aggregate.mjs';try{console.log(JSON.stringify(run('qa.test_result_aggregate.v1',JSON.parse(fs.readFileSync(0,'utf8')))))}catch(e){console.error('invalid');process.exitCode=1}"
def k(node,backend,case):return {'node_id':node,'backend':backend,'case_id':case}
def o(key,status):return {**key,'status':status,'evidence_sha256':'a'*64}
class Aggregate(unittest.TestCase):
    def setUp(self):
        self.a=k('qa.first.v1','python','A');self.b=k('qa.first.v1','javascript','A');self.c=k('qa.second.v1','rust','B');self.d=k('qa.second.v1','cpp','C')
        self.data={'expected':[self.a,self.b,self.c,self.d],'observed':[o(self.a,'PASS'),o(self.b,'FAIL'),o(self.c,'HOLD')]}
    def js(self,data):return subprocess.run(['node','--input-type=module','-e',NODE_JS],input=json.dumps(data),text=True,encoding='utf-8',capture_output=True,cwd=ROOT)
    def same(self,data):
        a=py.run(py.NODE,data);b=self.js(data);self.assertEqual(b.returncode,0,b.stderr);self.assertEqual(a,json.loads(b.stdout));return a
    def reject(self,data):
        with self.assertRaises(ValueError):py.run(py.NODE,data)
        self.assertNotEqual(self.js(data).returncode,0)
    def test_mixed_and_order(self):
        r=self.same(self.data);self.assertEqual(r['totals'],{'expected':4,'observed':3,'passed':1,'failed':1,'held':2,'missing':1,'status':'FAIL'})
        self.assertEqual(r['actual_tests_performed'],0);self.assertEqual(r['extra_llm_calls'],0)
        d=copy.deepcopy(self.data);d['expected'].reverse();d['observed'].reverse();self.assertEqual(self.same(d),r)
        self.assertEqual([x['backend'] for x in r['by_backend']],['cpp','javascript','python','rust'])
    def test_pass_hold_and_empty(self):
        d=copy.deepcopy(self.data);d['observed']=[o(x,'PASS') for x in d['expected']];self.assertEqual(self.same(d)['totals']['status'],'PASS')
        d['observed'].pop();self.assertEqual(self.same(d)['totals']['status'],'HOLD')
        d['observed']=[];self.assertEqual(self.same(d)['totals']['missing'],4)
        d['observed']=[o(self.a,'HOLD')];self.assertEqual(self.same(d)['totals']['held'],4)
    def test_reject(self):
        cases=[]
        d=copy.deepcopy(self.data);d['expected'].append(self.a);cases.append(d)
        d=copy.deepcopy(self.data);d['observed'].append(o(self.a,'PASS'));cases.append(d)
        d=copy.deepcopy(self.data);d['observed'][0]['case_id']='unknown';cases.append(d)
        d=copy.deepcopy(self.data);d['observed'][0]['evidence_sha256']='SHORT';cases.append(d)
        d=copy.deepcopy(self.data);d['observed'][0]['status']='pass';cases.append(d)
        d=copy.deepcopy(self.data);d['expected'][0]['backend']='unknown';cases.append(d)
        d=copy.deepcopy(self.data);d['expected'][0]['case_id']='A\n';cases.append(d)
        d=copy.deepcopy(self.data);d['observed'][0]['proof']='untrusted';cases.append(d)
        cases.append({'expected':[],'observed':[]})
        cases.append({**self.data,'extra':True})
        for i,d in enumerate(cases):
            with self.subTest(case=i):self.reject(d)
if __name__=='__main__':unittest.main()
