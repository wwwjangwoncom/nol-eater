import hashlib,json,re
_N='dev.test_selection.v1'
IDS={_N:'Select invalidated test cases from exact declared source dependencies'}
_S='Scope: declared dependency manifest only (exact normalized path match, no globs). Arbitrary code graph/transitive imports NOT proven. Advisory selection/invalidation only; asserts nothing about test results or cache PASS. Required dependency absent from current manifest => HOLD. On HOLD, unaffected is withheld.'
_P=re.compile(r'[A-Za-z0-9_.@+-]+\Z')
_C=re.compile(r'[A-Za-z0-9_.:-]{1,128}\Z')
_H=re.compile(r'[0-9a-f]{64}\Z')
_M=5000
def _j(o):return json.dumps(o,sort_keys=True,separators=(',',':'),ensure_ascii=True)
def _h(b):return hashlib.sha256(b).hexdigest()
def _okp(p):
 if not isinstance(p,str) or not 0<len(p)<=240 or not p.isascii():return False
 for s in p.split('/'):
  if not s or not _P.match(s) or s.startswith('.') or not s.strip('.') or s.endswith('.'):return False
 return True
def _man(m,n,E):
 d={};f=set()
 if not isinstance(m,list) or len(m)>_M:
  E.append(n+':invalid_list');return d
 for e in m:
  if not isinstance(e,dict) or set(e)!={'path','sha256'} or not _okp(e['path']) or not isinstance(e['sha256'],str) or not _H.match(e['sha256']):
   E.append(n+':invalid_entry');continue
  k=e['path'].casefold()
  if k in f:
   E.append(n+':duplicate_path');continue
  f.add(k);d[e['path']]=e['sha256']
 return d
def _tests(t,E):
 r=[];ids=set()
 if not isinstance(t,list) or len(t)>_M:
  E.append('tests:invalid_list');return r
 for e in t:
  if not isinstance(e,dict) or set(e)!={'case_id','dependency_paths'}:
   E.append('tests:invalid_entry');continue
  c=e['case_id'];d=e['dependency_paths']
  if not isinstance(c,str) or not _C.match(c) or c.casefold() in ids:
   E.append('tests:invalid_or_duplicate_case_id');continue
  if not isinstance(d,list) or not 0<len(d)<=256 or not all(_okp(p) for p in d) or len({p.casefold() for p in d})!=len(d):
   E.append('tests:invalid_dependency_paths');continue
  ids.add(c.casefold());r.append((c,sorted(d)))
 return sorted(r)
def _fp(d,b,a):
 c=_j([{'path':p,'before':b.get(p),'after':a.get(p)} for p in d]).encode()
 return _h(b'nol/dev.test_selection.v1/test_input\x00'+str(len(c)).encode()+b':'+c)
def describe(node_id):
 if node_id!=_N:raise ValueError('unknown node_id')
 return {'node_id':_N,'role':'test selection/invalidation only','input':'{before:[{path,sha256}],after:[{path,sha256}],tests:[{case_id,dependency_paths:[path]}]}','scope':_S,'runtime_llm_calls':0,'external_actions':0,'advisory_only':True}
def run(node_id,payload):
 if node_id!=_N:raise ValueError('unknown node_id')
 E=[]
 if not isinstance(payload,dict) or set(payload)!={'before','after','tests'}:
  E.append('payload:invalid_shape');b={};a={};T=[]
 else:
  b=_man(payload['before'],'before',E);a=_man(payload['after'],'after',E);T=_tests(payload['tests'],E)
 if len({p.casefold() for p in set(b)|set(a)})!=len(set(b)|set(a)):E.append('ambiguous_case_rename')
 if E:b={};a={};T=[]
 ch=sorted(p for p in set(b)|set(a) if b.get(p)!=a.get(p))
 cov={p for _,d in T for p in d}
 unc=[p for p in ch if p not in cov]
 sel=[];un=[];miss=[]
 for c,d in T:
  ms=[p for p in d if p not in a]
  if ms:
   miss+=[{'case_id':c,'path':p} for p in ms];continue
  x={'case_id':c,'input_fingerprint':_fp(d,b,a)}
  cd=[p for p in d if b.get(p)!=a.get(p)]
  if cd:
   x['changed_dependencies']=cd;sel.append(x)
  else:un.append(x)
 R=sorted(set(E))
 if unc:R.append('uncovered_changed_paths')
 if miss:R.append('missing_dependencies')
 hold=bool(R)
 if hold:un=[]
 r={'node_id':_N,'status':'HOLD' if hold else 'READY','reasons':sorted(R),'changed_paths':ch,'uncovered_paths':unc,'missing_dependencies':miss,'selected_cases':sel,'unaffected_cases':un,'scope':_S,'runtime_llm_calls':0,'external_actions':0,'advisory_only':True}
 r['result_sha256']=_h(_j({k:v for k,v in r.items()}).encode())
 return r
