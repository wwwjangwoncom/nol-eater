import hashlib,importlib.util,json,math,pathlib,platform,resource,statistics,sys,time,subprocess,os
if not __debug__: raise RuntimeError("Run this benchmark without -O: the independent upstream oracle uses asserts")
P=pathlib.Path(os.environ.get("NOL_HARDENING_BENCH_ROOT",str(pathlib.Path.cwd()))).resolve()
roots={'before':P/'hardening-base','after':P/'hardening-candidate'}
def load(p,name):
 spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
b=load(roots['after']/'tools/bench_v33_batch_compare.py','bench_helpers')
items,labels=b.fixture(roots['after']);assert b.fixture(roots['before'])==(items,labels)
def one(v,k):
 mod=b.load_module(roots[v], 'perf_'+v)
 try:
  ms,h,rec=b.run(mod,k,items,labels)
  return {'wall_ms':ms,'sha256':h,'native_receipt':rec,'maxrss_KiB':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
 finally:
  if hasattr(mod,'_patec_adapter'):mod._patec_adapter.close()
if len(sys.argv)>1:
 print(json.dumps(one(sys.argv[1],sys.argv[2])));raise SystemExit()
names=[(v,k) for v in roots for k in ('python','rust')]
cold=[];warm=[]
for i in range(5):
 for v,k in names[i%4:]+names[:i%4]:
  t=time.perf_counter_ns();p=subprocess.run([sys.executable,'-B',__file__,v,k],capture_output=True,text=True,check=True,env=os.environ)
  r=json.loads(p.stdout);r.update(version=v,backend=k,round=i,process_wall_ms=(time.perf_counter_ns()-t)/1e6);cold.append(r)
mods={v:b.load_module(p,'bench_'+v) for v,p in roots.items()}
try:
 for v,k in names:b.run(mods[v],k,items,labels)
 for i in range(30):
  order=names[i%4:]+names[:i%4]
  if i%2:order=order[::-1]
  for v,k in order:
   ms,h,rec=b.run(mods[v],k,items,labels);warm.append(dict(version=v,backend=k,round=i,wall_ms=ms,sha256=h,execution_ms=rec.get('execution_ms'),maxrss_KiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
finally:
 for mod in mods.values():
  if hasattr(mod,'_patec_adapter'):mod._patec_adapter.close()
assert len({r['sha256'] for r in cold+warm})==1
def stats(data):
 r={}
 for v,k in names:
  rows=[x for x in data if (x['version'],x['backend'])==(v,k)];vals=sorted(x['wall_ms'] for x in rows);r[v+'_'+k]={'p50_ms':statistics.median(vals),'p95_ms':vals[math.ceil(len(vals)*.95)-1],'maxrss_KiB':max(x['maxrss_KiB'] for x in rows)}
 return r
result={'baseline':subprocess.check_output(['git','-C',str(roots['before']),'rev-parse','HEAD'],text=True).strip(),'candidate':subprocess.check_output(['git','-C',str(roots['after']),'rev-parse','HEAD'],text=True).strip(),'machine':platform.machine(),'python':platform.python_version(),'n':len(items),'cold_rounds':5,'warm_rounds':30,'cold_summary':stats(cold),'warm_summary':stats(warm),'cold':cold,'warm':warm,'verified_rows':(len(cold)+len(warm))*len(items),'result_sha256':warm[0]['sha256'],'memory_scope':'Linux ru_maxrss process peak; cold isolated, warm shared process cumulative; not native-only','scope':'actual full verified batch and independent per-row oracle, cold first explicit Rust source build vs warm reused, Linux shared machine','extra_llm_calls':0}
(P/'hardening-proof').mkdir(exist_ok=True)
if (P/'hardening-proof/full-batch.json').exists():raise FileExistsError('Refusing to overwrite raw receipt')
(P/'hardening-proof/full-batch.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({k:v for k,v in result.items() if k not in ('cold','warm')},indent=2))

