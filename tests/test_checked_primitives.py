"""Shared checked primitives: public synthetic graph authoring, no project-specific code."""
import base64,copy,hashlib,json,statistics,subprocess,sys,time,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import nol
from src.cli import checked_primitives as primitive
from src.cli import nol_ref_geometry as geometry
MAX=2**32-1
IDS={"primitive.u32_compare.v1","primitive.u32_increment.v1","primitive.u32_multiply.v1","primitive.order_select_text.v1"}
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
def cli(req):
 t=time.perf_counter()
 p=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"ref","geometry","--input","-"],input=canonical(req),capture_output=True,timeout=45)
 return p.returncode,json.loads(p.stdout),(time.perf_counter()-t)*1000
def request(cat,payload=None):
 nodes={"cmp":"primitive.u32_compare.v1","pick":"primitive.order_select_text.v1","inc":"primitive.u32_increment.v1","mul":"primitive.u32_multiply.v1"}
 inputs={"a":"number","b":"number","count":"number","factor":"number","lo":"string","eq":"string","hi":"string"}
 ops=[{"op":"add_input","name":k,"type":v} for k,v in inputs.items()]
 ops += [{"op":"add_node","alias":a,"node_id":n,"version":cat[n]["version"],"source_sha256":cat[n]["source_sha256"]} for a,n in nodes.items()]
 ops += [{"op":"connect","source":a,"to":b,"guard":None} for a,b in [("$a","cmp.left"),("$b","cmp.right"),("cmp.order","pick.order"),("$lo","pick.lower"),("$eq","pick.equal"),("$hi","pick.higher"),("$count","inc.value"),("inc.incremented","mul.left"),("$factor","mul.right")]]
 ops += [{"op":"emit","name":"selected","source":"pick.outcome"},{"op":"emit","name":"product","source":"mul.product"}]
 return {"base":None,"expected_graph_sha256":None,"name":"shared_primitive_demo","ops":ops,"action":"run","input":payload or {"a":0,"b":0,"count":0,"factor":7,"lo":"lower","eq":"equal","hi":"higher"}}
def hold_or_raise(fn):
 try:r=fn()
 except (ValueError,KeyError,TypeError,SystemExit):return True
 return r.get("status")=="HOLD"
class PrimitiveTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.mods=nol.ref_modules();cls.parser=cls.mods["nol_ref_parser"];cls.rt=cls.mods["nol_ref_runtime"]
  cls.loaded=nol.automation_registry();cls.cat=cls.mods["nol_ref_catalog"].catalog(cls.loaded)
  runner,verify=nol.ref_session_runner(cls.loaded,cls.cat);cls.runner=staticmethod(runner);cls.verify=staticmethod(verify)
  cls.codec=nol.ref_artifact_modules()[0]["nol_ref_artifact"]
 def registry(self):return self.mods["nol_ref_registry"].GraphRegistry(self.cat,self.runner,verify_sources=self.verify)
 def test_atomic_domains_and_all_text_arms(self):
  d=primitive.run;cmp="primitive.u32_compare.v1";inc="primitive.u32_increment.v1";mul="primitive.u32_multiply.v1";pick="primitive.order_select_text.v1"
  self.assertEqual(set(primitive.IDS),IDS);self.assertEqual({self.cat[n]["source_sha256"] for n in IDS},{hashlib.sha256((ROOT/"src/cli/checked_primitives.py").read_bytes().decode("utf8").replace("\r\n","\n").encode()).hexdigest()})
  for a in (0,1,MAX-1,MAX):
   for b in (0,1,MAX-1,MAX):
    self.assertEqual(d(cmp,{"left":a,"right":b}),{"order":(a>b)-(a<b)})
  self.assertEqual(d(inc,{"value":MAX-1}),{"incremented":MAX});self.assertEqual(d(mul,{"left":MAX,"right":1}),{"product":MAX});self.assertEqual(d(mul,{"left":MAX,"right":0}),{"product":0})
  texts={"lower":"lower","equal":"equal","higher":"higher"}
  for value,which in [(-1,"lower"),(0,"equal"),(1,"higher")]:self.assertEqual(d(pick,{"order":value,**texts}),{"outcome":which})
  for v in (True,False,1.0,-1,MAX+1,None,"1"):
   for n,p in [(inc,{"value":v}),(cmp,{"left":v,"right":1}),(mul,{"left":1,"right":v})]:
    with self.subTest(n=n,v=v),self.assertRaises(ValueError):d(n,p)
  for n,p in [(inc,{"value":MAX}),(mul,{"left":MAX,"right":2}),(mul,{"left":65536,"right":65536}),(inc,{"value":1,"other":0}),(cmp,{"left":1}),(pick,{"order":True,**texts}),(pick,{"order":1.0,**texts}),(pick,{"order":2,**texts})]:
   with self.subTest(n=n,p=p),self.assertRaises(ValueError):d(n,p)
  for text in (""," ","\x00","\x7f","\u0080","\u200b","\u202e","\ud800","x"*81,"a\nb"):
   # unused arm must also be validated.
   with self.subTest(text=repr(text)),self.assertRaises(ValueError):d(pick,{"order":1,**texts,"lower":text})
  self.assertEqual(d(pick,{"order":-1,**texts,"lower":"안녕 café"}),{"outcome":"안녕 café"})
 def test_direct_graph_then_reuse_and_selective_demand(self):
  reg=self.registry();req=request(self.cat);clock=time.perf_counter()
  with patch.object(self.parser,"compile_source",side_effect=AssertionError("text parser forbidden")),patch.object(self.parser,"format_graph",side_effect=AssertionError("text renderer forbidden")),patch.object(self.parser,"_parse",side_effect=AssertionError("text parser forbidden")):
   fresh=geometry.execute(req,reg,self.parser,self.codec,self.rt);g=fresh["graph"];cold_ms=(time.perf_counter()-clock)*1000
   r={"base":g,"expected_graph_sha256":g["graph_sha256"],"ops":[],"action":"run","input":req["input"]}
   ts=[];last=None
   for _ in range(30):
    t=time.perf_counter();last=geometry.execute(r,reg,self.parser,self.codec,self.rt);ts.append((time.perf_counter()-t)*1000)
   self.assertEqual(last["result"]["outputs"],{"selected":"equal","product":7});self.assertEqual(last["result"]["executed_aliases"],[]);self.assertEqual(len(last["result"]["cached_aliases"]),4)
   delta=geometry.execute({**r,"input":{**r["input"],"a":11}},reg,self.parser,self.codec,self.rt)
   self.assertEqual(set(delta["result"]["executed_aliases"]),{"cmp","pick"});self.assertEqual(set(delta["result"]["cached_aliases"]),{"inc","mul"});self.assertEqual(delta["result"]["outputs"],{"selected":"higher","product":7})
   independent=self.registry().run(g,req["input"],requested_outputs=["product"]);self.assertEqual(set(independent["executed_aliases"]),{"inc","mul"});self.assertEqual(set(independent["dormant_aliases"]),{"cmp","pick"})
   pack=geometry.execute({k:v for k,v in {**r,"action":"pack"}.items() if k!="input"},reg,self.parser,self.codec,self.rt)
  blob=base64.b64decode(pack["package_base64"],validate=True)
  self.assertEqual(hashlib.sha256(blob).hexdigest(),pack["package_sha256"]);self.assertEqual(fresh["result"]["runtime_llm_calls"],0)
  print(json.dumps({"scope":"shared primitives only, no project-specific leaf generation","graph_sha256":g["graph_sha256"],"output_sha256":fresh["result"]["output_sha256"],"artifact_bytes":len(blob),"graph_bytes":len(canonical(g)),"direct_ops_bytes":len(canonical(req["ops"])),"cold_session_ms":cold_ms,"warm30_p50_ms":statistics.median(ts),"warm30_p95_ms":sorted(ts)[28],"cached4":True,"selective2":True,"runtime_llm_calls":0,"text_parser_calls":0}))
 def test_cli_and_rejected_wire_pin_float_overflow(self):
  req=request(self.cat);code,out,wall=cli(req);self.assertEqual(code,0,out);self.assertEqual(out["authoring_mode"],"DIRECT_GRAPH_IR")
  self.assertEqual(out["result"]["outputs"],{"selected":"equal","product":7})
  for key,val in [("a",1.0),("count",MAX),("factor",MAX),("lo","\u200b")]:
   bad={**req,"input":{**req["input"],key:val}}
   if key=="factor":bad["input"]["count"]=1
   code,out,_=cli(bad);self.assertTrue(code!=0 or out.get("status")=="HOLD",out)
  for edit in ("type","pin"):
   bad=copy.deepcopy(req)
   if edit=="type":next(x for x in bad["ops"] if x.get("to")=="mul.right")["source"]="$lo"
   else:next(x for x in bad["ops"] if x.get("op")=="add_node")["source_sha256"]="0"*64
   code,out,_=cli(bad);self.assertTrue(code!=0 or out.get("status")=="HOLD",out)
  for payload,expected in [({"value":7},8),({"value":1.0},None)]:
   p=subprocess.run([sys.executable,"-B",str(ROOT/"nol.py"),"run","primitive.u32_increment.v1","--input","-"],input=canonical(payload),capture_output=True,timeout=30)
   if expected is None:self.assertNotEqual(p.returncode,0)
   else:self.assertEqual(p.returncode,0,p.stdout);self.assertEqual(json.loads(p.stdout)["result"]["value"]["incremented"],expected)
  print(json.dumps({"actual_direct_cli_ms":wall,"negative_cli_cases":6}))
 def test_composer_explicit_units_and_unknown_units_hold(self):
  c=lambda typ,unit,role:{"type":typ,"unit":unit,"role":role}
  q={"name":"generic_unit_scope","inputs":{"count":c("number","u32.dimensionless.v1","primitive.increment.value"),"factor":c("number","u32.dimensionless.v1","primitive.multiply.right")},"outputs":{"product":c("number","u32.dimensionless.v1","primitive.product")},"values":{"count":4,"factor":7}}
  session=nol.ref_compose_session();ok=session("compose-run",q);self.assertEqual(ok["status"],"EXECUTED",ok);self.assertEqual(ok["execution"]["outputs"],{"product":35})
  bad=copy.deepcopy(q);bad["inputs"]["factor"]["unit"]="duration_ms.v1";self.assertEqual(session("compose-run",bad)["status"],"HOLD")
  self.assertTrue(IDS<=set(session("compose-catalog",{})["catalog"]))
if __name__=="__main__":unittest.main()
