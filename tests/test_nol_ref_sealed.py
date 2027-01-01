"""Real pinned result snapshot retrieval, strictly distinct from new execution."""
import hashlib,json,statistics,sys,tempfile,time,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import nol
from src.cli.nol_ref_parser import compile_source,NolDiagnostic
from src.cli.nol_ref_catalog import catalog
from src.cli.nol_ref_registry import GraphRegistry
class Sealed(unittest.TestCase):
 def setUp(self):
  self.loaded=nol.automation_registry();self.cat=catalog(self.loaded);self.runner,self.verify=nol.ref_session_runner(self.loaded,self.cat)
  self.graph=compile_source((ROOT/'examples/nol-ref/selfhost.nol').read_text(),self.cat)
  self.payload=json.loads((ROOT/'examples/nol-ref/selfhost-input.synthetic.json').read_bytes())
  self.reg=GraphRegistry(self.cat,self.runner,verify_sources=self.verify)
 def test_actual_sealed_reuse_and_tamper(self):
  receipt,handle=self.reg.run_and_seal(self.graph,self.payload)
  labels=sorted(receipt['requested_outputs']);args=(handle,receipt['graph_sha256'],receipt['input_sha256'],labels)
  times=[]
  for _ in range(100):
   t=time.perf_counter_ns();r=self.reg.reuse_sealed(*args);times.append((time.perf_counter_ns()-t)/1e6)
   self.assertEqual(r['status'],'SEALED_REUSE');self.assertFalse(r['current_disk_verified']);self.assertFalse(r['new_execution']);self.assertEqual(r['runtime_llm_calls'],0);self.assertEqual(r['output_sha256'],receipt['output_sha256'])
  r['outputs']['parity']=False;self.assertTrue(self.reg.reuse_sealed(*args)['outputs']['parity'])
  for bad in [(handle+'x',*args[1:]),(handle,'0'*64,*args[2:]),(handle,args[1],'0'*64,args[3]),(handle,args[1],args[2],['parity'])]:
   with self.assertRaises((ValueError,KeyError,TypeError)):self.reg.reuse_sealed(*bad)
  other=GraphRegistry(self.cat,self.runner,verify_sources=self.verify)
  with self.assertRaises((ValueError,KeyError,TypeError)):other.reuse_sealed(*args)
  mod,pin=self.loaded[next(iter(self.cat))];old=mod.__file__
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'leaf.py';f.write_bytes(Path(old).read_bytes());mod.__file__=str(f)
   try:
    self.reg.run(self.graph,self.payload);f.write_bytes(f.read_bytes()+b'\n# drift\n')
    with self.assertRaises(nol.CLIError):self.reg.run(self.graph,self.payload)
    self.assertEqual(self.reg.reuse_sealed(*args)['output_sha256'],receipt['output_sha256'])
   finally:mod.__file__=old
  self.reg.revoke_sealed()
  with self.assertRaises((ValueError,KeyError,TypeError)):self.reg.reuse_sealed(*args)
  print(json.dumps({'sealed_reuse_N':100,'p50_ms':statistics.median(times),'p95_ms':sorted(times)[94],'output_sha256':receipt['output_sha256'],'strict_tamper_rejected':True,'runtime_llm_calls':0}))
 def test_detach_revokes_and_untrusted_cannot_seal(self):
  ref=self.reg.attach(self.graph);p=compile_source((ROOT/'examples/nol-ref/parent.nol').read_text(),self.reg.catalog())
  receipt,handle=self.reg.run_and_seal(p,self.payload,requested_outputs=['parity'])
  self.reg.detach(ref['node_id'])
  with self.assertRaises((ValueError,KeyError,TypeError)):self.reg.reuse_sealed(handle,receipt['graph_sha256'],receipt['input_sha256'],['parity'])
  with self.assertRaises((ValueError,KeyError,TypeError)):GraphRegistry(self.cat,self.runner).run_and_seal(self.graph,self.payload)
if __name__=='__main__':unittest.main(verbosity=2)
