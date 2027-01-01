import sys, json, hashlib, unittest, subprocess, os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
CALLS=0
h=lambda v:hashlib.sha256(v.encode()).hexdigest()
class T(unittest.TestCase):
 def r(self,id,v):
  global CALLS
  CALLS+=1
  p=subprocess.run([sys.executable,str(ROOT/"nol.py"),"run",id,"--input",json.dumps(v)],cwd=ROOT,env={**os.environ,"PATH":""},capture_output=True,text=True,encoding="utf-8",timeout=10)
  x=json.loads(p.stdout)
  if p.returncode:
   self.assertEqual(x["error"]["code"],"SCHEMA");raise ValueError("Rejected bounded input")
  self.assertEqual(x["backend"],"python-automation");self.assertEqual(x["extra_llm_calls"],0)
  value=x["result"]["value"];self.assertEqual(x["result_sha256"],hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest())
  return value
 def test_daily(self):
  v={"date":"2028-02-29","github":{"repo":"example/project","stars":14.0,"forks":2., "issues":1},"tests":{"passed":57,"failed":0},"developers_responded":["@Example-A","example-a","Example_B"]}
  r=self.r("daily.midnight_stats.v1",v);self.assertEqual(r["developers_responded"],["example-a","example_b"]);self.assertEqual(r["drip_line"],"");self.assertTrue(r["verified"]);self.assertEqual(r["stats"]["tests"]["passed"],57);self.assertIn("result_sha256",r);self.assertEqual(r,self.r("daily.midnight_stats.v1",v))
  for p in [{"date":"2027-02-29"},{"github":dict(v["github"],stars=-1)},{"unexpected":True}]:
   with self.assertRaises(ValueError):self.r("daily.midnight_stats.v1",{**v,**p})
 def test_deals(self):
  def deal(id,**p):return {"id":id,"title":"Synthetic deal "+id,"carrier":"LG U+","expires":"2028-02-29","done":False,"distance_km":4.5,"location_tag":"Example area","url":"https://example.org/deal/"+id,**p}
  v={"today":"2028-02-29","deals":[deal("today"),deal("expired",expires="2028-02-28"),deal("done",done=True,expires="2028-02-28"),deal("other",carrier="SKT"),deal("far",distance_km=5.1),deal("all",carrier="ALL",expires="2028-03-01"),deal("escape",title="<script>alert(1)</script>",location_tag="A & B",distance_km=5)]}
  r=self.r("deals.board_html.v1",v);self.assertEqual([x["id"] for x in r["cards"]],["escape","today","all","done"]);self.assertIn("&lt;script&gt;",r["html"]);self.assertNotIn("<script>",r["html"]);self.assertIn('<article class="item">',r["html"]);self.assertIn('<a class="detail-btn" href="https://',r["html"]);self.assertIn("상세 보기 ↗",r["html"]);self.assertEqual({e["id"]:e["reason"] for e in r["exclusions"]},{"expired":"expired","other":"carrier_ineligible","far":"outside_radius"});self.assertEqual(r,self.r("deals.board_html.v1",v))
  with self.assertRaises(ValueError):self.r("deals.board_html.v1",dict(v,radius_km=6))
  for d in [deal("bad",url="javascript:alert(1)"),deal("bad",url="https://person@example.org"),deal("bad",distance_km=-1),deal("bad",starts="2028-03-05")]:
   with self.assertRaises(ValueError):self.r("deals.board_html.v1",dict(v,deals=[d]))
 def test_brief(self):
  def item(source,id,**p):return {"source":source,"id":id,"title":"Synthetic item","due":"2028-02-29","url":"https://example.org/item/"+id,"priority":"normal",**p}
  v={"today":"2028-02-29","items":[item("mail","today"),item("mail","today"),item("calendar","today"),item("notion","late",due="2028-02-27"),item("todo","hi",priority="high"),item("todo","future",due="2028-03-01"),item("mail","none",due=None,priority="high")]}
  r=self.r("briefing.rank_pack.v1",v);self.assertEqual(r["unique_count"],6);self.assertEqual([x["id"] for x in r["cards"]],["late","hi","today","today","future","none"]);self.assertEqual(r["dropped_duplicates_count"],1);self.assertEqual(r["with_dday"][0]["dday"],0);self.assertEqual(r["cards_json"],r["ranked"]);self.assertNotIn("dday",r["deduped"][0]);self.assertIn("result_sha256",r);numeric=self.r("briefing.rank_pack.v1",dict(v,items=[item("mail","a",priority=2),item("mail","b",priority=0)]));self.assertEqual([x["id"] for x in numeric["ranked"]],["b","a"])
  with self.assertRaises(ValueError):self.r("briefing.rank_pack.v1",dict(v,items=[item("mail","same"),item("mail","same",title="Conflict")]))
 def test_customs(self):
  ref=h("synthetic-A");other=h("synthetic-B");ev={"source_verified":True,"carrier_code":"TEST_CARRIER","waybill_sha256":ref,"shipment_event_sha256":h("synthetic-event"),"document_evidence":None}
  d={"kind":"CI","origin":"DE","verified":True,"linked_waybill_sha256":ref}
  v={"tracking_events_a":[dict(ev,document_evidence=d)],"tracking_events_b":[ev],"has_ci":True,"has_pl":True,"has_co":True,"dispatch_country":"US","claimed_origin":"DE","has_biz_cert":True,"subject_has_waybill":True}
  r=self.r("customs.shipment_verify.v1",v);self.assertTrue(r["same_shipment"]);self.assertTrue(r["ready_to_send"]);self.assertFalse(r["fta_applicable"]);self.assertFalse(r["filing_performed"]);self.assertTrue(self.r("customs.shipment_verify.v1",dict(v,has_co=False))["ready_to_send"]);self.assertEqual(self.r("customs.shipment_verify.v1",dict(v,has_co=False))["optional_missing_docs"],["CO"])
  for patch in [{"tracking_events_b":[dict(ev,source_verified=False)]},{"tracking_events_b":[dict(ev,waybill_sha256=other)]},{"tracking_events_b":[dict(ev,carrier_code="OTHER")]},{"tracking_events_b":[]}]:
   r=self.r("customs.shipment_verify.v1",dict(v,**patch));self.assertFalse(r["same_shipment"]);self.assertFalse(r["ready_to_send"])
  for patch in [{"claimed_origin":"US"},{"has_ci":False},{"has_pl":False},{"has_biz_cert":False},{"subject_has_waybill":False},{"dispatch_country":""}]:
   self.assertFalse(self.r("customs.shipment_verify.v1",dict(v,**patch))["ready_to_send"])
  with self.assertRaises(ValueError):self.r("customs.shipment_verify.v1",dict(v,tracking_events_b=[dict(ev,raw="synthetic")]))
 def test_contacts(self):
  # Fictional reserved example domain and reserved North American test numbers.
  required={"phone":"+1 202 555 0100","email":"sales@example.test","whatsapp":"+1 202 555 0101","wechat":"ExampleTeam","website":"example.test"}
  text="Tel: +1 202 555 0100\nEmail: sales@example.test\nWhatsApp: https://wa.me/12025550101\nWeChat: ExampleTeam\nhttps://example.test"
  v={"required_contacts":required,"outro_text":text,"description_text":text}
  r=self.r("patec.outro_contact_check.v1",v);self.assertTrue(r["ok"],r);self.assertTrue(r["advisory_only"]);self.assertFalse(r["independent_contact_verification"]);missing=self.r("patec.outro_contact_check.v1",dict(v,required_contacts=dict(required,phone=None,website="")));self.assertFalse(missing["ok"]);self.assertIn("phone",missing["missing_in_outro"]);self.assertIn("website",missing["missing_in_description"])
  for raw,expected in [("WhatsApp: +1 202 555 0100", "phone"),("WeChat: anotherTeam","wechat"),("http://notexample.test","website"),("sales@example.test.invalid","email")]:
    r=self.r("patec.outro_contact_check.v1",dict(v,outro_text=raw));self.assertIn(expected,r["missing_in_outro"])
  with self.assertRaises(ValueError): self.r("patec.outro_contact_check.v1",dict(v,extra="not accepted"))
if __name__=="__main__":
 result=unittest.main(exit=False)
 print(json.dumps({"tests":result.result.testsRun,"cli_calls":CALLS,"status":"PASS" if result.result.wasSuccessful() else "FAIL","empty_path":True,"extra_llm_calls":0}))
 sys.exit(0 if result.result.wasSuccessful() else 1)
