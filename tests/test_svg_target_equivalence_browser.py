"""Read-only exact-snapshot native equivalence proof; raw SVG size gate remains unchanged."""
import argparse,sys,json,hashlib,math,collections,time,os,re,subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright
if not __debug__:raise RuntimeError('assertions required; optimized execution refused')
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--project',required=True,type=Path)
parser.add_argument('--expected-source-commit',required=True)
parser.add_argument('--out',required=True,type=Path)
args=parser.parse_args()
if not re.fullmatch(r'[0-9a-f]{40}',args.expected_source_commit):raise ValueError('full reviewed source SHA required')
ROOT=args.project.resolve(strict=True)
OUT=args.out.resolve()
OUT.mkdir(exist_ok=False,parents=True)
sys.path.insert(0,str(ROOT/'tools'))
import design_dynamic_replay as d
profile,snapshot=d.load_snapshot(ROOT)
if profile['source_commit']!=args.expected_source_commit:raise RuntimeError('reviewed source commit mismatch')
project_head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
profile_sha=hashlib.sha256(d.PROFILE.read_bytes()).hexdigest()
class EvidenceMismatch(ValueError):pass
def exact_members(actual,expected,label):
 actual=list(actual);expected=list(expected)
 if len(actual)!=len(set(actual)) or len(expected)!=len(set(expected)) or set(actual)!=set(expected):
  raise EvidenceMismatch('native identity mismatch:'+label)
def verify_target(q):
 if len(q['size'])!=2 or min(q['size'])<24 or not q['center_hit'] or not q['visible']:
  raise EvidenceMismatch('native target size/hit/visibility mismatch')
negative=[]
for label,fn in [
 ('missing',lambda:exact_members(['a'],['a','b'],'case')),
 ('duplicate',lambda:exact_members(['a','a'],['a'],'case')),
 ('unmatched',lambda:exact_members(['b'],['a'],'case')),
 ('undersized',lambda:verify_target({'size':[24,23.99],'center_hit':True,'visible':True})),
 ('obscured',lambda:verify_target({'size':[24,24],'center_hit':False,'visible':True})),
 ('hidden',lambda:verify_target({'size':[24,24],'center_hit':True,'visible':False}))
]:
 try:fn()
 except EvidenceMismatch:negative.append(label)
 else:raise RuntimeError('negative verification did not fail closed:'+label)

STATE="()=>window.demoV3.liveRunner.getState()"
def go(page,id):
 page.locator('#'+id).click(timeout=8000)
def open_details(details):
 if details.get_attribute('open') is None:details.locator('summary').click()
 assert details.get_attribute('open') is not None
def target_sizes(container):
 out=[]
 for control in container.locator('summary,select,button').all():
  if not control.is_visible():continue
  control.scroll_into_view_if_needed()
  q=control.evaluate("""e=>{const r=e.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2,h=document.elementFromPoint(x,y);return {tag:e.tagName,size:[r.width,r.height],center_hit:h===e||e.contains(h),visible:getComputedStyle(e).visibility==='visible',disabled:e.disabled===true}}""")
  verify_target(q)
  out.append(q)
 return out
def graph_geometry(page,sel):
 return page.evaluate("""sel=>{const list=[...document.querySelectorAll(sel)].filter(e=>e.getBoundingClientRect().width>0).map(e=>{const r=e.getBoundingClientRect();return {class:e.getAttribute('class'),x:r.left+r.width/2,y:r.top+r.height/2,w:r.width,h:r.height}});let overlap=0,closest=Infinity;for(let i=0;i<list.length;i++)for(let j=i+1;j<list.length;j++){const dist=Math.hypot(list[i].x-list[j].x,list[i].y-list[j].y);closest=Math.min(closest,dist);if(dist<24)overlap++}return {targets:list.length,below24:list.filter(q=>Math.min(q.w,q.h)<24).length,centers_less_than24_pairs:overlap,closest_center_px:Number.isFinite(closest)?closest:null}}""",sel)
def native_domain_inventory(page,picker):
 sizes=target_sizes(picker)
 options=picker.locator('select option').evaluate_all('(xs)=>xs.map(x=>x.value)')
 original=page.locator('#graph .domain').evaluate_all('(xs)=>xs.map(x=>x.dataset.domainId)')
 assert len(options)==38,(options,original)
 exact_members(options,original,'domain')
 return sizes,options
def edge_semantic(e):return (e['from'],e['to'],e.get('toPort') or 'in')
def node_uid_set(st):return {n['uid'] for n in st['nodes']}
def edge_id_set(st):return {e['id'] for e in st['edges']}
def setup_wire(page,mode):
 go(page,'btnResetWire')
 if mode=='fault':go(page,'btnInjectBug')
 elif mode=='repaired':go(page,'btnInjectBug');go(page,'btnResetWire')
 return page.evaluate(STATE)
