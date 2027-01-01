"""Cross-runtime differential: real NOL Python CLI vs independent JS module.
All fixture data synthetic; no customer/calendar/network actions.
"""
import copy,json,subprocess,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parent
JS="import{run}from'./src/cli/automation_calendar_lead.mjs';import fs from 'node:fs';import {pyHash} from './src/cli/automation_js_canonical.mjs';try{const result=run(process.argv[1],JSON.parse(fs.readFileSync(0,'utf8')));console.log(JSON.stringify({result,sha:pyHash(result)}))}catch(e){console.log(JSON.stringify({error:true}));process.exitCode=1}"
COUNT_JS=0

def compare(n,d):
    global COUNT_JS
    payload=json.dumps(d,ensure_ascii=False,separators=(',',':'))
    p=subprocess.run([sys.executable,'nol.py','run',n,'--input',payload],cwd=ROOT,capture_output=True,encoding="utf-8",timeout=15)
    j=subprocess.run(['node','--input-type=module','-e',JS,n],input=payload,cwd=ROOT,capture_output=True,encoding="utf-8",timeout=15)
    assert (p.returncode==0)==(j.returncode==0),(n,p.stdout,j.stdout)
    if p.returncode==0:
        expected=json.loads(p.stdout);got=json.loads(j.stdout);assert got['result']==expected['result']['value'] and got['sha']==expected['result_sha256'],(n,expected,got)
    else:assert json.loads(j.stdout).get('error') is True
    COUNT_JS+=1

# Preserve the reference fixture assertions exactly, and compare each actual run.
src=(ROOT/'test-automation-calendar-lead.py').read_text(encoding="utf-8");src=src.replace('    COUNT+=1\n    return j','    if args[0]=="run": compare(args[1],json.loads(args[3]))\n    COUNT+=1\n    return j');exec(compile(src,'reference-calendar-lead-fixtures.py','exec'),globals())
C='calendar.event_check.v1';L='patec.lead_filter.v1'
for date,start,end,prep in [('microseconds','2026-12-28T10:30:00.000001+09:00','2026-12-28T10:30:00.000003+09:00',0),('fraction','2026-02-28T23:59:59.1-03:30','2026-03-01T00:00:00.01-03:30',1),('epoch-negative','1969-12-31T23:59:59.999999Z','1970-01-01T00:00:00.000001Z',1),('year-one','0001-01-01T00:00:00Z','0001-01-01T00:00:01Z',0),('UTC-overflow','0001-01-01T00:00:00+00:01','0001-01-02T00:00:00+00:01',0),('prep-overflow','0001-01-01T00:00:00Z','0001-01-01T00:00:01Z',1)]:
    compare(C,{'candidate':{'title':'Straße\u0085Ａ','start':start,'end':end},'existing':[{'title':'STRASSE A','start':start,'end':end}], 'prep_minutes':prep})
for u in ['https://EXAMPLE.invalid:000443/a/../b/?%75tm_source=x&Q=A#frag','http://[::1]:80/path/?a=1&b=2','https://[2001:db8::1]:443/x','https://[fe80::1%25Zone]:443/x','https://example.invalid:/x','https://example.invalid:65536/x','https://example.invalid:abc/x','https://example.invalid/a\u0085b','https://example.invalid/?%55TM_x=1&k=%E9','https://例子.invalid/X','https://example.invalid/#fragment','https://a@b.invalid/x','https://example.invalid/a//','https://[v1.token]/x','https://example.invalid/a?x=A&&y=B&','https://example.invalid/a?utm_x=1','https://example.invalid/a?UTM+foo=1','https://example.invalid/a?%FF=1']:
    compare(L,{'candidates':[{'company':'Straße GmbH','url':u,'title':'ＮＥＷ','spec':''},{'company':'STRASSE','url':'https://second.invalid','title':'second','spec':''}], 'seen_urls':[],'seen_companies':[],'mute_keywords':['new']})
print(json.dumps({'status':'PASS','js_python_differential_cases':COUNT_JS,'extra_llm_calls':0,'synthetic_only':True},indent=2))
