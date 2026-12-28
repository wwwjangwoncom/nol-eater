"""Direct Python/JS independent parity: central registry intentionally not edited."""
import copy,hashlib,json,pathlib,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'src/cli'))
import launch_phase2b as nodes
p={'channel':'github','draft':'An original synthetic draft','logged_in':True,'account_verified':True,'prior_posts':[]}
c={'channel':'youtube','http_status':200,'phone_verified':True,'clickable_links':True,'custom_thumbnail':True,'account_age_days':None,'required_age_days':None,'link_count':None,'max_links':None}
s={'observed_at_ms':1000000,'github':{'stars':2,'forks':1,'issues':0},'youtube_oembed':True,'comments':[{'channel':'dev','comment_id':'c1','content_sha256':'a'*64}]}
t={'previous':s,'current':{**s,'observed_at_ms':8200000,'github':{'stars':3,'forks':0,'issues':1},'comments':[{'channel':'dev','comment_id':'c1','content_sha256':'b'*64},{'channel':'peerlist','comment_id':'c2','content_sha256':'c'*64}]}}
cases=[]
def add(id,data,status=None,ok=True):cases.append((id,data,status,ok))
for patch,status in [({},'REVIEW_ONLY'),({'channel':'show_hn'},'HOLD'),({'draft':'PATEC Co., LTD'},'HOLD'),({'draft':'patec co'},'HOLD'),({'logged_in':None},'HOLD'),({'account_verified':False},'HOLD'),({'prior_posts':[{'channel':'github','post_sha256':hashlib.sha256(p['draft'].encode()).hexdigest()}]},'HOLD')]:add(nodes.PREFLIGHT,{**p,**patch},status)
add(nodes.PREFLIGHT,{**p,'logged_in':1},ok=False)
add(nodes.PREFLIGHT,{**p,'prior_posts':[{'channel':'github','post_sha256':'a'*64}]*2},ok=False)
for patch,status in [({},'REVIEW_ONLY'),({'phone_verified':None},'HOLD'),({'clickable_links':False},'HOLD'),({'custom_thumbnail':False},'HOLD'),({'http_status':403},'HOLD'),({'channel':'hashnode','account_age_days':10,'required_age_days':5,'link_count':1,'max_links':2},'REVIEW_ONLY'),({'channel':'hashnode','account_age_days':1,'required_age_days':5,'link_count':1,'max_links':2},'HOLD'),({'channel':'hashnode'},'HOLD'),({'channel':'hashnode','account_age_days':10,'required_age_days':5,'link_count':4,'max_links':2},'HOLD'),({'channel':'show_hn'},'HOLD')]:add(nodes.CAPABILITY,{**c,**patch},status)
add(nodes.CAPABILITY,{**c,'http_status':600},ok=False)
add(nodes.MONITOR,t,'READY')
add(nodes.MONITOR,{'previous':s,'current':{**s,'observed_at_ms':8200000}},'READY')
add(nodes.MONITOR,{'previous':s,'current':{**t['current'],'observed_at_ms':1100000}},'HOLD')
add(nodes.MONITOR,{'previous':s,'current':{**t['current'],'github':None,'youtube_oembed':None,'comments':None}},'READY')
add(nodes.MONITOR,{'previous':s,'current':{**t['current'],'youtube_oembed':False}},'READY')
add(nodes.MONITOR,{'previous':s,'current':{**s,'observed_at_ms':0}},ok=False)
add(nodes.MONITOR,{'previous':s,'current':{**t['current'],'comments':[s['comments'][0]]*2}},ok=False)
add(nodes.MONITOR,{'previous':s,'current':{**t['current'],'comments':[{'channel':'dev','comment_id':'a\n','content_sha256':'c'*64}]}},ok=False)
assert nodes.run(nodes.MONITOR,t)['should_report'] is True
assert nodes.run(nodes.MONITOR,{'previous':s,'current':{**s,'observed_at_ms':8200000}})['should_report'] is False
runner="import {run} from './src/cli/launch_phase2b.mjs'; let data=JSON.parse(process.argv[1]); try{process.stdout.write(JSON.stringify(run(data[0],data[1])))}catch{process.exit(1)}"
hashes={}
rust="--rust" in sys.argv
for id,data,status,ok in cases:
 try:a=nodes.run(id,data)
 except ValueError:a=None
 b=subprocess.run(['node','--input-type=module','-e',runner,json.dumps([id,data],ensure_ascii=False)],cwd=ROOT,capture_output=True,encoding='utf8',timeout=20)
 assert (a is not None)==ok==(b.returncode==0),(id,data,a,b.stderr)
 if rust:
  binary=ROOT/"src/cli/native/bin"/("nol_automation_rust.exe" if sys.platform=="win32" else "nol_automation_rust")
  z=subprocess.run([str(binary),id],input=json.dumps(data,ensure_ascii=False),capture_output=True,encoding="utf8",timeout=20)
  assert (z.returncode==0)==ok,(id,data,z.stdout)
  if ok:
   rr=json.loads(z.stdout);assert rr["backend"]=="rust-native-automation" and rr["result"]["value"]==a and rr["extra_llm_calls"]==0
   assert rr["result_sha256"]==hashlib.sha256(json.dumps(a,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
 if ok:
  actual=json.loads(b.stdout);assert a==actual,(id,data,a,actual);assert a['status']==status and a['publication_authorized'] is False and a['extra_llm_calls']==0
  assert a['result_sha256']==hashlib.sha256(json.dumps({k:v for k,v in a.items() if k!='result_sha256'},sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
  hashes.setdefault(id,a['result_sha256'])
print(json.dumps({'status':'PASS','cases':len(cases),'python_js_calls':len(cases)*2,'rust_cases':len(cases) if rust else 0,'total_language_cases':len(cases)*(3 if rust else 2),'fixture_sha256':hashes,'external_actions':0,'extra_llm_calls':0}))
