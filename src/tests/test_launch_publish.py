"""Independent Python and JS tests of supplied receipt planners, synthetic only."""
import copy, json, subprocess, sys
from pathlib import Path
root=Path(__file__).resolve().parents[2];sys.path.insert(0,str(root/'src/cli'))
import launch_publish as p
def hash_source(d):
    d['source_sha256']=p.sha({k:v for k,v in d.items() if k in ('repo','tag','commit','title','body','discussion','assets')})
    return d
r=hash_source(dict(repo='test-owner/synthetic',tag='v1.0.0',commit='a'*40,title='Draft launch',body='Fixture release description',discussion='Discussion draft',assets=[dict(name='artifact.zip',sha256='b'*64,size_bytes=100)],source_approved=True,observed=[]))
def receive(d,target,status=200,anonymous=True,attempts=1,rate_limited=False,retry_after_seconds=None):
    t=next(x for x in p.release(d)['items'] if x['target']==target)
    x=dict(target=target,url=t['expected_url']+('1' if target=='discussion' else ''),http_status=status,anonymous=anonymous,observed_sha256=t['expected_sha256'],observed_size_bytes=t['expected_size_bytes'],observed_commit=d['commit'] if target=='release' else None,attempts=attempts,rate_limited=rate_limited,retry_after_seconds=retry_after_seconds)
    x['receipt_sha256']=p.sha(x);d['observed'].append(x);return d
def pack_source(d):
    d['source_sha256']=p.sha({k:v for k,v in d.items() if k in ('channel','title','body','links','images','author')});return d
q=dict(as_of='2026-12-28',previous_content_sha256=[],drafts=[pack_source(dict(channel=c,title='' if c=='x' else 'Draft '+c,body='Synthetic '+c,links=[],images=[],author='human',source_approved=True,rules=dict(checked_on='2026-12-28',rules_sha256='c'*64,source_url='https://'+p.RULE_HOSTS[c][0]+'/rules',promotion_allowed=True,author_allowed=True,source_verified=True))) for c in p.CHANNELS])
cases=[]
def add(name,node,d,expected=None):
    cases.append((name,node,copy.deepcopy(d),expected))
