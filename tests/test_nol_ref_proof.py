"""Actual locked graph proof certificate and finite-domain counterexamples."""
import copy,json,hashlib,sys,subprocess,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import nol
from src.cli.nol_ref_catalog import catalog
from src.cli.nol_ref_parser import compile_source,NolDiagnostic
from src.cli.nol_ref_registry import GraphRegistry
from src.cli.nol_ref_runtime import _encode,_sha
from src.cli.nol_ref_proof import issue_certificate,verify_certificate,_run_finite_property,_normalize_receipt,_verify_static,_observe
SAMPLE=ROOT/'examples/nol-ref/selfhost.nol';PARENT=ROOT/'examples/nol-ref/parent.nol';INPUT=ROOT/'examples/nol-ref/selfhost-input.synthetic.json';PROPERTY='selected_cases_exact_finite.v1'
class Proof(unittest.TestCase):
 def setUp(self):
  self.loaded=nol.automation_registry();self.cat=catalog(self.loaded);self.run_node,self.check=nol.ref_session_runner(self.loaded,self.cat);self.reg=GraphRegistry(self.cat,self.run_node,verify_sources=self.check);self.source=SAMPLE.read_text(encoding='utf-8');self.payload=json.loads(INPUT.read_bytes())
 def call(self,*args,raw=None):
  p=subprocess.run([sys.executable,'-B',str(ROOT/'nol.py'),'ref',*args],input=raw,capture_output=True,timeout=30);return p.returncode,json.loads(p.stdout)
 def test_actual_repeat_and_forgery(self):
  first=issue_certificate(self.source,self.payload,self.reg,property_id=PROPERTY)
  for _ in range(10):self.assertEqual(issue_certificate(self.source,self.payload,self.reg,property_id=PROPERTY),first)
  self.assertTrue(verify_certificate(first,self.source,self.payload,self.reg,property_id=PROPERTY))
  self.assertEqual(len(first['property_proof']['cases']),4);self.assertEqual(first['property_proof']['cases'][0]['observed_selected'],[]);self.assertEqual(first['property_proof']['cases'][-1]['observed_selected'],['A','AB','B']);self.assertEqual(first['property_proof']['node_pin']['source_sha256'],self.cat['dev.test_selection.v1']['source_sha256'])
  self.assertEqual(first['output_sha256'],'00c67b4551aff58ca3389f0fbdd39097eb73169fc41807d423faafed062a5e5a')
  b=copy.deepcopy(first);b['output_sha256']='0'*64;b.pop('certificate_sha256');b['certificate_sha256']=_sha(_encode(b))
  with self.assertRaises((ValueError,KeyError,TypeError)):verify_certificate(b,self.source,self.payload,self.reg,property_id=PROPERTY)
  bad=dict(self.payload,as_of=self.payload['as_of']+1)
  with self.assertRaises((ValueError,KeyError,TypeError)):verify_certificate(first,self.source,bad,self.reg,property_id=PROPERTY)
  print(json.dumps({'actual_repeat_N':10,'certificate_sha256':first['certificate_sha256'],'output_sha256':first['output_sha256'],'runtime_llm_calls':0,'scope':'finite property plus source-bound graph proof, not formal language semantics'}))
 def test_unknown_property_and_counterexample(self):
  with self.assertRaises((ValueError,KeyError,TypeError)):issue_certificate(self.source,self.payload,self.reg,property_id='unknown.v1')
  def falsified(n,p):
   result=self.run_node(n,p);r=copy.deepcopy(result);r['result']['value']['selected_cases']=[];r['result_sha256']=_sha(_encode(r['result']['value']));return r
  with self.assertRaises((ValueError,KeyError,TypeError)):_run_finite_property(PROPERTY,falsified,self.cat["dev.test_selection.v1"])
 def test_invalid_effect_cycle_edges_and_tampered_static_proof(self):
  cert=issue_certificate(self.source,self.payload,self.reg)
  for field in ('topo_order','static_requested_ancestors','wires','nodes'):
   b=copy.deepcopy(cert);b['static_proof'][field]=[];b.pop('certificate_sha256');b['certificate_sha256']=_sha(_encode(b))
   with self.assertRaises((ValueError,KeyError,TypeError)):verify_certificate(b,self.source,self.payload,self.reg)
  impure=copy.deepcopy(self.cat);impure['dev.test_selection.v1']['effect']='external';reg=GraphRegistry(impure,self.run_node,verify_sources=self.check)
  with self.assertRaises((ValueError,KeyError,TypeError)):issue_certificate(self.source,self.payload,reg)
  # Actual type-incompatible source wire, missing input and cycle, not a mock parser.
  for text in (self.source.replace('$prior>index.files','$as_of>index.files'),self.source.replace('$prior>index.files',''),self.source.replace('$prior>index.files','index.files>index.files')):
   self.assertNotEqual(text,self.source)
   with self.assertRaises((ValueError,KeyError,TypeError)):issue_certificate(text,self.payload,self.reg)
 def test_actual_receipt_fault_injection_rejected(self):
  g=compile_source(self.source,self.cat);raw=self.reg.run(g,self.payload)
  _,_,req,closure=_verify_static(g,self.cat,{},None,frozenset())
  def normalized(receipt):return _normalize_receipt(receipt,g,self.cat,{}, {},self.payload,req,closure)
  self.assertTrue(normalized(raw))
  for mutation in ('duplicate','malformed_alias','bad_branch','missing_node','external'):
   bad=copy.deepcopy(raw)
   if mutation=='duplicate':bad['executed_aliases'].append(bad['executed_aliases'][0])
   elif mutation=='malformed_alias':bad['executed_aliases']='build'
   elif mutation=='bad_branch':bad['active_branch_choices']['build.after']['selected_source']='$catalog_prior'
   elif mutation=='missing_node':bad['node_receipts'].pop(next(iter(bad['node_receipts'])))
   else:bad['external_actions']=[]
   with self.assertRaises((ValueError,KeyError,TypeError)):normalized(bad)
 def test_nested_reference_and_demand(self):
  child=compile_source(self.source,self.cat);self.reg.attach(child);parent=PARENT.read_text(encoding='utf-8')
  cert=issue_certificate(parent,self.payload,self.reg,child_graphs=[child],requested_outputs=['parity']);self.assertEqual(cert['output_sha256'],'f19427b4a5655c98a7cc755a56b552ea469cb0ccbdcd7d700b0c833d7bd520f7')
  self.assertTrue(verify_certificate(cert,parent,self.payload,self.reg,child_graphs=[child],requested_outputs=['parity']))
  self.reg.detach('graph.selfhost.v1')
  with self.assertRaises((ValueError,KeyError,TypeError)):verify_certificate(cert,parent,self.payload,self.reg,child_graphs=[child],requested_outputs=['parity'])
 def test_guarded_demand_and_exact_epoch_unit(self):
  true=issue_certificate(self.source,self.payload,self.reg,requested_outputs=['parity'])
  other=dict(self.payload,apply_change=False);false=issue_certificate(self.source,other,self.reg,requested_outputs=['parity'])
  self.assertEqual(true['semantic_receipt']['demanded_aliases'],['build','delta']);self.assertEqual(false['semantic_receipt']['demanded_aliases'],['build'])
  self.assertIn('delta',false['static_proof']['static_requested_ancestors']);self.assertIn('delta',false['semantic_receipt']['dormant_aliases'])
  with self.assertRaises((ValueError,KeyError,TypeError)):issue_certificate(self.source,dict(self.payload,as_of=0.0),self.reg,requested_outputs=['parity'])
 def test_proof_uses_builtin_pinned_host_not_caller_callbacks(self):
  expected=issue_certificate(self.source,self.payload,self.reg,property_id=PROPERTY)
  def forbidden(*args,**kwargs):
   self.fail('caller callback used as proof evidence')
  caller=GraphRegistry(self.cat,forbidden,verify_sources=forbidden)
  actual=issue_certificate(self.source,self.payload,caller,property_id=PROPERTY)
  self.assertEqual(actual,expected)
  self.assertTrue(verify_certificate(expected,self.source,self.payload,caller,property_id=PROPERTY))

 def test_actual_producer_guard_and_nested_input_reconciliation(self):
  source=self.source.replace('$manifest_before>select.before',
      '$manifest_before>select.before?build.parity\n$manifest_after>select.before?!build.parity')
  graph=compile_source(source,self.cat)
  runner,witness=_observe(self.run_node)
  observed=GraphRegistry(self.cat,runner,verify_sources=self.check)
  raw=observed.run(graph,self.payload,['selection'])
  _,_,req,closure=_verify_static(graph,self.cat,{},['selection'],frozenset())
  normalized=_normalize_receipt(raw,graph,self.cat,{}, {},self.payload,req,closure,witness)
  self.assertTrue(normalized)
  self.assertEqual(raw['active_branch_choices']['select.before']['selected_source'],'$manifest_before')
  # A rejected inconsistent synthetic receipt must not contradict the observed producer value.
  inconsistent=copy.deepcopy(raw)
  inconsistent['active_branch_choices']['select.before']['selected_source']='$manifest_after'
  with self.assertRaises((ValueError,KeyError,TypeError)):
   _normalize_receipt(inconsistent,graph,self.cat,{}, {},self.payload,req,closure,witness)
  child=compile_source(self.source,self.cat);self.reg.attach(child)
  parent=PARENT.read_text(encoding='utf-8')
  payload=dict(self.payload,apply_change=False)
  proof=issue_certificate(parent,payload,self.reg,child_graphs=[child],requested_outputs=['parity'])
  inner=proof['semantic_receipt']['nested_graph_receipts']['selfhost']
  self.assertEqual(inner['demanded_aliases'],['build'])
  self.assertTrue(verify_certificate(proof,parent,payload,self.reg,child_graphs=[child],requested_outputs=['parity']))

 def test_cli_actual_lock_prove_verify(self):
  code,r=self.call('prove','--source',str(SAMPLE),'--input','-','--property',PROPERTY,raw=INPUT.read_bytes());self.assertEqual(code,0,r);cert=r['certificate']
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve(strict=True);p=root/'proof.json';p.write_text(json.dumps(cert),encoding='utf-8');code,v=self.call('verify','--source',str(SAMPLE),'--input','-','--property',PROPERTY,'--certificate',str(p),raw=INPUT.read_bytes());self.assertEqual(code,0,v);self.assertEqual(v['certificate_sha256'],cert['certificate_sha256'])
   # The certificate path guard must still reject user-supplied lexical aliases.
   folder=root/'folder';folder.mkdir();alias=folder/'..'/p.name;self.assertEqual(alias.resolve(strict=True),p);self.assertNotEqual(alias.absolute(),p)
   code,rejected=self.call('verify','--source',str(SAMPLE),'--input','-','--property',PROPERTY,'--certificate',str(alias),raw=INPUT.read_bytes());self.assertEqual(code,1,rejected);self.assertEqual(rejected['error']['code'],'SCHEMA')
   bad=self.source.replace(next(x for x in self.source.splitlines() if x.startswith('node '))[-64:],'0'*64,1);q=root/'bad.nol';q.write_text(bad,encoding='utf-8');code,e=self.call('prove','--source',str(q),'--input','-',raw=INPUT.read_bytes());self.assertEqual(code,2,e)
if __name__=='__main__':unittest.main(verbosity=2)
