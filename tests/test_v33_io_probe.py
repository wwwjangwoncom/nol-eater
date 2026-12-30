"""Actual loopback, tempfile, staged graph and transaction regression."""
import pathlib
import sys
import unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from tools.v33_io_probe import CASES, run, contract, markdown
from v2.host import raw


class IOProof(unittest.TestCase):
    def test_bad_contracts(self):
        for b in (b'{"schema":1,"schema":1,"value":"a"}',
                  raw({"schema": True, "value": "a"}),
                  raw({"schema": 2, "value": "a"}),
                  raw({"schema": 1, "value": "a", "extra": "x"}),
                  raw({"schema": 1, "value": 42}),
                  b'{"schema": NaN,"value":"a"}'):
            with self.subTest(value=b), self.assertRaises(ValueError):
                contract(b)

    def test_real_faults_and_deterministic_repeat(self):
        a, b = run(), run()
        self.assertEqual(a["verdict"], "PASS")
        self.assertEqual(a["result_sha256"], b["result_sha256"])
        self.assertEqual(a["result_sha256"], "e53c1de08b09fd96eb3ab0ce8bd383698ae5edae60b0a9077c568cdfd8f35980")
        self.assertEqual(a["deterministic"], b["deterministic"])
        self.assertEqual(a["deterministic"]["runtime_llm_calls"], 0)
        self.assertEqual(a["deterministic"]["silent_corruption"], 0)
        self.assertEqual(tuple(x["fault"] for x in a["deterministic"]["fault_cases"]), CASES)
        self.assertEqual(a["deterministic"]["fault_cases"][-1]["effect_count"], 1)
        self.assertEqual(a["deterministic"]["fault_cases"][-1]["transaction_exit_codes"], [4, 4])
        self.assertGreaterEqual(a["deterministic"]["discovery"]["node_count"], 10000)
        self.assertEqual(len(a["measurements"]["discovery"]["raw_ms"]["indexed_exact_100_lookup_ms"]), 10)
        self.assertIn(a["result_sha256"], markdown(a))


if __name__ == "__main__":
    unittest.main(verbosity=2)
