"""V3 native isolated benchmark. No frozen output writes; standard lib only."""
import argparse, ctypes, hashlib, importlib.util, json, pathlib, platform, statistics, subprocess, sys, tempfile, time
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tools'))
import nol
import patec_bench as b
NODE=b.NODE
SRC=ROOT/'tools/patec_v3_native.rs'
LOCK=ROOT/'tools/patec_v3_native.lock.json'
def native_pin():return hashlib.sha256(SRC.read_bytes().replace(b'\r\n',b'\n')).hexdigest()
def read_lock():
 lock=json.loads(LOCK.read_text(encoding='utf8')); assert lock['node_id']==NODE and native_pin()==lock['native_source_lf_sha256'],'native source pin mismatch'; return lock
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
class Native:
 def __init__(self,d):
  lock=read_lock(); self.pin_before=sha(SRC); self.source_lf_pin=lock['native_source_lf_sha256']
  self.bin=pathlib.Path(d)/('patec.dll' if sys.platform=='win32' else 'libpatec.so')
  t=time.perf_counter_ns()
  cp=subprocess.run(['rustc','--edition=2021','--crate-type=cdylib','-C','opt-level=3',str(SRC),'-o',str(self.bin)],capture_output=True,check=True)
  self.build_ns=time.perf_counter_ns()-t
  assert sha(SRC)==self.pin_before,'Native source changed during compilation'
  self.binary_sha=sha(self.bin)
  self.lib=ctypes.CDLL(str(self.bin)); self.f=self.lib.patec_extract
  self.f.argtypes=[ctypes.c_char_p,ctypes.c_size_t,ctypes.c_char_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t]
  self.f.restype=ctypes.c_size_t
 def close(self):
  if sys.platform=='win32' and self.lib is not None:
   import _ctypes
   handle=self.lib._handle; self.f=None; self.lib=None; _ctypes.FreeLibrary(handle)
 def encode(self,t,s): return t.encode('utf8'),s.encode('utf8')
 def call(self,t,s,out):
  n=self.f(t,len(t),s,len(s),out,len(out))
  if not 0<n<=len(out): raise RuntimeError('native invalid result size')
  return out.raw[:n].decode('ascii')
 def extract(self,t,s):
  if not isinstance(t,str) or not isinstance(s,str):return 'HOLD'
  try: a,z=self.encode(t,s)
  except UnicodeEncodeError:return 'HOLD'
  return self.call(a,z,ctypes.create_string_buffer(64))
def measure(fn,cases,expected,receipt=False):
 ns=[]; rs=[]; raw=[]; t0=time.perf_counter_ns()
 for c in cases:
  inp={'task':c['task'],'text':c['text']}
  t=time.perf_counter_ns(); label=fn(inp)
  hashes={}
  if receipt: hashes={'input_sha256':b.sha(b.canonical(inp)),'result_sha256':b.sha(b.canonical({'label':label}))}
  dt=time.perf_counter_ns()-t
  ns.append(dt);rs.append(label);raw.append({'id':c['id'],'label':label,'latency_ns':dt,**hashes})
 return {'n':len(rs),**b.score(rs,expected),**b.percentiles(ns),'wall_ms':(time.perf_counter_ns()-t0)/1e6,'sha256':b.sha(b''.join(b.canonical({'label':x})+b'\n' for x in rs))},raw
