"""Deterministic QA receipt aggregation. Does not run or authenticate tests."""
import hashlib,json,re
NODE='qa.test_result_aggregate.v1'
IDS={NODE:'Aggregate exact expected test cases and supplied execution receipts'}
BACKENDS={'python','javascript','rust','cpp'}
STATUSES={'PASS','FAIL','HOLD'}
MAX_CASES=2000
KEYS={'node_id','backend','case_id'}

def require(ok):
    if not ok:raise ValueError('Invalid test result aggregate input')
def sha(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()).hexdigest()
def case_key(row,observed=False):
    require(type(row) is dict and set(row)==(KEYS|{'status','evidence_sha256'} if observed else KEYS))
    require(type(row['node_id']) is str and re.fullmatch(r'[a-z][a-z0-9_.-]{1,120}\.v1',row['node_id']) is not None)
    require(type(row['backend']) is str and row['backend'] in BACKENDS)
    require(type(row['case_id']) is str and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}',row['case_id']) is not None)
    if observed:
        require(type(row['status']) is str and row['status'] in STATUSES)
        require(type(row['evidence_sha256']) is str and re.fullmatch(r'[0-9a-f]{64}',row['evidence_sha256']) is not None)
    return row['node_id'],row['backend'],row['case_id']

def counts(rows):
    p=sum(r['status']=='PASS' for r in rows);f=sum(r['status']=='FAIL' for r in rows)
    h=sum(r['status']=='HOLD' for r in rows);m=sum(not r['observed'] for r in rows)
    return {'expected':len(rows),'observed':len(rows)-m,'passed':p,'failed':f,'held':h,'missing':m,
            'status':'FAIL' if f else 'HOLD' if h else 'PASS'}

def run(node_id,data):
    require(node_id==NODE and type(data) is dict and set(data)=={'expected','observed'})
    expected,observed=data['expected'],data['observed']
    require(type(expected) is list and 1<=len(expected)<=MAX_CASES and type(observed) is list and len(observed)<=len(expected))
    want={}
    for row in expected:
        key=case_key(row);require(key not in want);want[key]=row
    got={}
    for row in observed:
        key=case_key(row,True);require(key in want and key not in got);got[key]=row
    rows=[]
    for key in sorted(want):
        receipt=got.get(key)
        rows.append({**want[key],'status':receipt['status'] if receipt else 'HOLD',
                     'evidence_sha256':receipt['evidence_sha256'] if receipt else None,'observed':receipt is not None})
    group=lambda field:[{field:k,**counts([r for r in rows if r[field]==k])} for k in sorted({r[field] for r in rows})]
    evidence_sha=sha(rows)
    result={'totals':counts(rows),'by_backend':group('backend'),'by_node':group('node_id'),
            'cases':rows,'evidence_summary_sha256':evidence_sha,
            'advisory_only':True,'actual_tests_performed':0,'external_actions':0,'extra_llm_calls':0,
            'evidence_scope':'caller-supplied receipts; hashes checked for syntax, not source authenticity'}
    return {**result,'result_sha256':sha(result)}

def describe(node_id):
    require(node_id==NODE)
    return {'id':NODE,'name':'QA test result aggregate','description':IDS[NODE],'version':'1.0.0',
            'universe':'NOL offline automation','ports':{'input':'object','output':'object'},
            'contracts':{'input':'bounded expected case keys and supplied receipt hashes','output':'advisory counts and canonical evidence digest'},
            'capabilities':dict.fromkeys(('file','network','env','time','random','state'),False),
            'backend':'python-stdlib','extra_llm_calls':0}
