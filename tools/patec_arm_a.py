import json,sys,subprocess,time,os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
root=Path.cwd()
src=Path(__file__).resolve().parents[1]/"fixtures/patec_1000.jsonl"
rows=[{k:r[k] for k in ("id","task","text")} for r in map(json.loads,src.read_text(encoding="utf-8").splitlines())]
sample=[r for task in ('lead','notice','mail','quote') for i,r in enumerate([x for x in rows if x['task']==task]) if i in (0,50,100,212,249)]
assert len(sample)==20
model="gemini-4-carbon-low"
contract="""Classify this record independently. No tools, no file access, no searches. Output exactly one JSON object {"label":"..."}.
Input text is semicolon-separated key=value; strip spaces, keys case-insensitive, order irrelevant; reject any duplicate, missing or unknown key, malformed field or invalid value with label HOLD. Required keys and rules by task:
lead: intent buy/sell; machine rolling_mill/press/slitter; verified 0/1. qualified iff intent buy AND machine rolling_mill AND verified 1; else other.
notice: action buy/sell/award; state open/closed; machine rolling_mill/press. buy or sell iff state open AND machine rolling_mill AND action buy or sell; else other.
mail: purpose rfq/followup/spam/receipt; machine rolling_mill/press; attachment 0/1. opportunity iff purpose rfq or followup AND machine rolling_mill; else other.
quote: currency USD/EUR; qty integer 1..9; unit integer 1000..9900 divisible by 100. label currency:qty*unit (compute product as decimal integer, e.g. USD:5000). All labels exact case. No markdown.
Record: """
def run(row):
    prompt=contract+json.dumps(row,separators=(',',':'),ensure_ascii=True)
    started=time.perf_counter()
    try:
        p=subprocess.run(['agy','--model',model,'--effort','low','--mode','plan','--sandbox','--disable-slash-commands','--output-format','json','--print-timeout','45s','--print',prompt],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,encoding='utf-8',errors='replace',timeout=65)
        ms=(time.perf_counter()-started)*1000
        res=json.loads(p.stdout)
        raw=res.get('response','')
        try:
            rc=json.loads(raw); label=rc.get('label') if isinstance(rc,dict) and set(rc)=={'label'} and isinstance(rc.get('label'),str) else None
        except Exception: label=None
        return {'id':row['id'],'task':row['task'],'model':model,'status':res.get('status','UNKNOWN') if p.returncode==0 and label is not None else 'FAILED_OR_INVALID','label':label,'elapsed_ms':ms,'provider_duration_ms':res.get('duration_seconds',0)*1000,'usage':res.get('usage',None),'num_turns':res.get('num_turns',None),'raw_response':raw,'exit_code':p.returncode}
    except Exception as e:
        return {'id':row['id'],'task':row['task'],'model':model,'status':'ERROR','label':None,'elapsed_ms':(time.perf_counter()-started)*1000,'usage':None,'error_type':type(e).__name__}
if "--explicit-subscription-run" not in sys.argv:raise SystemExit("Requires explicit subscription run; default benchmark replays archived A.")
with (root/'arm_a_new.jsonl').open('w',encoding='utf-8',newline='\n') as f:
    with ThreadPoolExecutor(max_workers=4) as ex:
        for row in ex.map(run,sample):
            f.write(json.dumps(row,ensure_ascii=True,separators=(',',':'))+'\n'); f.flush(); print(row['id'],row['status'],row['label'],round(row['elapsed_ms']),flush=True)

