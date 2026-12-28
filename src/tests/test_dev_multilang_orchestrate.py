"""Actual NOL multi-language orchestration, fixed local fixtures and fail-closed checks."""
import copy,hashlib,json,os,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];NODE='dev.multilang.orchestrate.v1';COUNT=0
sha=lambda x:hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
def call(node,payload,ok=True,empty_path=False):
    global COUNT
    p=subprocess.run([sys.executable,'-B',str(ROOT/'nol.py'),'run',node,'--input',json.dumps(payload,separators=(',',':'))],cwd=ROOT,capture_output=True,text=True,timeout=120,env={**os.environ,**({'PATH':''} if empty_path else {})});j=json.loads(p.stdout);assert (p.returncode==0)==ok,(p.returncode,j);COUNT+=1
    if not ok:assert 'error' in j;return j
    assert j['extra_llm_calls']==0 and j['result_sha256']==sha(j['result']['value']);return j['result']['value']
def run(p,ok=True,empty_path=False):return call(NODE,p,ok,empty_path)
def fixture(name):return json.loads((ROOT/'fixtures/multilang'/name).read_text())
plan=fixture('plan.json');a=run(plan);b=run(plan);assert a==b;assert a['execution'] is None;assert a['plan']['parallel_slots']==4;assert len(a['plan']['slots'])==4;assert a['plan']['plan_sha256']==sha({k:v for k,v in a['plan'].items() if k!='plan_sha256'})
assert all(s['implementation_status']=='hold_missing_routing_evidence' for s in a['plan']['slots']);assert a['actual_llm_cli_invocations']==0
for patch in [{'mode':'shell'},{'command':'secret-test'},{'prompt':'secret-test'},{'path':'secret-test'},{'baseline':{**plan['baseline'],'grader_sha256':'0'*64}},{'baseline':{**plan['baseline'],'commit':'0'*40}},{'permissions':{**plan['permissions'],'model_cli_execute':True}},{'permissions':{**plan['permissions'],'max_additional_spend_usd':1}},{'routing_evidence':{**plan['routing_evidence'],'python':{'route':'OFFICIAL_CLI','selected':'unknown'}}}]:run({**plan,**patch},False)
blocked=copy.deepcopy(plan);blocked['mode']='fixture_execute';run(blocked,False)
ex=fixture('execute-fixtures.json');x=copy.deepcopy(ex);x['permissions']['local_subprocess']=False;assert run(x)['execution'] is None;x=copy.deepcopy(ex);x['permissions']['local_temp_write']=False;assert run(x)['execution'] is None
real=run(ex);again=run(ex);e=real['execution'];assert real['plan']['plan_sha256']==again['plan']['plan_sha256'];assert e['fixture_semantic_sha256']==again['execution']['fixture_semantic_sha256'];assert len(e['jobs'])==4 and e['all_output_slots_isolated'] and e['temporary_outputs_cleaned'];assert e['network_attempted_by_runner'] is False and real['actual_llm_cli_invocations']==0;assert any(j['slot_id']=='slot.python' and j['status']=='pass' for j in e['jobs']);assert e['status']==('all_four_pass' if all(j['status']=='pass' for j in e['jobs']) else 'hold_backend_missing_or_failed');assert e['protected_source_pins_before_after_equal']['src/grader/grader_worker.mjs']==plan['baseline']['grader_sha256']
for j in e['jobs']:
    if j['status']=='pass':assert [r['result'] for r in j['fixtures']]==[22,42] and all(r['result_sha256']==hashlib.sha256(str(r['result']).encode()).hexdigest() for r in j['fixtures']);assert j['process_intervals']
    else:assert j['status'] in ('unsupported_tool_missing','failed')
empty=run(ex,empty_path=True)['execution'];assert empty['status']=='hold_backend_missing_or_failed';assert {j['slot_id']:j['status'] for j in empty['jobs']}=={'slot.python':'pass','slot.javascript':'unsupported_tool_missing','slot.rust':'unsupported_tool_missing','slot.cpp':'unsupported_tool_missing'}
# Real route-node evidence over measured actual fixture results. No provider invocation.
checked_at=int(time.time());routebase={'task':{'simple':True,'safe':True,'authorized':True,'required_capabilities':['fixture_validation'],'required_tools':[],'granted_permissions':['local_subprocess']},'as_of':checked_at,'max_age_seconds':600,'catalog':[],'dot':None,'clis':[]}
routed=copy.deepcopy(plan);routed['task_profile']='backend_fixture_validation'
for j in e['jobs']:
    key=j['slot_id'].split('.')[1];r=copy.deepcopy(routebase)
    if j['status']=='pass':r['catalog']=[{'id':'demo.add_one.v1','validated':True,'tested':True,'authorized':True,'zero_cost':True,'capabilities':['fixture_validation'],'permissions':['local_subprocess'],'evidence':{'checked_at':checked_at,'verified':True,'sha256':j['fixture_result_sha256']}}]
    route=call('agent.cli_route.v1',r);assert route['route']==('NOL_NODE' if j['status']=='pass' else 'HOLD');routed['routing_evidence'][key]=route
rr=run(routed);assert len(rr['plan']['slots'])==4 and all(x['route_evidence'] is not None for x in rr['plan']['slots']) and rr['actual_llm_cli_invocations']==0
# Synthetic, hypothetical provider entitlement only. No command runner/model call.
provider=copy.deepcopy(routebase);provider['task']['required_capabilities']=['implementation'];provider['clis']=[{'id':'codex','tested':True,'official':True,'installed':True,'authenticated':True,'quota_sufficient':True,'authorized':True,'zero_cost':True,'capabilities':['implementation'],'permissions':[],'evidence':{'checked_at':checked_at,'verified':True,'sha256':'1'*64}}]
cli=call('agent.cli_route.v1',provider);assert cli['route']=='OFFICIAL_CLI';dispatch=copy.deepcopy(plan);dispatch['mode']='cli_dispatch_plan';dispatch['routing_evidence']['python']=cli
assert run(dispatch)['status']=='hold';dispatch['permissions']['official_cli_plan']=True;r=run(dispatch);assert r['plan']['slots'][0]['dispatch']['argv_prefix']==['codex','exec'] and r['actual_llm_cli_invocations']==0 and r['execution'] is None
bad=copy.deepcopy(dispatch);bad['routing_evidence']['python']['selected']='claude';run(bad,False)
# Save actual report; no synthetic provider approvals are persisted as operational evidence.
(ROOT.parent/'actual-route-plan.json').write_text(json.dumps(rr,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');(ROOT.parent/'actual-route-input.json').write_text(json.dumps(routed,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');(ROOT.parent/'fixture-execution-detailed.json').write_text(json.dumps(real,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'status':'PASS','asserted_cli_calls':COUNT,'actual_slot_statuses':{j['slot_id']:j['status'] for j in e['jobs']},'actual_parallel_subprocess_observed':e['actual_parallel_subprocess_observed'],'max_concurrent_subprocesses':e['max_concurrent_subprocesses'],'fixture_semantic_sha256':e['fixture_semantic_sha256'],'plan_repeat_equal':True,'actual_route_evidence_integrated':True,'hypothetical_cli_fixture_only':True,'actual_llm_cli_invocations':0,'extra_llm_calls':0,'additional_cost_usd':0},indent=2))
