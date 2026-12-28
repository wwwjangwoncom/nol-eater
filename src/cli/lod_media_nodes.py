"""One role per pure media node. Actual capture/encode/verification are host actions."""
import json,hashlib,re
CAPTURE='media.ui_capture_receipt.v1';FRAME='media.frame_extract_receipt.v1';ENCODE='media.encode_clip_receipt.v1';VERIFY='media.verify_clip.v1';CARD='media.comparison_card.v1'
IDS={CAPTURE:'Bind actual UI timeline to PASS performance receipt',FRAME:'Verify extracted capture frame bytes',ENCODE:'Verify actual MP4 and GIF encoding receipt',VERIFY:'Final decoded media and visual review gate',CARD:'Build scoped metrics from verified benchmark receipts'}
def ck(x):
 if not x:raise ValueError('Invalid bounded media receipt')
def exact(x,k):ck(type(x) is dict and set(x)==set(k.split()))
def num(x,l=0,h=10**12):ck(type(x) in (int,float) and l<=x<=h and int(x)==x);return int(x)
def dg(x):ck(type(x) is str and re.fullmatch('[a-f0-9]{64}',x));return x
def commit(x):ck(type(x) is str and re.fullmatch('[a-f0-9]{40}',x));return x
def status(x):ck(x in ('PASS','HOLD','FAIL'));return x
def array(x,n):ck(type(x) is list and len(x)<=n);return x
def norm(x):
 if type(x) is float and x.is_integer():return int(x)
 if type(x) is list:return [norm(v) for v in x]
 if type(x) is dict:return {k:norm(v) for k,v in x.items()}
 return x