add('release_no_readback',p.RELEASE,r,'HOLD')
d=copy.deepcopy(r)
for target in ('release','asset:artifact.zip','discussion'):receive(d,target)
add('all_matches',p.RELEASE,d,'SUPPLIED_READBACK_MATCH')
d['observed'][0]['receipt_sha256']='e'*64;add('bad_receipt',p.RELEASE,d,'HOLD')
add('not_anonymous',p.RELEASE,receive(copy.deepcopy(r),'release',anonymous=False),'HOLD')
add('403_permission',p.RELEASE,receive(copy.deepcopy(r),'release',status=403),'HOLD')
add('403_rate_limit',p.RELEASE,receive(copy.deepcopy(r),'release',status=403,rate_limited=True,retry_after_seconds=30),'MANUAL_RETRY_REVIEW')
add('403_exhausted',p.RELEASE,receive(copy.deepcopy(r),'release',status=403,attempts=2,rate_limited=True,retry_after_seconds=30),'HOLD')
add('404',p.RELEASE,receive(copy.deepcopy(r),'release',status=404),'HOLD')
d=receive(copy.deepcopy(r),'release');d['observed'][0]['observed_commit']='c'*40;d['observed'][0]['receipt_sha256']=p.sha({k:v for k,v in d['observed'][0].items() if k!='receipt_sha256'});add('wrong_commit',p.RELEASE,d,'HOLD')
d=copy.deepcopy(r);d['source_approved']=False;add('source_unapproved',p.RELEASE,d,'HOLD')
d=copy.deepcopy(r);d['assets'].append(copy.deepcopy(d['assets'][0]));add('duplicate_asset',p.RELEASE,d,'INVALID')
add('seven_reviews',p.PACK,q,'REVIEW_ONLY')
d=copy.deepcopy(q);d['drafts'][0]['rules']['checked_on']='2026-12-10';add('stale_rules',p.PACK,d,'HOLD')
d=copy.deepcopy(q);d['drafts'][0]['rules']['promotion_allowed']=False;add('blocked_rules',p.PACK,d,'HOLD')
d=copy.deepcopy(q);d['drafts'][0]['rules']['source_url']='https://example.org/rules';add('unexpected_rule_host',p.PACK,d,'HOLD')
d=copy.deepcopy(q);d['drafts'][0]['rules']['source_verified']=False;add('unverified_rule_source',p.PACK,d,'HOLD')
d=copy.deepcopy(q);d['drafts'][0]['body']='unapproved changes';add('source_mismatch',p.PACK,d,'HOLD')
d=copy.deepcopy(q);d['drafts'][0]['body']='Unlisted https://example.org/page';pack_source(d['drafts'][0]);add('undeclared_link',p.PACK,d,'HOLD')
d=copy.deepcopy(q);d['drafts'][0]['body']='Read https://example.org/page\u0085next';d['drafts'][0]['links']=['https://example.org/page'];pack_source(d['drafts'][0]);add('unicode_whitespace_url',p.PACK,d,'HOLD')
d=copy.deepcopy(q);d['drafts'][0]['body']='Read https://example.org/page\ufeffnext';d['drafts'][0]['links']=['https://example.org/page'];pack_source(d['drafts'][0]);add('unicode_bom_url',p.PACK,d,'HOLD')
d=copy.deepcopy(q);d['drafts'][0]['body']='📦 한글';pack_source(d['drafts'][0]);add('unicode',p.PACK,d,'REVIEW_ONLY')
d=copy.deepcopy(q);d['drafts'][0]['images']=[dict(name='test.png',sha256='d'*64,size_bytes=3000001)];pack_source(d['drafts'][0]);add('image_limit',p.PACK,d,'HOLD')
d=copy.deepcopy(q);d['previous_content_sha256']=[p.pack(q)['channels'][0]['content_sha256']];add('duplicate_history',p.PACK,d,'HOLD')
d=copy.deepcopy(q);d['drafts'][0]['links']=['https://example.org/test','https://example.org/test/'];pack_source(d['drafts'][0]);add('duplicate_link',p.PACK,d,'HOLD')
d=copy.deepcopy(q);d['drafts']=[];add('missing_draft',p.PACK,d,'HOLD')
d=copy.deepcopy(q);d['drafts'][0]['channel']='show_hn';add('not_launch_channel',p.PACK,d,'INVALID')
d=copy.deepcopy(q);d['drafts'][5]['author']='ai_generated';pack_source(d['drafts'][5]);add('dev_human_only',p.PACK,d,None)
d=copy.deepcopy(q);d['drafts'][3]['body']='a'*141;pack_source(d['drafts'][3]);add('x_text_limit',p.PACK,d,None)
# Each subprocess calls actual independent implementation, not Python wrappers.
js="""import {run} from './src/cli/launch_publish.mjs';let b='';for await(const c of process.stdin)b+=c;try {let x=JSON.parse(b);console.log(JSON.stringify(run(x.node,x.data)))}catch(e){process.exitCode=2}"""
rows=[]
for name,node,d,expected in cases:
    try: a=p.run(node,d)
    except ValueError:a=None
    cp=subprocess.run(['node','--input-type=module','-e',js],cwd=root,input=json.dumps({'node':node,'data':d}),text=True,capture_output=True)
    b=json.loads(cp.stdout) if cp.returncode==0 else None
    assert a==b,(name,a,b,cp.stderr)
    if expected=='INVALID':assert a is None
    elif expected:
        assert a is not None
        assert (a['items'] if node==p.RELEASE else a['channels'])[0]['status']==expected,name
    if a:
        assert a['publication_authorized'] is False and a['external_calls']==0 and a['runtime_llm_calls']==0
        assert p.sha({k:v for k,v in a.items() if k!='result_sha256'})==a['result_sha256']
        if name=='dev_human_only':assert a['channels'][5]['status']=='HOLD'
        if name=='x_text_limit':assert a['channels'][3]['status']=='HOLD'
    rows.append({'name':name,'sha256':None if a is None else a['result_sha256'],'state':'rejected' if a is None else 'matching'})
print(json.dumps({'scenarios':len(rows),'checks':len(rows)*2,'matched':len(rows),'cases':rows},indent=2))
