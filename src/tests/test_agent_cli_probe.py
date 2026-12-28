import copy,json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/"src/cli"),str(ROOT/"tools")]
import agent_cli_probe as node
from agent_cli_probe_local import parse_codex_quota
class Probe(unittest.TestCase):
    def setUp(self): self.data=json.loads((ROOT/"fixtures/cli_probe/synthetic.json").read_text(),parse_int=float)
    def get(self): return node.run(node.NODE,self.data)
    def candidate(self): return self.get()["providers"][0]["route_candidate"]
    def test_valid(self):
        self.assertTrue(self.candidate()["quota_sufficient"])
        self.assertEqual(self.get(),self.get())
    def test_missing(self):
        self.data["records"][0]["quota_buckets"].pop()
        self.assertIsNone(self.candidate()["quota_sufficient"])
    def test_expired(self):
        self.data["records"][0]["quota_buckets"][1]["resets_at"]=1700000000
        self.assertIsNone(self.candidate()["quota_sufficient"])
    def test_low(self):
        self.data["records"][0]["quota_buckets"][0]["remaining_percent"]=10
        self.assertFalse(self.candidate()["quota_sufficient"])
    def test_cost_remains_unknown(self):
        self.data["records"][0]["zero_cost"]=None
        self.assertIsNone(self.candidate()["zero_cost"])
    def test_secret_rejected(self):
        self.data["records"][0]["email"]="test@example.invalid"
        with self.assertRaises(ValueError):self.get()
    def test_parse_codex_only(self):
        raw={"rateLimits":{"limitId":"codex","primary":{"usedPercent":40,"windowDurationMins":300,"resetsAt":1700000300,"secret":"never"}}}
        self.assertEqual(parse_codex_quota(raw),[{"bucket":"primary","remaining_percent":60,"window_minutes":300,"resets_at":1700000300}])
        self.assertEqual(parse_codex_quota({"rateLimits":{"limitId":"other","primary":{"usedPercent":30}}}),[])
