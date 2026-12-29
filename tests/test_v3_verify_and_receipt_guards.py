import ast, hashlib, json, pathlib, subprocess, sys, unittest
from unittest import mock
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tools import patec_contract_adversarial as adversarial

class VerifyGates(unittest.TestCase):
    def test_no_bare_asserts(self):
        tree = ast.parse((ROOT/'v3/verify.py').read_bytes())
        self.assertFalse(any(isinstance(n,ast.Assert) for n in ast.walk(tree)))

    def test_runtime_gates_normal_and_optimized(self):
        code = """
from v3 import verify
from unittest.mock import patch
from types import SimpleNamespace
tests = [
    lambda: verify.gate({'python':b'x'}),
    lambda: verify.run(['ignored']),
    lambda: verify.gate({k:(b'y' if k=='cpp' else b'x') for k in ('python','js','rust','cpp')})
]
with patch.object(verify.subprocess,'run',return_value=SimpleNamespace(returncode=2,stderr=b'failed',stdout=b'')):
    for test in tests[:2]:
        try: test()
        except AssertionError: pass
        else: raise RuntimeError('expected fail closed')
with patch.object(verify,'run',return_value=b'{"verified":4}'):
    try: tests[2]()
    except AssertionError: pass
    else: raise RuntimeError('expected parity mismatch failure')
    print('three negative guards PASS')
"""
        for flags in ([],['-O']):
            p=subprocess.run([sys.executable,'-B',*flags,'-c',code],cwd=ROOT,capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertIn('three negative guards PASS',p.stdout)

    def test_optimized_cli_rejects_without_proof(self):
        p=subprocess.run([sys.executable,'-B','-O','-m','v3.verify'],cwd=ROOT,capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)
        self.assertIn('verification CLI requires non-optimized Python',p.stderr)

class ContractReceipt(unittest.TestCase):
    def test_cwd_independent_and_no_frozen_write(self):
        witness=ROOT/'tests/fixtures/v3_contract_guard_witness.json'
        fixture=json.loads(witness.read_text(encoding='utf8'))
        self.assertEqual(fixture['schema'],'nol.synthetic-contract-witness.v1')
        self.assertEqual(fixture['cases'],[dict(task=t,text=x,gold=g) for t,x,g in adversarial.cases])
        protected=[witness]
        historical=ROOT/'reports/patec-3way-proof/contract_adversarial.json'
        if historical.is_file():
            self.assertEqual([dict(task=row['task'],text=row['text'],gold=row['gold']) for row in json.loads(historical.read_text(encoding='utf8'))['cases']],fixture['cases'])
            protected.append(historical)
        expected={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
        for cwd,flags in ((ROOT,[]),(ROOT.parent,['-O'])):
            p=subprocess.run([sys.executable,'-B',*flags,str(ROOT/'tools/patec_contract_adversarial.py')],cwd=cwd,capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertIn('ADVERSARIAL PASS 18',p.stdout)
            receipt=json.loads(p.stdout.split('\n',1)[1])
            self.assertEqual(receipt['status'],'PASS')
            self.assertEqual(receipt['pass_count'],18)
        self.assertEqual({p:hashlib.sha256(p.read_bytes()).hexdigest() for p in protected},expected)

    def test_reject_historical_output(self):
        p=subprocess.run([sys.executable,'-B',str(ROOT/'tools/patec_contract_adversarial.py'),'--output','reports/patec-3way-proof/contract_adversarial.json'],cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(p.returncode,2)
        self.assertIn('must be a JSON file under reports/v3-master-upgrade',p.stderr)

    def test_failed_cli_never_writes(self):
        bad=mock.Mock(returncode=0,stdout='{}')
        with mock.patch.object(adversarial.subprocess,'run',return_value=bad), mock.patch.object(adversarial.tempfile,'NamedTemporaryFile',side_effect=RuntimeError('must not open output')):
            with mock.patch('sys.stderr'):
                self.assertEqual(adversarial.main(['--output','reports/v3-master-upgrade/test_nonexistent_failure.json']),2)
        self.assertFalse((ROOT/'reports/v3-master-upgrade/test_nonexistent_failure.json').exists())

if __name__=='__main__':
    unittest.main(verbosity=2)
