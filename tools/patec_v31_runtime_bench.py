"""V3.1 runtime benchmark. New results only; run after all competing jobs finish."""
import argparse, hashlib,json,pathlib,platform,statistics,subprocess,sys,time,tempfile,ctypes
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tools')]
import nol,patec_bench as b
NODE=b.NODE
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(rounds,cold_reps,output):
 output=pathlib.Path(output).resolve();allowed=(ROOT/'reports/v31-native').resolve()
 if not output.is_relative_to(allowed) or output==allowed or output.suffix!='.json':raise ValueError('output must be new V3.1 report JSON')
 if output.exists() or output.with_suffix('.rows.json').exists():raise FileExistsError('refusing overwrite')
 fixture=ROOT/'fixtures/patec_1000.jsonl';gold=ROOT/'fixtures/gold.jsonl'
 assert sha(fixture)=='172d82114a9623e3a09ba9e298c83ba85354ec70c28fad9aa70beecfce60d570' and sha(gold)=='ede1a70e7d35a30b5665225cf6bf860687f70a566ee65dd9c0e99884be536726'
 cases=b.rows(fixture);gs=b.rows(gold); assert len(cases)==1000 and [x['id'] for x in cases]==[x['id'] for x in gs]
 expected=[x['label'] for x in gs]
 t=time.perf_counter_ns();entry=nol.automation_registry()[NODE];registry_ms=(time.perf_counter_ns()-t)/1e6
 mod,pin=entry
 inp={'task':cases[0]['task'],'text':cases[0]['text']}
 t=time.perf_counter_ns();cold=nol.run_patec_native(NODE,inp,entry,'rust');init_full_ms=(time.perf_counter_ns()-t)/1e6
 assert cold['backend']=='rust-ffi'
 def B_raw(v):return b.baseline(v['task'],v['text']),None
 def B_hash(v):
  label=b.baseline(v['task'],v['text']);return label,b.sha(b.canonical({'label':label}))
 def C_py(v):
  label=mod.run(NODE,v)['label'];return label,b.sha(b.canonical({'label':label}))
 def C_native(v):
  value=nol.run_patec_native(NODE,v,entry,'rust');assert value['backend']=='rust-ffi'
  return value['result']['value']['label'],value['result_sha256']
 methods={'B_raw':B_raw,'B_result_hash':B_hash,'C_py_locked_result_hash':C_py,'C_native_actual_dispatch_result_hash_and_audit':C_native}
 all_rows=[];metrics=[]
 for rep in range(rounds):
  for name in (list(methods) if rep%2==0 else list(reversed(methods))):
   fn=methods[name];ns=[];labels=[];records=[];start=time.perf_counter_ns()
   for x in cases:
    v={'task':x['task'],'text':x['text']};t=time.perf_counter_ns();label,h=fn(v);dt=time.perf_counter_ns()-t
    if h is not None:assert h==b.sha(b.canonical({'label':label}))
    ns.append(dt);labels.append(label);records.append({'id':x['id'],'label':label,'result_sha256':h,'latency_ns':dt})
   row={'method':name,'round':rep,'n':len(labels),'min_ms':min(ns)/1e6,'max_ms':max(ns)/1e6,'spread_ms':(max(ns)-min(ns))/1e6,**b.percentiles(ns),**b.score(labels,expected),'wall_ms':(time.perf_counter_ns()-start)/1e6,'sha256':b.sha(b''.join(b.canonical({'label':x})+b'\n' for x in labels))}
   assert row['accuracy']==1 and row['silent_corruption']==0
   metrics.append(row);all_rows.append({'method':name,'round':rep,'rows':records})
 assert len({x['sha256'] for x in metrics})==1
 # Whole public API (same warm process, registry reload) and whole CLI (new process)
 # use identical single fixture record and explicit denominator, not mixed with the N1000 batch.
 wall=[]
 for backend in ('python','default'):
  for i in range(cold_reps):
   t=time.perf_counter_ns();value=nol.run(NODE,inp,None if backend=='default' else backend);ms=(time.perf_counter_ns()-t)/1e6
   assert value['result_sha256']==cold['result_sha256']
   wall.append({'kind':'whole_public_api_warm_process','backend':backend,'sample_id':cases[0]['id'],'rep':i,'wall_ms':ms,'result_sha256':value['result_sha256']})
   t=time.perf_counter_ns();p=subprocess.run([sys.executable,'-B',str(ROOT/'nol.py'),'run',NODE,'--input','-',*([] if backend=='default' else ['--backend',backend])],input=json.dumps(inp).encode(),capture_output=True,check=True,timeout=90,cwd=ROOT);ms=(time.perf_counter_ns()-t)/1e6
   value=json.loads(p.stdout);assert not p.stderr and value['result_sha256']==cold['result_sha256']
   wall.append({'kind':'whole_cli_new_process','backend':backend,'sample_id':cases[0]['id'],'rep':i,'wall_ms':ms,'result_sha256':value['result_sha256'],'native_receipt':value.get('native_receipt')})
 summary={}
 for method in methods:
  rr=[x for x in metrics if x['method']==method];summary[method]={'n_per_round':1000,'rounds':rounds,**{k:statistics.median(x[k] for x in rr) for k in ('p50_ms','p95_ms','p99_ms','spread_ms','wall_ms')},'silent_corruption':max(x['silent_corruption'] for x in rr)}
 # Separate phase profiling, N=1000 each; no overlapping I/O or receipt work counted as kernel.
 phase={}
 def phase_measure(name,fn,seq):
  ns=[]
  for v in seq:
   t=time.perf_counter_ns();fn(v);ns.append(time.perf_counter_ns()-t)
  phase[name]={'n':len(ns),**b.percentiles(ns),'spread_ms':(max(ns)-min(ns))/1e6}
 inp_list=[{'task':x['task'],'text':x['text']} for x in cases]
 canon=[b.canonical(x) for x in inp_list]
 phase_measure('canonical_json',b.canonical,inp_list);phase_measure('sha256',b.sha,canon)
 phase_measure('fixture_json_parse',json.loads,canon)
 phase_measure('utf8_encode',lambda v:(v['task'].encode(),v['text'].encode()),inp_list)
 # direct Rust kernel call with predecoded byte buffers (includes Instant timer and native validation).
 payload=b''.join(x['task'].encode().hex().encode()+b'\t'+x['text'].encode().hex().encode()+b'\n' for x in cases)
 with tempfile.TemporaryDirectory(prefix='nol-v31-kernel-') as d:
  exe=pathlib.Path(d)/('kernel.exe' if sys.platform=='win32' else 'kernel')
  subprocess.run(['rustc','--edition=2021','-O',str(ROOT/'tools/patec_v31_kernel_bench.rs'),'-o',str(exe)],capture_output=True,check=True,timeout=60)
  kernel=[]
  for rep in range(rounds):
   t=time.perf_counter_ns();p=subprocess.run([str(exe)],input=payload,capture_output=True,check=True,timeout=30,cwd=d);wall_ms=(time.perf_counter_ns()-t)/1e6
   parts=[x.split('\t',1) for x in p.stdout.decode('ascii').splitlines()];ns=[int(x[0]) for x in parts];labels=[x[1] for x in parts]
   assert labels==expected
   kernel.append({'round':rep,'n':1000,**b.percentiles(ns),'spread_ms':(max(ns)-min(ns))/1e6,'wall_ms_including_process':wall_ms,'sha256':metrics[0]['sha256']})
   all_rows.append({'method':'C_direct_rust_kernel','round':rep,'rows':[{'id':x['id'],'label':l,'latency_ns':n} for x,l,n in zip(cases,labels,ns)]})
 phase['C_direct_rust_kernel']={'n_per_round':1000,'rounds':rounds,'round_metrics':kernel,**{k:statistics.median(x[k] for x in kernel) for k in ('p50_ms','p95_ms','p99_ms','spread_ms')}}
 report={'fixture_sha256':sha(fixture),'gold_sha256':sha(gold),'cpu':platform.processor(),'platform':platform.system(),'python':platform.python_version(),'registry_init_ms':registry_ms,'first_native_dispatch_ms':init_full_ms,'first_native_receipt':cold['native_receipt'],'summary':summary,'phase_profile':phase,'rounds':metrics,'single_record_reps_per_backend':cold_reps,'single_record_whole_wall':wall,'runtime_llm_calls':0,'limitations':'Warm batch pins registry once then actual run_patec_native dispatch verifies source/lock each call; Python and B only result hashing baseline, C adds audit/FFI/pin checks; whole public API and fresh CLI separate explicit N=1 repeated measurements; default route explicitly measured; direct Rust kernel predecoded and timed in Rust, no FFI host crossing. No extrapolation to production or non-PATEC.'}
 output.parent.mkdir(parents=True,exist_ok=True)
 output.write_text(json.dumps(report,indent=2),encoding='utf8');output.with_suffix('.rows.json').write_text(json.dumps(all_rows),encoding='utf8')
 print(json.dumps(summary,indent=2))
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--rounds',type=int,default=3);ap.add_argument('--cold-reps',type=int,default=3);ap.add_argument('--output',required=True);a=ap.parse_args();assert 1<=a.rounds<=20 and 1<=a.cold_reps<=20;run(a.rounds,a.cold_reps,a.output)