def wire_panel(page):
 details=page.locator('.wire-access-actions');open_details(details);panel=details.locator('.wire-access-panel')
 return details,panel
def options(sel):return sel.locator('option').evaluate_all('(xs)=>xs.map(x=>x.value)')
def wire_inventory(page,st,panel):
 select=panel.locator('select')
 outs=page.locator('#wireSvg .wire-port.port-out').evaluate_all('(xs)=>xs.map(x=>x.dataset.uid)')
 ins=page.locator('#wireSvg .wire-port.port-in').evaluate_all('(xs)=>xs.map(x=>[x.dataset.uid,x.dataset.portName])')
 edge=page.locator('#wireSvg .wire-edge').evaluate_all('(xs)=>xs.map(x=>x.dataset.edgeId)')
 dels=page.locator('#wireSvg .wn-del').evaluate_all('(xs)=>xs.map(x=>x.parentElement.dataset.uid)')
 exact_members(options(select.nth(0)),outs,'output port');exact_members(outs,node_uid_set(st),'output state')
 exact_members([tuple(json.loads(v)) for v in options(select.nth(1))],[tuple(v) for v in ins],'input port')
 exact_members(options(select.nth(2)),edge,'detach');exact_members(edge,edge_id_set(st),'edge state')
 exact_members(options(select.nth(3)),dels,'remove');exact_members(dels,node_uid_set(st),'node state')
 return {'outputs':len(outs),'inputs':len(ins),'edges':len(edge),'removes':len(dels),'ports':ins}
def activate(button,kind):
 if kind=='pointer':button.click(timeout=8000)
 else:button.press('Space',timeout=8000)
