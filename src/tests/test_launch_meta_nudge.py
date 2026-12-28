import copy,hashlib,json,pathlib,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'src/cli'))
import launch_meta_nudge as n
sig='a'*64
base={'phase':'before_reply','workflow_signature':sig,'completed_runs':[],'manual_steps':[],'existing_node':None,'decision':{'workflow_signature':sig,'state':'none'},'always_offer':False}
def runs(k):return [{'workflow_signature':sig,'execution_sha256':str(i)*64} for i in range(1,k+1)]
def steps(k):return [{'workflow_signature':sig,'step_signature':'b'*64,'execution_sha256':str(i)*64} for i in range(1,k+1)]
ex={'node_id':'demo.double.v1','workflow_signature':sig,'source_sha256':'c'*64,'verified':True}
cases=[
 ({},'NO_NUDGE'),({'completed_runs':runs(2)},'NO_NUDGE'),({'completed_runs':runs(3)},'OFFER'),
 ({'manual_steps':steps(2)},'OFFER'),({'manual_steps':[steps(1)[0],{**steps(1)[0],'step_signature':'e'*64}]},'NO_NUDGE'),
 ({'always_offer':True},'NO_NUDGE'),({'always_offer':True,'completed_runs':runs(1)},'OFFER'),
 ({'always_offer':True,'existing_node':ex,'completed_runs':runs(3)},'VERIFIED_REUSE'),
 ({'existing_node':{**ex,'verified':False},'completed_runs':runs(3)},'OFFER'),
 ({'existing_node':{**ex,'workflow_signature':'d'*64},'completed_runs':runs(3)},'OFFER'),
 ({'decision':{'workflow_signature':sig,'state':'approved'},'completed_runs':runs(3)},'APPROVED_BUILD_PENDING'),
 ({'decision':{'workflow_signature':sig,'state':'rejected'},'always_offer':True,'completed_runs':runs(3)},'NO_NUDGE'),
 ({'decision':{'workflow_signature':sig,'state':'deferred'},'completed_runs':runs(3)},'NO_NUDGE'),
 ({'decision':{'workflow_signature':sig,'state':'pending'},'completed_runs':runs(3)},'NO_NUDGE'),
 ({'decision':{'workflow_signature':'d'*64,'state':'approved'},'completed_runs':runs(3)},'OFFER'),
 ({'phase':'work_completion','completed_runs':runs(3)},'OFFER'),
 ({'completed_runs':[{**x,'workflow_signature':'d'*64} for x in runs(3)]},'NO_NUDGE'),
 ({'completed_runs':runs(1)*2},None),({'manual_steps':steps(1)*2},None),
 ({'always_offer':1},None),({'workflow_signature':'a'*63},None),({'phase':'unrelated'},None),
 ({'existing_node':{**ex,'node_id':'bad\n'}},None),({'decision':{'workflow_signature':sig,'state':'invalid'}},None),
]
runner="import {run} from './src/cli/launch_meta_nudge.mjs';try{process.stdout.write(JSON.stringify(run('meta.repeat_detect_nudge.v1',JSON.parse(process.argv[1]))))}catch{process.exit(1)}"
hashes={}
cpp="--cpp" in sys.argv
rust="--rust" in sys.argv
for patch,route in cases:
 d={**base,**patch}
 try:a=n.run(n.NODE,d)
 except ValueError:a=None
 p=subprocess.run(['node','--input-type=module','-e',runner,json.dumps(d,ensure_ascii=False)],cwd=ROOT,capture_output=True,encoding='utf8',timeout=20)
 assert (a is not None)==(route is not None)==(p.returncode==0),(patch,a,p.stderr)
 for use,name,backend in [(cpp,"nol_automation_cpp","cpp-automation"),(rust,"nol_automation_rust","rust-native-automation")]:
  if not use:continue
  binary=ROOT/"src/cli/native/bin"/(name+(".exe" if sys.platform=="win32" else ""))
  z=subprocess.run([str(binary),n.NODE],input=json.dumps(d,ensure_ascii=False),capture_output=True,encoding="utf8",timeout=20)
  assert (z.returncode==0)==(route is not None),(patch,z.stdout)
  if a is not None:
   rr=json.loads(z.stdout);assert rr["backend"]==backend and rr["result"]["value"]==a and rr["extra_llm_calls"]==0
   assert rr["result_sha256"]==hashlib.sha256(json.dumps(a,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
 if a is None:continue
 assert a==json.loads(p.stdout) and a['route']==route and not a['runtime_interception'] and not a['automatic_invocation'] and a['external_actions']==0 and a['extra_llm_calls']==0
 assert a['result_sha256']==hashlib.sha256(json.dumps({k:v for k,v in a.items() if k!='result_sha256'},sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
 if route=='OFFER':assert a['picker']=={'question':'놀이터에 추가할까요?','options':[{'label':'놀이터에 추가','value':'add'},{'label':'이번에는 제외','value':'skip'}]}
 else:assert a['picker'] is None
 hashes.setdefault(route,a['result_sha256'])
print(json.dumps({'status':'PASS','cases':len(cases),'python_js_calls':len(cases)*2,'cpp_cases':len(cases) if cpp else 0,'rust_cases':len(cases) if rust else 0,'total_language_cases':len(cases)*(2+int(cpp)+int(rust)),'fixture_hashes':hashes,'external_actions':0,'extra_llm_calls':0}))
