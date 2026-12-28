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
    def test_actual_agy_shape_and_disabled_bucket(self):
        actual={"status":"SUCCESS","usage":{"total_tokens":0},"command":{"name":"usage","data":{"groups":[
            {"name":"Gemini Models","buckets":[{"id":"gemini-weekly","window":"weekly","remaining_fraction":1},
                                               {"id":"gemini-5h","window":"5h","remaining_fraction":1}]},
            {"name":"Claude and GPT models","buckets":[{"id":"3p-weekly","window":"weekly","remaining_fraction":0},
                {"id":"3p-5h","window":"5h","disabled":True,"remaining_fraction":1}]}]}},"secret":"synthetic-private"}
        out=node.parse_agy_usage(actual)
        self.assertEqual(out,[{"bucket":"gemini-5h","remaining_percent":100,"window_minutes":300,"resets_at":None},
          {"bucket":"gemini-weekly","remaining_percent":100,"window_minutes":10080,"resets_at":None},
          {"bucket":"third-party-weekly","remaining_percent":0,"window_minutes":10080,"resets_at":None}])
        self.assertNotIn("synthetic-private",json.dumps(out))
        row=self.data["records"][0];row.update(id="antigravity",source="agy_login_status",quota_source="agy_usage_json",quota_buckets=out)
        self.data["thresholds"]={"antigravity":{"buckets":["gemini-5h","gemini-weekly"],"min_remaining_percent":10}}
        self.assertIsNone(self.candidate()["quota_sufficient"]) # no invented reset
        bad=copy.deepcopy(actual);bad["status"]="FAILURE";self.assertEqual(node.parse_agy_usage(bad),[])
        bad=copy.deepcopy(actual);bad["command"]["data"]["groups"][0]["buckets"][0]["remaining_fraction"]=float("nan")
        self.assertEqual(node.parse_agy_usage(bad),[])
        bad=copy.deepcopy(actual);bad["command"]["data"]["groups"][0]["buckets"].append(bad["command"]["data"]["groups"][0]["buckets"][0])
        self.assertEqual(node.parse_agy_usage(bad),[])
    def test_actual_claude_auth_shape(self):
        self.assertTrue(node.parse_claude_auth({"loggedIn":True,"authMethod":"claude.ai","subscriptionType":"pro","account":"private"}))
        self.assertFalse(node.parse_claude_auth({"loggedIn":False}))
        self.assertIsNone(node.parse_claude_auth({"loggedIn":True,"authMethod":"api-key","subscriptionType":"pro"}))
        self.assertIsNone(node.parse_claude_auth({"loggedIn":"true","authMethod":"claude.ai","subscriptionType":"pro"}))
