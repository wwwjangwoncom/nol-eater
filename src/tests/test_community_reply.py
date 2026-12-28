import copy,hashlib,json,pathlib,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'src/cli'))
import community_reply as n
base={'mailbox':'gmail','sender':'Notifications <notice@updates.itch.io>','subject':'New reply','text':'','html':'<a href="https://itch.io/post/12345">Reply</a> <a href="https://itch.io/t/54321/test-topic">Topic</a>','sender_authenticated':True,'prior_dedup_sha256':[]}
cases=[]
def add(id,data,status=None,ok=True):cases.append((id,data,status,ok))
add(n.EXTRACT,base,'LINK_CANDIDATE')
group={**base,'html':'<a href="https://itch.io/post/111">Reply by Alpha</a> <a href="https://itch.io/post/222">Reply by Beta</a> <a href="https://itch.io/t/1/first">Topic</a>'}
g=n.extract(group);assert len(g['candidates'])==2 and g['candidate'] is None
add(n.EXTRACT,group,'LINK_CANDIDATE')
add(n.EXTRACT,{**group,'prior_dedup_sha256':[g['candidates'][0]['dedup_sha256']]},'LINK_CANDIDATE')
add(n.EXTRACT,{**group,'prior_dedup_sha256':[x['dedup_sha256'] for x in g['candidates']]},'HOLD')
assert n.extract(base)['candidate']['thread_id']=='54321'
for sender,url in [
 ('notify@dev.to','https://dev.to/example/comment/abc1'),('notify@github.com','https://github.com/Owner/Repo/issues/12#issuecomment-234'),
 ('notify@hashnode.com','https://demo.hashnode.dev/article#comment-abcd'),('notify@peerlist.io','https://peerlist.io/demo/project/test#comment-abc'),
 ('notify@twitter.com','https://twitter.com/example/status/1234'),('notify@youtube.com','https://www.youtube.com/watch?v=abcdefghijk&lc=comment123'),
 ('notify@redditmail.com','https://www.reddit.com/r/demo/comments/a1/title/b2/'),('notify@discord.com','https://discord.com/channels/11/22/33')]:
 add(n.EXTRACT,{**base,'sender':sender,'html':'<a href="'+url.replace('&','&amp;')+'">reply</a>'},'LINK_CANDIDATE')
for patch in [
 {'sender':'notify@dev.to','html':'<a href="https://url799.dev.to/ls/opaque?token=private-synthetic">Reply</a>'},
 {'sender':'bad@github.com.evil.example','html':'https://github.com/owner/repo/issues/2#issuecomment-1'},
 {'sender_authenticated':None}, {'sender_authenticated':False},
 {'html':'https://itch.io/post/111 https://itch.io/post/222'},
 {'html':'https://itch.io/post/12345 https://itch.io/t/1/first https://itch.io/t/2/second'},
 {'html':'https://itch.io.evil.example/post/12345'},
 {'html':'https://itch.io@evil.example/post/12345'},
 {'html':'https://itch.io/post/%31'},
 {'html':'https://itch.io/post/../12345'},
 {'prior_dedup_sha256':[n.extract(base)['dedup_sha256']]},
 {'mailbox':'naver','sender':'notice@dev.to','html':'https://url799.dev.to/ls/tracking?token=abc'},
 ]:add(n.EXTRACT,{**base,**patch},'HOLD')
add(n.EXTRACT,{**base,'sender_authenticated':1},ok=False)
add(n.EXTRACT,{**base,'prior_dedup_sha256':['a'*64,'a'*64]},ok=False)
gh={'platform':'github','reply_url':'https://github.com/owner/repo/issues/12#issuecomment-234','source_url':'https://api.github.com/repos/owner/repo/issues/comments/234','source_kind':'public_api','http_status':200,'public_observation':True,'reply':{'reply_id':'234','author':'synthetic-user','content':'Synthetic public reply.','created_at':'2026-12-28T00:00:00Z','parent_title':'Synthetic issue','parent_url':'https://github.com/owner/repo/issues/12'}}
add(n.FETCH,gh,'OBSERVATION_READY')
add(n.FETCH,{**gh,'source_url':'https://api.github.com/repos/owner/repo/issues/12/comments'},'OBSERVATION_READY')
add(n.FETCH,{**gh,'source_url':'https://api.github.com/repos/owner/repo/issues/12/comments','http_status':None},'HOLD')
dev={'platform':'dev','reply_url':'https://dev.to/demo/comment/abc1','source_url':'https://dev.to/demo/comment/abc1','source_kind':'public_html','http_status':200,'public_observation':True,'reply':{'reply_id':'abc1','author':'demo','content':'Synthetic DEV reply.','created_at':None,'parent_title':'Synthetic discussion','parent_url':'https://dev.to/demo/synthetic-article-123'}}
add(n.FETCH,dev,'HOLD')
assert n.fetch(dev)['reply']['content']=='Synthetic DEV reply.'
add(n.FETCH,{**dev,'reply':{**dev['reply'],'created_at':'2026-12-28T00:00:00Z'}},'OBSERVATION_READY')
for patch in [
 {'public_observation':False},{'http_status':403},{'source_url':'https://api.github.com/repos/different/repo/issues/comments/234'},
 {'reply':{**gh['reply'],'reply_id':'999'}},{'reply':{**gh['reply'],'parent_url':'https://github.com/owner/repo/issues/99'}},
 {'reply':None},{'reply':{**gh['reply'],'created_at':None}},
 {'platform':'discord','reply_url':'https://discord.com/channels/1/2/3','source_url':'https://discord.com/channels/1/2/3','source_kind':'public_html','reply':None},
 ]:add(n.FETCH,{**gh,**patch},'HOLD')
