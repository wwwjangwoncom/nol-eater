"""Read-only fixed case binding and actual NOL selection regression (no external model calls)."""
import json,hashlib,sys,unittest,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from tools.selfhost_dev_loop import load_graph,CASES,sha
import nol
class Manifest(unittest.TestCase):
 def test_all_fixed_commands_bound_and_no_live_ai(self):
  g=load_graph();cases={r['case_id']:r['dependency_paths'] for r in g['tests']}
  self.assertEqual(set(cases),set(CASES))
  for case,args in CASES.items():
   entry='tests/'+args[args.index('-p')+1] if args[0]=='-m' else args[0]
   self.assertIn(entry,cases[case]);self.assertTrue((ROOT/entry).is_file());self.assertNotIn('--live-ai',args)
   for p in cases[case]:self.assertTrue((ROOT/p).is_file(),(case,p))
  self.assertIn('--hosted',CASES['ide_e2e_hosted'])
  for r in g['node_references']:self.assertEqual(nol.automation_registry()[r['node_id']][1],r['source_sha256'])
 def test_real_locked_selection_ref_source_change_scope(self):
  g=load_graph();ps=sorted({p for t in g['tests'] for p in t['dependency_paths']})
  before=[{'path':p,'sha256':sha((ROOT/p).read_bytes())} for p in ps]
  after=[dict(x) for x in before]
  # Explicit synthetic edit candidate of actual file bytes, no real source mutation.
  target=next(x for x in after if x['path']=='src/cli/nol_ref_parser.py');target['sha256']=sha((ROOT/target['path']).read_bytes()+b'\n')
  inputs={'before':before,'after':after,'tests':g['tests']}
  p=subprocess.run([sys.executable,'-B',str(ROOT/'nol.py'),'run','dev.test_selection.v1','--input','-'],input=json.dumps(inputs).encode(),capture_output=True)
  self.assertEqual(p.returncode,0,p.stderr);out=json.loads(p.stdout)['result']['value'];self.assertEqual(out['status'],'READY')
  selected={r['case_id'] for r in out['selected_cases']};self.assertEqual(selected,{'geometry_acceptance', 'nol_ref_acceptance', 'nol_ref_browser', 'language_static', 'nol_ref_cli', 'composer_first_build', 'sealed_results', 'sealed_acceptance', 'ref_proof','ref_artifact','ref_patterns','universe_catalog_discovery'})
  print(json.dumps({'actual_nol_selected_cases':sorted(selected),'pure_result_sha256':out['result_sha256'],'runtime_llm_calls':0}))
 def test_real_locked_selection_fabric_source_change_scope(self):
  g=load_graph();ps=sorted({p for t in g['tests'] for p in t['dependency_paths']})
  before=[{'path':p,'sha256':sha((ROOT/p).read_bytes())} for p in ps]
  after=[dict(x) for x in before]
  # Explicit synthetic edit candidate of actual file bytes, no real source mutation.
  target=next(x for x in after if x['path']=='src/ide/node_fabric.py');target['sha256']=sha((ROOT/target['path']).read_bytes()+b'\n')
  inputs={'before':before,'after':after,'tests':g['tests']}
  p=subprocess.run([sys.executable,'-B',str(ROOT/'nol.py'),'run','dev.test_selection.v1','--input','-'],input=json.dumps(inputs).encode(),capture_output=True)
  self.assertEqual(p.returncode,0,p.stderr);out=json.loads(p.stdout)['result']['value'];self.assertEqual(out['status'],'READY')
  selected={r['case_id'] for r in out['selected_cases']};self.assertEqual(selected,{'extension_browser', 'nol_ref_browser', 'snapshot_browser', 'design_static', 'design_registry', 'fabric_browser', 'design_dynamic', 'fabric_http', 'backend_security', 'dap_browser', 'design_v11', 'sustained_workload', 'fabric_acceptance', 'ide_e2e_hosted', 'project_browser', 'cpp_dap_browser', 'debugger_browser', 'session_browser'})
  print(json.dumps({'actual_nol_selected_cases':sorted(selected),'pure_result_sha256':out['result_sha256'],'runtime_llm_calls':0}))
 def test_real_locked_selection_composer_source_change_scope(self):
  g=load_graph();ps=sorted({p for t in g['tests'] for p in t['dependency_paths']})
  before=[{'path':p,'sha256':sha((ROOT/p).read_bytes())} for p in ps]
  after=[dict(x) for x in before]
  # Explicit synthetic edit candidate of actual file bytes, no real source mutation.
  target=next(x for x in after if x['path']=='src/cli/nol_ref_composer.py');target['sha256']=sha((ROOT/target['path']).read_bytes()+b'\n')
  inputs={'before':before,'after':after,'tests':g['tests']}
  p=subprocess.run([sys.executable,'-B',str(ROOT/'nol.py'),'run','dev.test_selection.v1','--input','-'],input=json.dumps(inputs).encode(),capture_output=True)
  self.assertEqual(p.returncode,0,p.stderr);out=json.loads(p.stdout)['result']['value'];self.assertEqual(out['status'],'READY')
  selected={r['case_id'] for r in out['selected_cases']};self.assertEqual(selected,{'composer_first_build','universe_catalog_discovery'})
  print(json.dumps({'actual_nol_selected_cases':sorted(selected),'pure_result_sha256':out['result_sha256'],'runtime_llm_calls':0}))
 def test_real_locked_selection_new_language_scope_and_unknown_hold(self):
  g=load_graph();paths=sorted({p for t in g['tests'] for p in t['dependency_paths']});before=[{'path':p,'sha256':sha((ROOT/p).read_bytes())} for p in paths]
  cases=[('src/cli/nol_ref_proof.py',{'ref_proof','ref_artifact'}),('src/cli/nol_ref_artifact.py',{'ref_artifact','ref_patterns'}),('src/cli/nol_ref_composer_host.py',{'composer_first_build','universe_catalog_discovery'})]
  for path,expected in cases:
   after=[dict(x) for x in before];next(x for x in after if x['path']==path)['sha256']=sha((ROOT/path).read_bytes()+b'\n')
   p=subprocess.run([sys.executable,'-B',str(ROOT/'nol.py'),'run','dev.test_selection.v1','--input','-'],input=json.dumps({'before':before,'after':after,'tests':g['tests']}).encode(),capture_output=True)
   self.assertEqual(p.returncode,0,p.stderr);out=json.loads(p.stdout)['result']['value'];self.assertEqual(out['status'],'READY');self.assertEqual({r['case_id'] for r in out['selected_cases']},expected);print(json.dumps({'actual_nol_selected_cases':sorted(expected),'pure_result_sha256':out['result_sha256'],'runtime_llm_calls':0}))
  unknown=before+[{'path':'synthetic_unknown_scope.py','sha256':sha(b'new')}]
  p=subprocess.run([sys.executable,'-B',str(ROOT/'nol.py'),'run','dev.test_selection.v1','--input','-'],input=json.dumps({'before':before,'after':unknown,'tests':g['tests']}).encode(),capture_output=True)
  self.assertEqual(p.returncode,0,p.stderr);out=json.loads(p.stdout)['result']['value'];self.assertEqual(out['status'],'HOLD');self.assertEqual(out['selected_cases'],[])
 def test_graph_driver_source_pin_fails_closed(self):
  from unittest.mock import patch
  import tools.selfhost_dev_loop as host
  original=Path.read_bytes;driver=Path(host.__file__).resolve();g=load_graph();self.assertEqual(g['host_driver_sha256'],sha(driver.read_bytes()))
  def drift(path):
   data=original(path)
   return data+b'\n# synthetic drift' if path.resolve()==driver else data
  with patch.object(Path,'read_bytes',drift):
   with self.assertRaises(ValueError):load_graph()
if __name__=='__main__':unittest.main(verbosity=2)