rows=[];start=time.time()
with sync_playwright() as p:
 exe=Path(os.environ.get('NOL_CHROMIUM',p.chromium.executable_path))
 if not exe.is_file():
  exe=next((x for x in [Path(os.environ.get('ProgramFiles','C:/Program Files'))/'Google/Chrome/Application/chrome.exe',Path('/usr/bin/chromium'),Path('/usr/bin/google-chrome'),Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')] if x.is_file()),None)
 if exe is None:raise RuntimeError('reviewed browser unavailable')
 safe_env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','TEMP','TMP','TMPDIR','PATH','USERPROFILE','HOME','LOCALAPPDATA','APPDATA','LANG','LC_ALL'}}
 browser=p.chromium.launch(executable_path=str(exe),headless=True,env=safe_env,args=['--disable-background-networking','--disable-sync','--disable-extensions'])
 for width in [390,768,800,1280,1440]:
  ctx,page,blocked,errors,downloads,popups=d.configure_context(browser,snapshot,width,mobile=width==390)
  d.ready(page);page.wait_for_function("()=>window.demoState.animation_state==='settled'")
  picker=page.locator('.domain-access-actions');open_details(picker)
  dom_geometry=graph_geometry(page,'#graph .domain')
  sizes,ids=native_domain_inventory(page,picker)
  domain_routes=[]
  for id in ids:
   picker.locator('select').select_option(id)
   for act in ['pointer','keyboard']:
    activate(picker.locator('button'),act)
    assert page.locator('#graph').get_attribute('data-active-domain-id')==id and page.evaluate('window.demoState.count')>0,(width,id,act)
    domain_routes.append({'id':id,'kind':act})
  # Same-page equivalent inventories and pointer/keyboard path in theme states.
  themes=[]
  for theme in ['white','high']:
   go(page,'btnOverview');page.wait_for_function("()=>window.demoState.animation_state==='settled'")
   if theme=='white':page.locator('.nol-theme-toggle input').check()
   else:page.locator('.nol-theme-toggle input').uncheck();go(page,'btnContrast')
   open_details(picker);ds,di=native_domain_inventory(page,picker)
   picker.locator('select').select_option(di[-1]);activate(picker.locator('button'),'pointer');assert page.locator('#graph').get_attribute('data-active-domain-id')==di[-1]
   activate(picker.locator('button'),'keyboard');assert page.locator('#graph').get_attribute('data-active-domain-id')==di[-1]
   themes.append({'theme':theme,'inventory':len(di),'native_sizes':ds,'pointer_keyboard_route':'PASS'})
  # Revert high contrast to baseline before wiring acceptance.
  go(page,'btnContrast');go(page,'btnLiveWire');wire=[]
  for mode in ['pass','fault','repaired']:
   st=setup_wire(page,mode);details,panel=wire_panel(page);sz=target_sizes(details)
   inv=wire_inventory(page,st,panel);geo=graph_geometry(page,'#wireSvg .wire-port,#wireSvg .wn-del')
   baseline_sem={edge_semantic(e) for e in st['edges']}
   acts=[];rejects=[]
   # All existing edges, both native pointer and keyboard detach + reconnect.
   for edge_index,e in enumerate(st['edges']):
    for how in ['pointer','keyboard']:
     before=setup_wire(page,mode);details,panel=wire_panel(page)
     current=before['edges'][edge_index]
     sel=panel.locator('select');btn=panel.locator('button')
     sel.nth(2).select_option(current['id']);activate(btn.nth(1),how)
     after=page.evaluate(STATE);assert edge_id_set(after)==edge_id_set(before)-{current['id']},(width,mode,e,how,'detach')
     sel.nth(0).select_option(current['from'])
     inputs=[json.loads(v) for v in options(sel.nth(1))]
     target=next((v for v in inputs if v[0]==current['to'] and (v[1]==current.get('toPort') or current.get('toPort') is None)),None)
     assert target is not None,(mode,current,inputs)
     sel.nth(1).select_option(json.dumps(target,separators=(',',':')));activate(btn.nth(0),how)
     restored=page.evaluate(STATE);assert {edge_semantic(x) for x in restored['edges']}=={edge_semantic(x) for x in before['edges']},(width,mode,e,how,'connect',restored)
     acts.extend([{'action':'detach','edge':current['id'],'kind':how},{'action':'connect','from':current['from'],'to':target,'kind':how}])
   # Every node remove via both actual equivalent button modalities.
   for node_index,n in enumerate(st['nodes']):
    for how in ['pointer','keyboard']:
     before=setup_wire(page,mode);details,panel=wire_panel(page);sel=panel.locator('select');btn=panel.locator('button')
     uid=before['nodes'][node_index]['uid'];assert uid in node_uid_set(before),(mode,uid)
     sel.nth(3).select_option(uid);activate(btn.nth(2),how)
     after=page.evaluate(STATE);assert node_uid_set(after)==node_uid_set(before)-{uid} and edge_id_set(after)=={e['id'] for e in before['edges'] if e['from']!=uid and e['to']!=uid},(width,mode,uid,how)
     acts.append({'action':'remove','node':uid,'kind':how})
   # Rejected self-connect and already occupied exact port, no hidden mutation.
   before=setup_wire(page,mode);details,panel=wire_panel(page);sel=panel.locator('select');btn=panel.locator('button')
   ce=before['edges'][0];ports=[json.loads(v) for v in options(sel.nth(1))]
   t=next(v for v in ports if v[0]==ce['to'] and (ce.get('toPort') is None or v[1]==ce['toPort']))
   for kind,fu in [('self',t[0]),('occupied',ce['from'])]:
    sel.nth(0).select_option(fu);sel.nth(1).select_option(json.dumps(t,separators=(',',':')));activate(btn.nth(0),'pointer')
    assert edge_id_set(page.evaluate(STATE))==edge_id_set(before),(width,mode,kind)
    rejects.append(kind)
   wire.append({'mode':mode,'inventory':inv,'raw_geometry':geo,'native_sizes':sz,'actual_actions':acts,'negative_cases':rejects})
  assert not blocked and not errors and not downloads and not popups,(blocked,errors)
  rows.append({'width':width,'domain_geometry':dom_geometry,'domain_native_sizes':sizes,'domain_routes':domain_routes,'themes':themes,'wire':wire,'external_attempts':len(blocked),'page_errors':len(errors)})
  (OUT/'partial.json').write_text(json.dumps(rows,indent=2),encoding='utf8')
  print('width',width,'domain routes',len(domain_routes),'wire actions',sum(len(w['actual_actions']) for w in wire),flush=True)
  ctx.close()
 browser.close()
out={'schema':'nol.svg-target-equivalent-evidence.v1','status':'PASS_SCOPED','source_commit':profile['source_commit'],'project_head':project_head,'profile_sha256':profile_sha,'negative_matcher_tests':negative,'authority':'WCAG 2.2 SC 2.5.8 Equivalent, https://www.w3.org/TR/WCAG22/#target-size-minimum','scope':'Exact offline reviewed snapshot; five emulated widths; native same-page control actual button pointer/keyboard activation; original small SVG target warning remains; not whole-product or physical-device certification.','runtime_llm_calls':0,'elapsed_s':round(time.time()-start,3),'rows':rows}
(OUT/'target-equivalence.json').write_text(json.dumps(out,indent=2),encoding='utf8')
print(json.dumps({k:v for k,v in out.items() if k!='rows'}),flush=True)