def canon(x):return json.dumps(norm(x),sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def sha(x):return hashlib.sha256(canon(x).encode()).hexdigest()
def seal(x):x.update(advisory_only=True,external_actions=0,extra_llm_calls=0);x['result_sha256']=sha(x);return x
def held(reason):return seal({'status':'HOLD','reason':reason})
def sealed(x):
 ck(type(x) is dict and dg(x.get('result_sha256'))==sha({k:v for k,v in x.items() if k!='result_sha256'}) and x.get('external_actions')==0 and x.get('extra_llm_calls')==0);return x
def capture(v):
 exact(v,'performance_gate ui_commit ui_source_sha256 timeline')
 g=v['performance_gate'];exact(g,'status receipt_sha256 ui_commit ui_source_sha256')
 s=dg(v['ui_source_sha256']);c=commit(v['ui_commit']);proof=dg(g['receipt_sha256'])
 if status(g['status'])!='PASS' or commit(g['ui_commit'])!=c or dg(g['ui_source_sha256'])!=s:return held('performance_gate_not_pass_or_source_mismatch')
 if v['timeline'] is None:return seal({'status':'HOLD','reason':'actual_capture_missing','capture_allowed':True,'source_sha256':s,'performance_receipt_sha256':proof})
 t=v['timeline'];exact(t,'source_sha256 fixture_sha256 renderer_source_sha256 actual_ui width height duration_ms fps frames')
 fs=[]
 for i,f in enumerate(array(t['frames'],300)):
  exact(f,'index scheduled_ms observed_ms sha256 size');ck(num(f['index'],0,299)==i)
  fs.append(dict(index=i,scheduled_ms=num(f['scheduled_ms'],0,60000),observed_ms=num(f['observed_ms'],0,120000),sha256=dg(f['sha256']),size=num(f['size'],1,10**8)))
 fps=num(t['fps'],1,30);w=num(t['width'],1,8192);h=num(t['height'],1,8192);dur=num(t['duration_ms'],1,60000)
 ok=t['actual_ui'] is True and dg(t['source_sha256'])==s and w==1920 and h==1080 and dur==10000 and len(fs)==fps*10 and len({f['sha256'] for f in fs})>=2 and all(f['scheduled_ms']==i*1000//fps and 0<=f['observed_ms']-f['scheduled_ms']<=max(250,2000//fps) for i,f in enumerate(fs)) and all(fs[i]['observed_ms']>=fs[i-1]['observed_ms'] for i in range(1,len(fs)))
 if not ok:return held('capture_integrity_or_timing_unverified')
 normal={'source_sha256':s,'fixture_sha256':dg(t['fixture_sha256']),'renderer_source_sha256':dg(t['renderer_source_sha256']),'actual_ui':True,'width':w,'height':h,'duration_ms':dur,'fps':fps,'frames':fs}
 return seal({'status':'PASS','source_sha256':s,'performance_receipt_sha256':proof,'timeline_sha256':sha(normal),'frame_manifest_sha256':sha(fs),'timeline':normal})
def frame(v):
 exact(v,'capture frame_index receipt')
 c=sealed(v['capture'])
 if status(c['status'])!='PASS' or v['receipt'] is None:return held('actual_capture_or_frame_missing')
 i=num(v['frame_index'],0,299);fs=c['timeline']['frames'];ck(i<len(fs))
 f=fs[i];r=v['receipt'];exact(r,'timeline_sha256 index sha256 size width height')
 ok=dg(r['timeline_sha256'])==dg(c['timeline_sha256']) and num(r['index'],0,299)==i and dg(r['sha256'])==dg(f['sha256']) and num(r['size'],1,10**8)==f['size'] and num(r['width'],1,8192)==1920 and num(r['height'],1,8192)==1080
 return seal({'status':'PASS','frame':r}) if ok else held('frame_byte_binding_mismatch')
def encode(v):
 exact(v,'capture receipt');c=sealed(v['capture'])
 if status(c['status'])!='PASS' or v['receipt'] is None:return held('actual_capture_or_encode_missing')
 r=v['receipt'];exact(r,'timeline_sha256 frame_manifest_sha256 encoder_source_sha256 mp4 gif')
 def media(x,codec):
  exact(x,'sha256 size width height duration_ms audio_streams video_streams codec')
  dg(x['sha256']);num(x['size'],1,10**10)
  return num(x['width'],1,8192)==1920 and num(x['height'],1,8192)==1080 and 9950<=num(x['duration_ms'],1,60000)<=10050 and num(x['audio_streams'],0,16)==0 and num(x['video_streams'],0,16)==1 and x['codec']==codec
 ok=dg(r['timeline_sha256'])==dg(c['timeline_sha256']) and dg(r['frame_manifest_sha256'])==dg(c['frame_manifest_sha256']) and bool(dg(r['encoder_source_sha256'])) and media(r['mp4'],'h264') and media(r['gif'],'gif')
 return seal({'status':'PASS','receipt':r}) if ok else held('encode_binding_or_media_probe_mismatch')
def verify(v):
 exact(v,'capture encode receipt');c=sealed(v['capture']);e=sealed(v['encode']);r=v['receipt']
 if status(c['status'])!='PASS' or status(e['status'])!='PASS' or r is None:return held('actual_capture_encode_or_verify_missing')
 exact(r,'timeline_sha256 mp4_sha256 gif_sha256 mp4_full_decode gif_full_decode source_frames_verified visual_review_passed')
 z=e['receipt'];ok=dg(r['timeline_sha256'])==dg(c['timeline_sha256'])==dg(z['timeline_sha256']) and dg(r['mp4_sha256'])==dg(z['mp4']['sha256']) and dg(r['gif_sha256'])==dg(z['gif']['sha256']) and all(r[k] is True for k in ('mp4_full_decode','gif_full_decode','source_frames_verified','visual_review_passed'))
 return seal({'status':'PASS','verified_media':r}) if ok else held('decode_source_or_visual_not_verified')
def card(v):
 exact(v,'ab warm_change warm_change_independent dependency_example design_review scope');a=v['ab'];w=v['warm_change'];q=v['warm_change_independent'];d=v['dependency_example'];u=v['design_review']
 exact(a,'source_sha256 model median_llm_us median_nol_us provider_reported_total_tokens nol_runtime_llm_calls correct_each runs_each semantic_sha256')
 exact(w,'source_sha256 files median_full_us median_delta_us same_output_sha_count runs runtime_llm_calls');exact(q,'source_sha256 files median_full_us median_delta_us same_output_sha_count runs runtime_llm_calls');exact(u,'receipt_sha256 provider_reported_total_tokens model_turns archived_receipts agent_attested_receipts runtime_node_llm_calls')
 exact(d,'source_sha256 edited_source_files executed_nodes reused_nodes files scenario_path')
 A={k:(dg(a[k]) if k in ('source_sha256','semantic_sha256') else a[k] if k=='model' else num(a[k])) for k in a}
 W={k:(dg(w[k]) if k=='source_sha256' else num(w[k])) for k in w};Q={k:(dg(q[k]) if k=='source_sha256' else num(q[k])) for k in q};U={k:(dg(u[k]) if k=='receipt_sha256' else num(u[k])) for k in u};D={k:(dg(d[k]) if k=='source_sha256' else d[k] if k=='scenario_path' else num(d[k])) for k in d}
 ck(type(A['model']) is str and len(A['model'])<=80 and type(D['scenario_path']) is str and re.fullmatch(r'[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*',D['scenario_path']) and all(p not in ('.','..') for p in D['scenario_path'].split('/')))
 ck(v['scope']=='Separate measured synthetic fixtures; no LOD performance claim; no universal speed claim' and A['median_nol_us']>0 and A['median_llm_us']>0 and A['correct_each']==A['runs_each']>0 and A['nol_runtime_llm_calls']==0 and W['median_delta_us']>0 and W['median_full_us']>0 and W['same_output_sha_count']==W['runs']>0 and W['runtime_llm_calls']==0 and D['edited_source_files']>0 and D['executed_nodes']+D['reused_nodes']==D['files']==W['files'])
 ck(Q['median_delta_us']>0 and Q['median_full_us']>0 and Q['same_output_sha_count']==Q['runs']>0 and Q['runtime_llm_calls']==0 and Q['files']==W['files'] and Q['source_sha256']!=W['source_sha256'] and U['provider_reported_total_tokens']>0 and U['model_turns']==U['archived_receipts']+U['agent_attested_receipts'] and U['runtime_node_llm_calls']==0)
 return seal({'status':'PASS','facts':{'ab':A,'warm_change':W,'warm_change_independent':Q,'dependency_example':D,'design_review':U,'scope':v['scope']},'independent_warm_ratio_x100':(Q['median_full_us']*100+Q['median_delta_us']//2)//Q['median_delta_us'],'ab_ratio_x100':(A['median_llm_us']*100+A['median_nol_us']//2)//A['median_nol_us'],'warm_ratio_x100':(W['median_full_us']*100+W['median_delta_us']//2)//W['median_delta_us'],'lod_performance_claim':False})
def run(id,v):ck(id in IDS);return {CAPTURE:capture,FRAME:frame,ENCODE:encode,VERIFY:verify,CARD:card}[id](v)
def describe(id):ck(id in IDS);return {'id':id,'description':IDS[id],'version':'1.0.0','capabilities':dict.fromkeys(('file','network','env','time','random','state'),False),'backend':'python-stdlib','extra_llm_calls':0}
