"""Actual source-pinned Python/JS CLI parity and existing descriptor HOLD checks."""
import copy,hashlib,json,pathlib,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'src/cli'))
import qa_node_role_gate as n
P=[sys.executable,'-B','nol.py'];J=['node','nol.mjs']
F={k:False for k in n.CATS};H='a'*64;E='b'*64
def packet(a,d=None,r=True):
    d=d if d is not None else {'id':'test.leaf.v1','source_sha256':H,'capabilities':F.copy()}
    return {'descriptor':d,'declaration':a,'review':{'status':'verified','source_sha256':H,'declaration_sha256':n.sha(a),'evidence_sha256':E} if r else None}
def leaf(**kw):return {'kind':'leaf','mode':'pure','roles':['parse_document'],'operations':['parse'],'effect':'pure','capabilities':F.copy(),'inputs':[{'name':'input','type':'text.v1'}],'outputs':[{'name':'value','type':'json.v1'},{'name':'error','type':'text.v1'}],**kw}
def child(id,input_type,output_type):
    return {'id':id,'source_sha256':H,'expected_source_sha256':H,'gate_result_sha256':E,'gate_status':'PASS_METADATA','identity_verified':True,'inputs':[{'name':'input','type':input_type}],'outputs':[{'name':'output','type':output_type}]}
def graph():
    return {'kind':'composite','nodes':[child('test.parse.v1','text.v1','json.v1'),child('test.render.v1','json.v1','html.v1')],'edges':[{'from_node':'test.parse.v1','from_port':'output','to_node':'test.render.v1','to_port':'input'}],'inputs':[{'name':'input','type':'text.v1','node_id':'test.parse.v1','port':'input'}],'outputs':[{'name':'output','type':'html.v1','node_id':'test.render.v1','port':'output'}]}
def mutated(x,fn):z=copy.deepcopy(x);fn(z);return z
cases=[]
def add(x,status,reason=None):cases.append((x,status,reason))
add(packet(leaf()),'PASS_METADATA')
add(packet(leaf(mode='advisory',effect='network')),'PASS_METADATA')
f={**F,'file':True};add(packet(leaf(mode='host',effect='file',capabilities=f),{'id':'test.leaf.v1','source_sha256':H,'capabilities':f}),'PASS_METADATA')
add(packet(leaf(roles=['parse','payment'])),'HOLD','LEAF_ROLE_COUNT')
add(packet(leaf(operations=['parse','send'])),'HOLD','LEAF_OPERATION_COUNT')
add(packet(leaf(capabilities={**F,'process':True})),'HOLD','PURE_EFFECT_MISMATCH')
add(packet(leaf(mode='advisory',effect='network',capabilities={**F,'network':True})),'HOLD','ADVISORY_EFFECT_EXECUTION')
add(packet(leaf(mode='host',effect='network',capabilities={**F,'network':True,'file':True})),'HOLD','HOST_EFFECT_MISMATCH')
add(packet(leaf(mode='host',effect='file',capabilities={**F,'process':True})),'HOLD','HOST_EFFECT_MISMATCH')
add(packet(leaf(),{'id':'test.leaf.v1','source_sha256':H,'capabilities':{**F,'network':True}}),'HOLD','DESCRIPTOR_CAPABILITIES_MISMATCH')
add(packet(leaf(),{'id':'test.leaf.v1','source_sha256':H}),'HOLD','DESCRIPTOR_CAPABILITIES_MISSING')
add(packet(leaf(),r=False),'HOLD','SEMANTIC_REVIEW_MISSING')
add(mutated(packet(leaf()),lambda v:v['review'].update(status='unverified')),'HOLD','SEMANTIC_REVIEW_UNVERIFIED')
add(mutated(packet(leaf()),lambda v:v['review'].update(source_sha256=E)),'HOLD','REVIEW_PIN_MISMATCH')
add({'descriptor':{'id':'test.leaf.v1'},'declaration':None,'review':None},'HOLD','DECLARATION_MISSING')
add(packet(graph()),'PASS_METADATA')
for fn,reason in [
 (lambda g:g['nodes'][0].update(identity_verified=False),'CONSTITUENT_IDENTITY_UNVERIFIED'),
 (lambda g:g['nodes'][0].update(expected_source_sha256=E),'CONSTITUENT_IDENTITY_UNVERIFIED'),
 (lambda g:g['nodes'][0].update(gate_status='HOLD'),'CONSTITUENT_GATE_UNVERIFIED'),
 (lambda g:g['nodes'][0].update(gate_result_sha256=None),'CONSTITUENT_GATE_UNVERIFIED'),
 (lambda g:g['edges'][0].update(to_port='unknown'),'COMPOSITE_EDGE_INVALID'),
 (lambda g:g['nodes'][1]['inputs'][0].update(type='number.v1'),'COMPOSITE_PORT_TYPE_MISMATCH'),
 (lambda g:g['inputs'][0].update(type='number.v1'),'COMPOSITE_BOUNDARY_TYPE_MISMATCH'),
 (lambda g:g['inputs'].clear(),'COMPOSITE_INPUT_UNWIRED'),
 (lambda g:g['edges'].append({'from_node':'test.render.v1','from_port':'output','to_node':'test.parse.v1','to_port':'input'}),'COMPOSITE_CYCLE'),
 (lambda g:g['inputs'].append({'name':'other','type':'json.v1','node_id':'test.render.v1','port':'input'}),'COMPOSITE_MULTIPLE_DRIVERS')]:
 add(packet(mutated(graph(),fn)),'HOLD',reason)