add(n.FETCH,{**gh,'reply':{**gh['reply'],'created_at':'2026-02-30T00:00:00Z'}},ok=False)
add(n.FETCH,{**gh,'http_status':True},ok=False)
runner="import {run} from './src/cli/community_reply.mjs';let d=JSON.parse(process.argv[1]);try{process.stdout.write(JSON.stringify(run(d[0],d[1])))}catch{process.exit(1)}"
# CLI gates exercise exact pinned registration and native adapters, not only direct modules.
cli="--cli" in sys.argv
hashes={}
rust="--rust" in sys.argv
cpp="--cpp" in sys.argv
if cli:
 for cmd in ([sys.executable,"-B","nol.py"],["node","nol.mjs"]):
  p=subprocess.run(cmd+["list","--automation"],cwd=ROOT,capture_output=True,encoding="utf8",timeout=20);assert p.returncode==0,p.stdout
  assert set(n.IDS)<={x["id"] for x in json.loads(p.stdout)["nodes"]}
  for id in n.IDS:
   p=subprocess.run(cmd+["inspect",id],cwd=ROOT,capture_output=True,encoding="utf8",timeout=20);assert p.returncode==0 and json.loads(p.stdout)["id"]==id
for id,v,status,ok in cases:
 try:a=n.run(id,v)
 except ValueError:a=None
 p=subprocess.run(['node','--input-type=module','-e',runner,json.dumps([id,v],ensure_ascii=False)],cwd=ROOT,capture_output=True,encoding='utf8',timeout=20)
 assert (a is not None)==ok==(p.returncode==0),(id,v,a,p.stderr)
 if rust:
  binary=ROOT/"src/cli/native/bin"/("nol_automation_rust.exe" if sys.platform=="win32" else "nol_automation_rust")
  z=subprocess.run([str(binary),id],input=json.dumps(v,ensure_ascii=False),capture_output=True,encoding="utf8",timeout=20)
  assert (z.returncode==0)==ok,(id,v,z.stdout)
  if ok:
   rr=json.loads(z.stdout);assert rr["backend"]=="rust-native-automation" and rr["result"]["value"]==a and rr["extra_llm_calls"]==0,(id,a,rr)
   assert rr["result_sha256"]==hashlib.sha256(json.dumps(a,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
 if cpp:
  binary=ROOT/"src/cli/native/bin"/("nol_automation_cpp.exe" if sys.platform=="win32" else "nol_automation_cpp")
  z=subprocess.run([str(binary),id],input=json.dumps(v,ensure_ascii=False),capture_output=True,encoding="utf8",timeout=20)
  assert (z.returncode==0)==ok,(id,v,z.stdout)
  if ok:
   rr=json.loads(z.stdout);assert rr["backend"]=="cpp-automation" and rr["result"]["value"]==a and rr["extra_llm_calls"]==0,(id,a,rr)
   assert rr["result_sha256"]==hashlib.sha256(json.dumps(a,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
 if cli:
  commands=[([sys.executable,"-B","nol.py"],"python-automation",[]),(["node","nol.mjs"],"javascript-automation",[])]
  if rust:commands.append(([sys.executable,"-B","nol.py"],"rust-native-automation",["--backend","rust"]))
  if cpp:commands.append(([sys.executable,"-B","nol.py"],"cpp-automation",["--backend","cpp"]))
  for cmd,backend,flags in commands:
   z=subprocess.run(cmd+["run",id,"--input","-"]+flags,input=json.dumps(v,ensure_ascii=False),cwd=ROOT,capture_output=True,encoding="utf8",timeout=30)
   rr=json.loads(z.stdout);assert (z.returncode==0)==ok,(id,backend,v,rr)
   if ok:
    assert rr["backend"]==backend and rr["result"]["value"]==a and rr["extra_llm_calls"]==0,(id,backend,a,rr)
    assert rr["result_sha256"]==hashlib.sha256(json.dumps(a,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
 if ok:
  b=json.loads(p.stdout);assert a==b,(id,a,b);assert a['status']==status and a['publication_authorized'] is False and a['external_actions']==0 and a['extra_llm_calls']==0
  assert a['result_sha256']==hashlib.sha256(json.dumps({k:x for k,x in a.items() if k!='result_sha256'},sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
  hashes.setdefault(id,a['result_sha256'])
print(json.dumps({'status':'PASS','cases':len(cases),'python_js_cases':len(cases)*2,'rust_cases':len(cases) if rust else 0,'cpp_cases':len(cases) if cpp else 0,'total_language_cases':len(cases)*(2+int(rust)+int(cpp)),'managed_cli_cases':len(cases)*(2+int(rust)+int(cpp)) if cli else 0,'fixture_hashes':hashes,'external_actions':0,'extra_llm_calls':0}))
