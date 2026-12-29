"""Reproducible PATEC case 0 synthetic-only benchmark. Run from any cwd."""
import argparse,csv,hashlib,json,os,pathlib,re,statistics,subprocess,sys,tempfile,time,shutil,uuid
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import nol
REPORTS_DIR=ROOT/'reports'
ARCHIVED_OUT=REPORTS_DIR/'patec-3way-proof'
NODE='p_bench.patec_3way.v1'
PINNED_FIXTURE_SHA256='172d82114a9623e3a09ba9e298c83ba85354ec70c28fad9aa70beecfce60d570'
PINNED_GOLD_SHA256='ede1a70e7d35a30b5665225cf6bf860687f70a566ee65dd9c0e99884be536726'
def canonical(o):return json.dumps(o,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
def sha(o):return hashlib.sha256(o).hexdigest()
def rows(p):return [json.loads(x) for x in p.read_text(encoding='utf-8-sig').splitlines() if x.strip()]
def write_json(p,o):p.write_bytes(json.dumps(o,indent=2,sort_keys=True,ensure_ascii=True).encode()+b'\n')
def write_rows(p,rs):p.write_bytes(b''.join(canonical(r)+b'\n' for r in rs))
# Optimized independent regex baseline; same documented contract as C. No artificial weakness.
pattern=re.compile(r'\s*([a-zA-Z_]+)\s*=\s*([a-zA-Z0-9_]+)\s*')
types={
'lead':{'intent':r'buy|sell','machine':r'rolling_mill|press|slitter','verified':r'[01]'},
'notice':{'action':r'buy|sell|award','state':r'open|closed','machine':r'rolling_mill|press'},
'mail':{'purpose':r'rfq|followup|spam|receipt','machine':r'rolling_mill|press','attachment':r'[01]'},
'quote':{'currency':r'USD|EUR','qty':r'[1-9]','unit':r'[1-9][0-9]00'}}
schemas={t:{k:re.compile(v) for k,v in s.items()} for t,s in types.items()}
def baseline(t,s):
 if t not in schemas or len(s)>4096:return 'HOLD'
 d={}; schema=schemas[t]
 for p in s.split(';'):
  m=pattern.fullmatch(p)
  if m is None:return 'HOLD'
  k,v=m.groups();k=k.lower()
  if k in d or k not in schema or not schema[k].fullmatch(v):return 'HOLD'
  d[k]=v
 if len(d)!=len(schema):return 'HOLD'
 if t=='quote':return '%s:%d'%(d['currency'],int(d['qty'])*int(d['unit']))
 if d['machine']!='rolling_mill':return 'other'
 if t=='lead':return 'qualified' if d['intent']=='buy' and d['verified']=='1' else 'other'
 if t=='notice':return d['action'] if d['state']=='open' and d['action']!='award' else 'other'
 return 'opportunity' if d['purpose'] in ('rfq','followup') else 'other'
def score(pred,expected):
 if len(pred)!=len(expected) or len(expected)==0:raise ValueError(f'score requires non-empty equal-length sequences, got {len(pred)} and {len(expected)}')
 correct=sum(a==b for a,b in zip(pred,expected))
 # Exact label micro: positive means any accepted (non-HOLD) result, including wrong label FP + FN.
 tp=sum(a==b and b!='HOLD' for a,b in zip(pred,expected))
 fp=sum(a!='HOLD' and a!=b for a,b in zip(pred,expected))
 fn=sum(b!='HOLD' and b!=a for a,b in zip(pred,expected))
 p=tp/(tp+fp) if tp+fp else 0;r=tp/(tp+fn) if tp+fn else 0
 return {'accuracy':correct/len(expected),'precision':p,'recall':r,'f1':2*p*r/(p+r) if p+r else 0,
 'silent_corruption':fp,'correct_quarantine':sum(a==b=='HOLD' for a,b in zip(pred,expected)),
 'false_quarantine':sum(a=='HOLD' and b!='HOLD' for a,b in zip(pred,expected))}
def percentiles(ns):
 n=sorted(ns);return {f'p{q}_ms':n[min(len(n)-1,max(0,__import__('math').ceil(len(n)*q/100)-1))]/1e6 for q in [50,95,99]}
def run_arm(fn,cases,expected,receipt=False):
 if len(cases)!=len(expected) or len(cases)==0:raise ValueError(f'run_arm requires non-empty equal-length sequences, got {len(cases)} and {len(expected)}')
 t0=time.perf_counter_ns();results=[];ts=[];log=[]
 for x,g in zip(cases,expected):
  inp={'task':x['task'],'text':x['text']};t=time.perf_counter_ns();v=fn(inp); a=v['label'] if isinstance(v,dict) else v
  row={'id':x['id'],'label':a,'expected':g,'variant':x['variant']}
  if receipt:row.update(input_sha256=sha(canonical(inp)),result_sha256=sha(canonical({'label':a})))
  delta=time.perf_counter_ns()-t;ts.append(delta);results.append(a);log.append({**row,'latency_ns':delta})
 total=time.perf_counter_ns()-t0
 return results,{'n':len(cases),**score(results,expected),**percentiles(ts),'wall_ms':total/1e6,'drift_recovery':sum(x['variant']!='normal' and a==b!='HOLD' for x,a,b in zip(cases,results,expected)),'runtime_llm_calls':0,'incremental_api_cost_usd':0,'incremental_api_cost_krw':0},log
def validate_fixture_gold(cases,gold):
 if not cases or not gold:raise ValueError('fixture and gold must be non-empty')
 if len(cases)!=len(gold):raise ValueError(f'fixture/gold count mismatch: {len(cases)} != {len(gold)}')
 seen=set()
 for idx,(x,g) in enumerate(zip(cases,gold)):
  cid=x.get('id') if isinstance(x,dict) else None
  gid=g.get('id') if isinstance(g,dict) else None
  if not isinstance(cid,str) or not cid or not isinstance(gid,str) or not gid:raise ValueError(f'missing or invalid id at index {idx}')
  if cid!=gid:raise ValueError(f'id order mismatch at index {idx}: {cid!r} != {gid!r}')
  if cid in seen:raise ValueError(f'duplicate id: {cid!r}')
  seen.add(cid)
def resolve_out_dir(out_arg=None,reports_root=None):
 base=(pathlib.Path(reports_root) if reports_root is not None else REPORTS_DIR).resolve()
 archived=(base/'patec-3way-proof').resolve()
 if out_arg is not None:
  out=pathlib.Path(out_arg).resolve()
  if out==archived or archived in out.parents:raise ValueError(f'refusing archived output path: {out}')
  if out.exists():raise FileExistsError(f'refusing to overwrite existing output directory: {out}')
  out.mkdir(parents=True,exist_ok=False)
  return out
 base.mkdir(parents=True,exist_ok=True)
 stamp=time.strftime('%Y%m%d-%H%M%S')
 out=base/f'patec-3way-run-{stamp}-{uuid.uuid4().hex[:8]}'
 out.mkdir(parents=True,exist_ok=False)
 return out
def manifest_relpath(path,root,out_dir):
 # Every path uses ONE base: the directory containing SHA256SUMS.txt.
 return pathlib.Path(os.path.relpath(pathlib.Path(path).resolve(),pathlib.Path(out_dir).resolve())).as_posix()
def evaluate_arm_a(ars,cases,gold):
 case_by_id={r['id']:r for r in cases};gold_by_id={r['id']:r for r in gold}
 seen=set();accepted=[]
 for idx,row in enumerate(ars):
  if not isinstance(row,dict):raise ValueError(f'arm_a row {idx} is malformed: expected object')
  rid=row.get('id');label=row.get('label')
  if not isinstance(rid,str) or rid not in case_by_id:raise ValueError(f'arm_a row {idx} has invalid or unknown id: {rid!r}')
  if not isinstance(label,str) or not label:raise ValueError(f'arm_a row {idx} has invalid label: {label!r}')
  if rid in seen:raise ValueError(f'arm_a duplicate accepted id: {rid!r}')
  usage=row.get('usage')
  if usage is not None and not isinstance(usage,dict):raise ValueError(f'arm_a row {idx} has malformed usage')
  seen.add(rid);accepted.append(row)
 if not accepted:raise ValueError('arm_a contains no accepted records')
 yy=[gold_by_id[r['id']]['label'] for r in accepted];pp=[r['label'] for r in accepted]
 am={'n':len(accepted),'attempts':len(ars),'status':'measured subscription sample, not 1000 API calls',**score(pp,yy)}
 lat=[r['elapsed_ms']*1e6 for r in accepted if isinstance(r.get('elapsed_ms'),(int,float)) and not isinstance(r.get('elapsed_ms'),bool)]
 if lat:am.update(percentiles(lat))
 am['provider_usage']={k:sum((r.get('usage') or {}).get(k,0) or 0 for r in accepted) for k in ('input_tokens','output_tokens','thinking_tokens','cache_read_tokens','total_tokens')}
 am['drift_recovery']=sum(case_by_id[r['id']]['variant']!='normal' and r['label']==gold_by_id[r['id']]['label']!='HOLD' for r in accepted)
 am['actual_extra_api_cost']='no separate paid API; subscription quota consumed, billing not directly verified'
 am['model']=accepted[0].get('model')
 am['extrapolated_uncached_gpt54mini_usd']=1000/len(accepted)*(am['provider_usage']['input_tokens']*.75+am['provider_usage']['output_tokens']*4.5)/1e6
 am['extrapolated_uncached_gpt54mini_krw']=am['extrapolated_uncached_gpt54mini_usd']*1335.8
 return accepted,am
def native(cases,expected,python_labels,out_dir):
 if len(cases)!=len(expected) or len(cases)!=len(python_labels):raise ValueError('native row count mismatch')
 if any(any(ch in x[k] for ch in '\t\r\n') for x in cases for k in ('task','text')):raise ValueError('legacy TSV cannot encode embedded tab or newline; use a structured transport')
 inp=''.join(x['task']+'\t'+x['text']+'\n' for x in cases).encode()
 result={'python':{'status':'PASS','rows':len(cases),'sha256':sha(b''.join(canonical({'label':x})+b'\n' for x in python_labels))}}
 logs={}
 with tempfile.TemporaryDirectory(prefix='patec-proof-') as d:
  d=pathlib.Path(d);suffix='.exe' if os.name=='nt' else ''
  rust=d/('patec_rust'+suffix);cpp=d/('patec_cpp'+suffix)
  commands={'js':[shutil.which('node') or 'node',str(ROOT/'tools/patec_extract.mjs')]}
  builds={'rust':[shutil.which('rustc') or 'rustc','--edition=2021','-O',str(ROOT/'tools/patec_extract.rs'),'-o',str(rust)]}
  if os.name=='nt':
   v=pathlib.Path(os.environ.get('ProgramFiles','C:/Program Files'))/'Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
   bat=d/"compile.bat";bat.write_text(f'@call "{v}" >nul\n@if errorlevel 1 exit /b 1\n@cl /nologo /O2 /EHsc /std:c++17 /utf-8 "{ROOT/"tools/patec_extract.cpp"}" /Fe:"{cpp}" /Fo:"{d/"patec.obj"}"\n',encoding="ascii");builds["cpp"]=["cmd","/d","/c",str(bat)]
  else:builds['cpp']=[shutil.which('g++') or 'g++','-std=c++17','-O2',str(ROOT/'tools/patec_extract.cpp'),'-o',str(cpp)]
  for lang,cmd in builds.items():
   try:
    p=subprocess.run(cmd,cwd=d,capture_output=True,timeout=120);logs[lang]=p.stdout.decode(errors='replace')+p.stderr.decode(errors='replace')
    if p.returncode:raise RuntimeError('build exited '+str(p.returncode))
    commands[lang]=[str(rust if lang=='rust' else cpp)]
   except Exception as e:result[lang]={'status':'HOLD','reason':str(e)}
  for lang,cmd in commands.items():
   try:
    t=time.perf_counter_ns();p=subprocess.run(cmd,input=inp,capture_output=True,timeout=120);wall=(time.perf_counter_ns()-t)/1e6
    if p.returncode:raise RuntimeError(p.stderr.decode(errors='replace')[:1000])
    labels=p.stdout.decode('utf-8').splitlines()
    digest=sha(b''.join(canonical({'label':x})+b'\n' for x in labels))
    mismatch=sum(a!=b for a,b in zip(python_labels,labels))+abs(len(labels)-len(python_labels))
    result[lang]={'status':'PASS' if mismatch==0 else 'FAIL','rows':len(labels),'row_mismatches':mismatch,'sha256':digest,'wall_ms_including_process':wall}
    write_rows(out_dir/f'arm_c_{lang}.jsonl',[{'id':x['id'],'label':l,'result_sha256':sha(canonical({'label':l}))} for x,l in zip(cases,labels)])
   except Exception as e:result[lang]={'status':'HOLD','reason':str(e)}
 write_json(out_dir/'native_build_logs.json',logs)
 return result
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--arm-a');ap.add_argument('--out');a=ap.parse_args()
 fixture_path=ROOT/'fixtures/patec_1000.jsonl';gold_path=ROOT/'fixtures/gold.jsonl'
 if not fixture_path.is_file() or not gold_path.is_file():raise FileNotFoundError('pinned fixture or gold file missing')
 if sha(fixture_path.read_bytes())!=PINNED_FIXTURE_SHA256 or sha(gold_path.read_bytes())!=PINNED_GOLD_SHA256:raise ValueError('pinned fixture/gold SHA mismatch')
 cases=rows(fixture_path);gold=rows(gold_path);validate_fixture_gold(cases,gold)
 if len(cases)!=1000:raise ValueError(f'expected 1000 fixture rows, got {len(cases)}')
 expected=[g['label'] for g in gold]
 out_dir=resolve_out_dir(a.out)
 t=time.perf_counter_ns();registry=nol.automation_registry();load_ms=(time.perf_counter_ns()-t)/1e6
 module,pin=registry[NODE]
 b,bm,bl=run_arm(lambda v:baseline(v['task'],v['text']),cases,expected)
 c,cm,cl=run_arm(lambda v:module.run(NODE,v),cases,expected,True)
 cm['registry_integrity_load_ms']=load_ms
 parity=native(cases,expected,c,out_dir);write_rows(out_dir/'arm_b.jsonl',bl);write_rows(out_dir/'arm_c.jsonl',cl)
 am={'n':0,'status':'HOLD: no measured model calls','accuracy':None,'precision':None,'recall':None,'f1':None,'silent_corruption':None,'drift_recovery':None,'p50_ms':None,'p95_ms':None,'p99_ms':None,'incremental_api_cost_usd':None}
 # Model price counterfactual, NOT measured costs. 700 input / 15 output per request scenarios.
 pricing={'source':'https://developers.openai.com/api/docs/pricing?latest-pricing-expanded=true','as_of':'2026-12-29 KST','model':'GPT-5.4 mini Standard','usd_per_million_input':0.75,'usd_per_million_output':4.50,'usdkrw':1335.8,'usdkrw_date':'2026-12-28','usdkrw_source':'https://english.mofe.go.kr/?boardCd=N0001&division=018','assumed_input_tokens':700,'assumed_output_tokens':15,'assumed_calls':1000}
 pricing['scenario_usd']=1000*(700*.75+15*4.50)/1e6;pricing['scenario_krw']=pricing['scenario_usd']*1335.8
 if a.arm_a:
  ars=rows(pathlib.Path(a.arm_a))
  accepted,am_eval=evaluate_arm_a(ars,cases,gold)
  write_rows(out_dir/'arm_a.jsonl',accepted)
  am.update(am_eval)
 summary={'fixture_sha256':sha(fixture_path.read_bytes()),'gold_sha256':sha(gold_path.read_bytes()),'node_source_sha256':pin,'normal':sum(x['variant']=='normal' for x in cases),'drift':sum(x['variant']!='normal' for x in cases),'expected_hold':expected.count('HOLD'),'arm_a':am,'arm_b':bm,'arm_c':cm,'parity':parity,'pricing_counterfactual':pricing,'scope':'Synthetic structured fixture only; no actual PATEC data, network or paid API. B/C time on same host; C timing includes audit hashing.'}
 write_json(out_dir/'bench_summary.json',summary)
 fields=sorted(set().union(*(set(m) for m in [am,bm,cm])))
 with (out_dir/'bench_summary.csv').open('w',newline='',encoding='utf8') as f:
  w=csv.DictWriter(f,fieldnames=['arm']+fields);w.writeheader();w.writerows([{'arm':n,**m} for n,m in [('A',am),('B',bm),('C',cm)]])
 report=f"""# PATEC Case 0 — truth report
Synthetic only; seed 20261229, 250 per task, 850 regular + 150 drift, {summary['expected_hold']} contract violations. Independent gold generated from latent scenario rather than parser results.
- B accuracy {bm['accuracy']:.3%}, C accuracy {cm['accuracy']:.3%}; silent corruption B/C {bm['silent_corruption']}/{cm['silent_corruption']}.
- B p50/p95/p99 {bm['p50_ms']:.6f}/{bm['p95_ms']:.6f}/{bm['p99_ms']:.6f} ms; C {cm['p50_ms']:.6f}/{cm['p95_ms']:.6f}/{cm['p99_ms']:.6f} ms. B wall {bm['wall_ms']:.3f}ms, C wall {cm['wall_ms']:.3f}ms + registry pin load {load_ms:.3f}ms. In-process batch, not independent process calls.
- C runtime LLM calls 0; B also 0. Correct quarantine B/C {bm['correct_quarantine']}/{cm['correct_quarantine']}; valid drift recovery B/C {bm['drift_recovery']}/{cm['drift_recovery']}. No automatic repair of malformed inputs; held for review.
- A: {am['status']}; sample n={am['n']}. No claim of A full-set accuracy or speed. Model usage, subscription wall elapsed and GPT-5.4 mini hypothetical price based on measured Gemini CLI token counts: {json.dumps(am,ensure_ascii=True)}. Four concurrent fresh CLI processes include startup and contention. Cache-read separately reported, not subtracted; this counterfactual is different provider and not a Gemini invoice. Model price is a scenario only: USD {pricing['scenario_usd']:.4f} / KRW {pricing['scenario_krw']:.2f} for 1000 calls assuming 700 input/15 output tokens each, uncached GPT-5.4 mini dated 2026-12-29 KST. Not actual spend.
- B is a competent independent regex baseline, same contract; if faster, that is the result. C offers pinned source identity, per-row SHA receipts and cross-language agreement, not exclusive correctness. Both still need humans for HOLD cases; review cost unknown. Neither labor nor amortized implementation/host/electricity cost measured.
- Customer monthly KRW 10M assumption: no measured conversion to savings; if all of 10M were model usage displaced by deterministic execution, incremental API savings upper bound 100%, excluding labor/verification/infrastructure and startup. Existing B may be equally cheap, so C incremental API savings vs B = 0 KRW. Do not extrapolate synthetic accuracy into production.
- Language parity: {json.dumps(parity,ensure_ascii=True)}. Native runs are independent process extraction over TSV encoding identical task/text; SHA over canonical JSON result vector calculated by common independent harness, one result per input. Native process wall includes startup.
- Reproduce from source/bundle in empty checkout: python tools/patec_bench.py (Python 3, Node, rustc, C++17 compiler; Windows VS2022 Community or Linux g++). Without recorded A log, A is HOLD. For recorded sample: python tools/patec_bench.py --arm-a reports/patec-3way-proof/arm_a.jsonl. Timing and execution receipts intentionally vary. Reruns read SHA-pinned fixtures, never overwrite historical evidence, and use a fresh output dir. Verify new SHA256SUMS.txt from its own directory.
- Input scope is synthetic key=value messages, not free-text multilingual production documents; no real customer, financial record, or operational integration.
"""
 (out_dir/'REPORT_CASE0_TRUTH.md').write_text(report,encoding='utf8')
 files=[fixture_path,gold_path,ROOT/'tools/patec_generate.py',ROOT/'tools/patec_bench.py',ROOT/'src/cli/patec_3way.py',*[ROOT/'tools'/f'patec_extract.{e}' for e in ['mjs','rs','cpp']],*[p for p in out_dir.iterdir() if p.is_file() and p.name!='SHA256SUMS.txt']]
 (out_dir/'SHA256SUMS.txt').write_text(''.join(f'{sha(p.read_bytes())}  {manifest_relpath(p,ROOT,out_dir)}\n' for p in sorted(files)),encoding='ascii')
 print(json.dumps(summary,ensure_ascii=True))
 if any(x.get('status')!='PASS' for x in parity.values()) or len(parity)!=4 or cm['accuracy']!=1:raise SystemExit(2)
if __name__=='__main__':main()

