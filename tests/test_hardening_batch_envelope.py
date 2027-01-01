import hashlib,json,pathlib,sys,time,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import nol
class Key(str):
    def __hash__(self):return hash("label")
    def __eq__(self,other):return other=="label"
class ReceiptTests(unittest.TestCase):
    def test_exact_immutable_receipts(self):
        rows=[{"label":"HOLD"},{Key("other-key"):"HOLD"},{"label":"HOLD"},{"label":"한글"},{"label":1},{"other":"HOLD"}, {"label":"한글"}]
        got=nol._patec_batch_envelope("fixture",rows,{"actual_backend":"test"},time.perf_counter());expected=hashlib.sha256()
        for row,r in zip(rows,got["rows"]):
            raw=json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf8");expected.update(raw+b"\n");self.assertEqual(hashlib.sha256(raw).hexdigest(),r["result_sha256"]);self.assertIs(r["result"]["value"],row)
        self.assertEqual(got["result_sha256"],expected.hexdigest());self.assertIsNot(got["rows"][0]["result"]["value"],got["rows"][2]["result"]["value"])
if __name__=="__main__":unittest.main()