def run(rounds,output):
 if rounds<1:raise ValueError('rounds must be positive')
 output=pathlib.Path(output).resolve()
 safe=(ROOT/'reports/v3-master-upgrade').resolve()
 if not output.is_relative_to(safe):raise ValueError('output outside V3 report folder')
 fixture=ROOT/'fixtures/patec_1000.jsonl';gold=ROOT/'fixtures/gold.jsonl'
 assert sha(fixture)=='172d82114a9623e3a09ba9e298c83ba85354ec70c28fad9aa70beecfce60d570'
 assert sha(gold)=='ede1a70e7d35a30b5665225cf6bf860687f70a566ee65dd9c0e99884be536726'
 cases=b.rows(fixture); gs=b.rows(gold)
 assert len(cases)==len(gs)==1000 and [x['id'] for x in cases]==[x['id'] for x in gs]
 expected=[x['label'] for x in gs]
 t=time.perf_counter_ns(); registry=nol.automation_registry(); registry_ns=time.perf_counter_ns()-t
 mod,pin=registry[NODE]
 assert pin==read_lock()['reference_node_source_sha256'],'reference node pin mismatch'
 with tempfile.TemporaryDirectory(prefix='patec-v3-') as d:
  native=Native(d); meta={'source_sha256':native.pin_before,'source_lf_sha256':native.source_lf_pin,'lock_sha256':sha(LOCK),'binary_sha256':native.binary_sha,'build_ns':native.build_ns}
  out=ctypes.create_string_buffer(64)
  bm=lambda v:b.baseline(v['task'],v['text'])
  cm=lambda v:mod.run(NODE,v)['label']
  nm=lambda v:native.extract(v['task'],v['text'])
  # End-to-end both methods include input dispatch and extraction; receipt variants add the exact same 2 SHA operations.
  definitions={'B_raw':(bm,False),'B_receipt':(bm,True),'C_locked_py_receipt':(cm,True),'C_native_raw':(nm,False),'C_native_receipt':(nm,True)}
  pre=[native.encode(x['task'],x['text']) for x in cases]
  pre=dict(zip([x['id'] for x in cases],pre))
  timings=[]; allraw=[]
  for i in range(rounds):
   for k in (list(definitions) if i%2==0 else list(reversed(definitions))):
    fn,receipts=definitions[k]; row,raw=measure(fn,cases,expected,receipts)
    row.update(round=i,method=k); timings.append(row);allraw.append({'round':i,'method':k,'rows':raw})
   # Kernel + FFI: pre-encoded inputs and reused output buffer; not comparable to full per-row Python invocation.
   start=time.perf_counter_ns(); ns=[]; labels=[]
   for c in cases:
    a,z=pre[c['id']]; t=time.perf_counter_ns();label=native.call(a,z,out);ns.append(time.perf_counter_ns()-t);labels.append(label)
   timings.append({'round':i,'method':'C_native_preencoded_ffi','n':1000,**b.score(labels,expected),**b.percentiles(ns),'wall_ms':(time.perf_counter_ns()-start)/1e6,'sha256':b.sha(b''.join(b.canonical({'label':x})+b'\n' for x in labels))})
  # Phase profiling on same fixture, kept separate from end-to-end. JSON and hash costs measured independently.
  phase={}
  for name,fn in [('canonical_json_ns',lambda c:b.canonical({'task':c['task'],'text':c['text']})),('ffi_encode_ns',lambda c:native.encode(c['task'],c['text']))]:
   ns=[]
   for c in cases:
    t=time.perf_counter_ns();fn(c);ns.append(time.perf_counter_ns()-t)
   phase[name]=b.percentiles(ns)
  canonical_inputs=[b.canonical({'task':c['task'],'text':c['text']}) for c in cases];ns=[]
  for inp in canonical_inputs:
   t=time.perf_counter_ns();b.sha(inp);ns.append(time.perf_counter_ns()-t)
  phase['hash_input_ns']=b.percentiles(ns)
  summaries={}
  for k in sorted({t['method'] for t in timings}):
   sel=[t for t in timings if t['method']==k]
   summaries[k]={v:statistics.median(x[v] for x in sel) for v in ('p50_ms','p95_ms','p99_ms','wall_ms')}
   summaries[k].update(n=1000,rounds=rounds,accuracy=min(x['accuracy'] for x in sel),silent_corruption=max(x['silent_corruption'] for x in sel))
  assert all(x['accuracy']==1 and x['silent_corruption']==0 for x in timings)
  assert len({x['sha256'] for x in timings})==1
  result={'fixture_sha256':sha(fixture),'gold_sha256':sha(gold),'node_pin':pin,'registry_integrity_load_ns':registry_ns,'native':meta,'cpu':platform.processor(),'os':platform.system(),'python':platform.python_version(),'result_sha256':timings[0]['sha256'],'summary':summaries,'rounds':timings,'phase_profile':phase,'runtime_llm_calls':0,'scope':'native FFI includes conversion and validation; raw vs receipt matched separately; kernel preencoded not apples-to-apples; compilation and pin cost separately; no production claim'}
  output.parent.mkdir(parents=True,exist_ok=True)
  output.write_text(json.dumps(result,indent=2),encoding='utf8')
  output.with_suffix('.rows.json').write_text(json.dumps(allraw),encoding='utf8')
  print(json.dumps(result['summary'],indent=2))
  native.close()
 return result
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--rounds',type=int,default=3);ap.add_argument('--output',required=True);args=ap.parse_args();run(args.rounds,args.output)