for x in [packet(leaf(roles=['parse','parse'])),packet(leaf(effect='shell')),packet(leaf(inputs=[{'name':'input','type':'bad type'}])),mutated(packet(leaf()),lambda v:v['review'].update(evidence_sha256='wrong')),packet(leaf(roles=['parse\n'])),packet(mutated(graph(),lambda g:g['nodes'][0].update(identity_verified='true')))]:add(x,'REJECT')
add(packet(leaf(mode='host',effect='file',capabilities=mutated(F,lambda c:c.__setitem__(next(iter(F)),True))),{'id':'test.leaf.v1','source_sha256':H,'capabilities':mutated(F,lambda c:c.pop(next(iter(F))))}),'HOLD','DESCRIPTOR_CAPABILITIES_MISMATCH')
add(packet(leaf(),{'id':'test.leaf.v1','source_sha256':H,'capabilities':mutated(F,lambda c:c.__setitem__('unknown_cap',True))}),'HOLD','DESCRIPTOR_CAPABILITIES_MISMATCH')
add(packet(mutated(graph(),lambda g:g['edges'].append(dict(g['edges'][0])))),'REJECT')
add(packet(mutated(graph(),lambda g:g['nodes'][0].__setitem__('extra_field','x'))),'REJECT')
add(packet(leaf(),{'id':'test.leaf.v1','capabilities':F.copy()},True),'HOLD','SOURCE_PIN_MISSING')
add(packet(mutated(graph(),lambda g:g['inputs'].append({'name':'input_dup','type':'text.v1','node_id':'test.parse.v1','port':'input'}))), 'HOLD','COMPOSITE_MULTIPLE_DRIVERS')
def call(cmd,args,data=None):
    p=subprocess.run(cmd+args,cwd=ROOT,input=json.dumps(data).encode() if data is not None else None,capture_output=True,timeout=30)
    return p.returncode,json.loads(p.stdout.decode('utf8'))
for d,status,reason in cases:
    results=[]
    for cmd in (P,J):
        code,o=call(cmd,['run',n.NODE,'--input','-'],d)
        if status=='REJECT':assert code!=0 and o['error']['code']=='SCHEMA',(code,o,d);continue
        assert code==0,(code,o,d);a=o['result']['value'];assert a['status']==status and a['semantic_single_role_proven'] is False and a['extra_llm_calls']==0,(a,d)
        if reason:assert reason in a['reasons'],(a,reason)
        assert a['result_sha256']==n.sha({k:v for k,v in a.items() if k!='result_sha256'})
        results.append((a,o['result_sha256']))
    if results:assert len(results)==2 and results[0]==results[1],d
actual={}
for cmd in (P,J):
    _,listing=call(cmd,['list','--automation']);nodes=listing['nodes'];assert any(d['id']==n.NODE for d in nodes)
    for d in nodes:
        code,o=call(cmd,['run',n.NODE,'--input','-'],{'descriptor':d,'declaration':None,'review':None})
        assert code==0 and o['result']['value']['status']=='HOLD' and 'DECLARATION_MISSING' in o['result']['value']['reasons'],(d,o)
    actual[cmd[0]]=len(nodes)
print(json.dumps({'status':'PASS','synthetic_cases':len(cases),'actual_cross_language_cli_calls':len(cases)*2,'existing_registry_descriptors_held':actual,'fixture_sha256':n.run(n.NODE,packet(leaf()))['result_sha256'],'semantic_proof_claimed':False,'extra_llm_calls':0}))
