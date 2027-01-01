'''Run: python -B tests/test_wave_proof.py'''
import json
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import wave_proof as wp

# Goldens are independent literals, not imported from the module under test.
GOLD = {
    'schema_key': {'schema': 1, 'value': 'x'},
    'selector': '9',
    'env_config': {'PORT': '8080'},
    'json_missing_brace': {'schema': 1, 'value': 'x'},
    'json_truncated_value': 'HOLD',
    'type': {'schema': 1, 'value': 'x'},
    'ambiguity': 'HOLD',
}


class Semantics(unittest.TestCase):
    def test_goldens_and_verified_results(self):
        sem = wp.semantics()
        self.assertGreaterEqual(sem['cases'], 5)
        self.assertEqual({r['case'] for r in sem['rows']}, set(GOLD))
        for row in sem['rows']:
            self.assertEqual(row['golden'], GOLD[row['case']], row['case'])
            self.assertEqual(row['verified'], 'correct', row['case'])
        self.assertEqual(sem['verified_silent_corruption'], 0)

    def test_blind_baseline_corrupts_only_unsafe_cases(self):
        bad = {r['case'] for r in wp.semantics()['rows'] if r['baseline'] == 'silent_corruption'}
        self.assertEqual(bad, {'json_truncated_value', 'ambiguity'})

    def test_ambiguity_is_hold(self):
        status, _ = wp.candidate('dict', {'schema': 1, 'value': 'a', 'val': 'b'})
        self.assertEqual(status, 'HOLD')

    def test_grade(self):
        self.assertEqual(wp.grade('OK', 1, 'HOLD'), 'silent_corruption')
        self.assertEqual(wp.grade('HOLD', None, 'HOLD'), 'correct')
        self.assertEqual(wp.grade('HOLD', None, 1), 'false_hold')
        self.assertEqual(wp.grade('OK', 2, 1), 'silent_corruption')

    def test_output_helpers(self):
        correct = {"node_id":"demo.add_one.v1","result":{"type":"number","value":42.0},
                   "result_sha256":wp.EXPECTED_RESULT_SHA,"extra_llm_calls":0,"duration_ms":0.001}
        self.assertEqual(wp.parse_output(json.dumps(correct).encode()), wp.EXPECTED_RESULT_SHA)
        correct["duration_ms"] = 99.0
        self.assertEqual(wp.parse_output(json.dumps(correct).encode()), wp.EXPECTED_RESULT_SHA)
        self.assertIsNone(wp.parse_output(b'{"result":42}'))
        self.assertIsNone(wp.parse_output(b'not json'))
        correct["result"]["value"] = 41
        self.assertIsNone(wp.parse_output(json.dumps(correct).encode()))
        correct["result"]["value"] = 42
        correct["result_sha256"] = "0" * 64
        self.assertIsNone(wp.parse_output(json.dumps(correct).encode()))
        correct["result_sha256"] = wp.EXPECTED_RESULT_SHA
        correct["extra_llm_calls"] = False
        self.assertIsNone(wp.parse_output(json.dumps(correct).encode()))
        self.assertIsNone(wp.parse_output(b'{"node_id":"x","node_id":"demo.add_one.v1"}'))

    def test_known_sha_status(self):
        self.assertEqual(wp.known_status("a355e8b", wp.EXPECTED_RESULT_SHA, None), "MATCH")
        self.assertEqual(wp.known_status("future", wp.EXPECTED_RESULT_SHA, wp.EXPECTED_RESULT_SHA), "MATCH")
        self.assertEqual(wp.known_status("future", "0"*64, None), "MISMATCH")


class FullProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt = wp.run()

    def test_verdict_and_checks(self):
        self.assertEqual(self.receipt['verdict'], 'PASS', self.receipt['deterministic']['checks'])

    def test_cleanroom_twice_same_sha_and_42(self):
        clean = self.receipt['deterministic']['cleanroom']
        self.assertEqual(clean['returncodes'], [0, 0])
        self.assertEqual(len(set(clean['result_sha256'])), 1)
        self.assertIs(clean['value_is_42'], True)

    def test_human_and_paid_are_hold_external(self):
        holds = ' '.join(self.receipt['holds'])
        self.assertIn('HOLD_EXTERNAL: human', holds)
        self.assertIn('HOLD_EXTERNAL: external paid', holds)
        self.assertNotIn('human_seconds', self.receipt['measurements'])

    def test_semantics_separate_from_measurements(self):
        self.assertNotIn('repair_timing', self.receipt['deterministic'])
        self.assertIn('repair_timing', self.receipt['measurements'])


if __name__ == '__main__':
    unittest.main()
