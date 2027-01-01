"""Local synthetic negative controls for capture reviewer fixes."""
import json, os, pathlib, subprocess, sys, tempfile, unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
import wave1_capture_reuse as host
import wave1_task_capture as tasks
class ReviewGates(unittest.TestCase):
    def test_child_env_strict_allowlist_even_explicit_override(self):
        with patch.dict(os.environ,{'OPENAI_API_KEY':'SYNTHETIC_CANARY','NOL_TEST_SECRET':'escaped\\canary','PYTHONPATH':'untrusted'}),patch.object(host.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'{}','')) as spy:
            host.cli(['inspect','demo.add_one.v1'],env={'OPENAI_API_KEY':'SYNTHETIC_CANARY'})
            env=spy.call_args.kwargs['env'];self.assertNotIn('OPENAI_API_KEY',env);self.assertNotIn('NOL_TEST_SECRET',env);self.assertNotIn('PYTHONPATH',env)
            self.assertLessEqual(set(env),{'SystemRoot','WINDIR','PYTHONUTF8','PYTHONIOENCODING'})
    def test_reject_link_before_ledger_read(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/'tasks-ledger.json'
            with patch.object(pathlib.Path,'is_symlink',return_value=True),self.assertRaises(host.Fail):host.regular_ledger(p)
    def test_reuse_rejects_changed_pin_after_preflight(self):
        plan=tasks.fixtures()[0]['plan']
        with tempfile.TemporaryDirectory() as d:
            sd=pathlib.Path(d);tasks.run(sd,'capture',plan);pin=tasks.inspect(plan['node_id']);bad=dict(pin,source_sha256='f'*64)
            with patch.object(tasks,'inspect',side_effect=[pin,bad]),self.assertRaisesRegex(host.Fail,'source changed during reuse'):
                tasks.run(sd,'reuse',plan)
    def test_canonical_oracle_rejects_bool_int_substitution(self):
        plan=tasks.fixtures()[0]['plan'];expected=tasks.validate(plan);pin=tasks.inspect(plan['node_id']);r={'plan_sha256':tasks.digest(plan),'node_reference':pin,'result_sha256':tasks.digest(expected),'verified_output':dict(expected,should_fire=1),'runtime_llm_calls':0}
        with self.assertRaises(host.Fail):tasks.check_receipt(r,plan,pin)
if __name__=='__main__':unittest.main(verbosity=2)