"""Independent expected decision checks and actual module cross-language hashes."""
import json,hashlib,sys,subprocess,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'src/cli'))
import launch_phase1 as py
V=json.loads((ROOT/'src/tests/launch_phase1_vectors.json').read_text(encoding='utf8'))
def hash_value(v):
    return hashlib.sha256(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
class Phase1(unittest.TestCase):
    def test_decisions_native_js_parity(self):
        # Static, batched test harness; JSON fixture is not code.
        js="""import fs from 'node:fs';import {run} from './src/cli/launch_phase1.mjs';
        const rows=JSON.parse(fs.readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(rows.map(x=>{try{return {value:run(x.node_id,x.input)}}catch{return {rejected:true}}})));"""
        proc=subprocess.run(['node','--input-type=module','-e',js],cwd=ROOT,input=json.dumps(V,ensure_ascii=False),encoding='utf-8',capture_output=True,timeout=30)
        self.assertEqual(proc.returncode,0,proc.stderr)
        results=json.loads(proc.stdout);self.assertEqual(len(results),len(V))
        for c,j in zip(V,results):
            with self.subTest(c=c['name']):
                try:p=py.run(c['node_id'],c['input'])
                except (ValueError,TypeError):p=None
                if c['expected_status']=='reject':
                    self.assertIsNone(p);self.assertEqual(j,{'rejected':True});continue
                self.assertIsNotNone(p);self.assertEqual(p['status'],c['expected_status']);self.assertEqual(p,j.get('value'))
                for k,v in c['expected_fields'].items():self.assertEqual(p[k],v)
                h=p['result_sha256'];self.assertEqual(h,hash_value({k:v for k,v in p.items() if k!='result_sha256'}))
                self.assertEqual(p['external_actions'],0);self.assertEqual(p['extra_llm_calls'],0);self.assertTrue(p['advisory_only'])
    def test_policy_pin(self):
        self.assertEqual(py.POLICY,hashlib.sha256((ROOT/'docs/launch-v1.0/PLATFORM-RULES.md').read_bytes()).hexdigest())
if __name__=='__main__':unittest.main()

