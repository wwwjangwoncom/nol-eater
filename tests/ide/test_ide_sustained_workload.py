"""Sustained real IDE interactions in an isolated synthetic workspace.
Run from exact checkout: python -B tests/ide/test_ide_sustained_workload.py --out <private-new-directory>
No account data, no remote sync, no VS Code comparison or physical-device inference.
"""
import argparse,hashlib,json,math,os,pathlib,queue,re,statistics,subprocess,sys,tempfile,threading,time
from urllib.parse import urlsplit
import psutil
from playwright.sync_api import sync_playwright,expect
ROOT=pathlib.Path(__file__).resolve().parents[2]
MOD="Meta" if sys.platform=="darwin" else "Control"
DOC_END="Meta+ArrowDown" if sys.platform=="darwin" else "Control+End"
def sha(x):return hashlib.sha256(x).hexdigest()
def percentile(v,p):return sorted(v)[min(len(v)-1,max(0,math.ceil(p*len(v))-1))] if v else None
def stats(v):return {'n':len(v),'p50_ms':round(statistics.median(v),3),'p95_ms':round(percentile(v,.95),3),'p99_ms':round(percentile(v,.99),3),'max_ms':round(max(v),3)} if v else {'n':0}
def mem(proc):
 parent=psutil.Process(os.getpid())
 try:host=set([proc.pid]+[p.pid for p in psutil.Process(proc.pid).children(recursive=True)])
 except psutil.Error:host=set()
 rows={'server_rss_bytes':0,'browser_driver_rss_bytes':0,'server_private_or_pss_bytes':0,'browser_driver_private_or_pss_bytes':0,'server_processes':0,'browser_driver_processes':0,'memory_note':'RSS sums count shared mappings more than once; private/pss is OS-provided where available'}
 for p in parent.children(recursive=True):
  try:
   k='server' if p.pid in host else 'browser_driver'
   mi=p.memory_info();rows[k+'_rss_bytes']+=mi.rss;rows[k+'_processes']+=1
   priv=getattr(mi,'private',None)
   if priv is None:
    try:priv=getattr(p.memory_full_info(),'pss',None)
    except psutil.Error:pass
   if priv is not None:rows[k+'_private_or_pss_bytes']+=priv
  except psutil.Error:pass
 return rows
def terminate_owned(proc):
 try:children=psutil.Process(proc.pid).children(recursive=True)
 except psutil.Error:children=[]
 for p in reversed(children):
  try:p.terminate()
  except psutil.Error:pass
 _,alive=psutil.wait_procs(children,timeout=3)
 for p in alive:
  try:p.kill()
  except psutil.Error:pass
 _,alive=psutil.wait_procs(alive,timeout=3)
 if proc.poll() is None:proc.terminate()
 try:proc.wait(timeout=5)
 except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
 assert not alive,'Owned launcher child did not terminate'
def git(root,*args):
 subprocess.run(['git','-c','user.name=NOL synthetic fixture','-c','user.email=synthetic@example.invalid','-C',str(root),*args],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
def page_metric(page):
 return page.evaluate("""() => ({viewport:innerWidth,document:document.documentElement.scrollWidth,active:document.activeElement?.tagName,theme:document.documentElement.dataset.theme,targets:[...document.querySelectorAll('button:not([disabled]),input:not([disabled]),select:not([disabled])')].filter(e=>{const r=e.getBoundingClientRect();return r.width&&r.height&&r.right>0&&r.left<innerWidth&&r.bottom>0&&r.top<innerHeight}).filter(e=>{const r=e.getBoundingClientRect();return r.width<24||r.height<24}).map(e=>e.id||e.tagName)})""")
def browser_args():
 opts={'headless':True,'args':['--disable-background-networking','--disable-sync','--disable-extensions']}
 chrome=os.environ.get('NOL_CHROMIUM',r'C:\Program Files\Google\Chrome\Application\chrome.exe')
 if pathlib.Path(chrome).is_file():opts['executable_path']=chrome
 return opts
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',required=True,type=pathlib.Path);ap.add_argument('--cycles',type=int,default=100);ap.add_argument('--root',type=pathlib.Path,default=ROOT);a=ap.parse_args()
 if not 1<=a.cycles<=100:raise ValueError('cycles between 1 and 100')
 root=a.root.resolve();out=a.out.resolve();out.mkdir(parents=True,exist_ok=False)
 result={'scope':'actual headless Chrome 1280x900 synthetic editor workflow; no matched VS Code baseline; no physical mobile or universal 60fps claim','commit':subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip(),'assets':{},'actions':[],'checkpoints':[],'errors':[],'external':0}
 for path in subprocess.check_output(['git','-C',str(root),'ls-files','src/ide'],text=True).splitlines():
  src=(root/path).read_bytes();git_bytes=subprocess.check_output(['git','-C',str(root),'show','HEAD:'+path]);assert src==git_bytes, 'Candidate source differs: '+path;result['assets'][path]=sha(src)
 result['source_sha256']=sha(json.dumps(result['assets'],sort_keys=True,separators=(',',':')).encode())
 result['probe_sha256']=sha(pathlib.Path(__file__).read_bytes())
 with tempfile.TemporaryDirectory(prefix='nol-editor-workload-') as td:
  ws=pathlib.Path(td).resolve()/'synthetic-workspace';ws.mkdir()
  files=[f'file_{i:02d}.py' for i in range(20)]
  for i,path in enumerate(files):(ws/path).write_bytes((f'value = {i}\n'+''.join(f'# fixture {j}\n' for j in range(100))).encode())
  large='large.txt';(ws/large).write_bytes(('LARGE_START\n'+''.join(f'{i:04d} synthetic sample payload row 0123456789\n' for i in range(4000))+'LARGE_END\n').encode())
  result['large_file_bytes']=(ws/large).stat().st_size
  git(ws,'init','-q');git(ws,'add','.');git(ws,'commit','-qm','synthetic')
  q=queue.Queue();secret='';err=(pathlib.Path(td)/'server.err').open('wb')
  launch_start=time.perf_counter()
  proc=subprocess.Popen([sys.executable,'-B',str(root/'nol.py'),'ide','--workspace',str(ws),'--port','0','--no-browser'],stdout=subprocess.PIPE,stderr=err,encoding='utf8',text=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
  def reader():
   for ln in proc.stdout:
    try:
     d=json.loads(ln)
     if isinstance(d,dict) and 'launch_url' in d:q.put(d)
    except ValueError:pass
  threading.Thread(target=reader,daemon=True).start()
  try:
   info=q.get(timeout=20);base=info['url'];secret=info['token'];result['server_ready_ms']=round((time.perf_counter()-launch_start)*1000,3)
   with sync_playwright() as pw:
    browser= pw.chromium.launch(**browser_args())
    try:
     result['browser_version']=browser.version
     ctx=browser.new_context(viewport={'width':1280,'height':900},color_scheme='dark',service_workers='block')
     def route(r):
      u=urlsplit(r.request.url);v=urlsplit(base)
      if(u.scheme,u.netloc)==(v.scheme,v.netloc):r.continue_()
      else:result['external']+=1;r.abort()
     ctx.route('**/*',route);ctx.route_web_socket('**/*',lambda r:r.close(code=1008,reason='blocked'))
     page=ctx.new_page();page.on('pageerror',lambda e:result['errors'].append('pageerror'))
     begin=time.perf_counter();page.goto(info['launch_url']);page.locator('#open-workspace').click(timeout=15000)
     def open_file(p):
      page.locator('#file-tree button[data-path="'+p+'"]').click(timeout=15000);expect(page.locator('#active-file')).to_contain_text(p)
     open_file(files[0]);ed=page.locator('[data-testid=editor-content]');expect(ed).to_contain_text('value = 0')
     result['page_to_first_editor_ms']=round((time.perf_counter()-begin)*1000,3)
     result['launch_to_first_editor_ms']=round((time.perf_counter()-launch_start)*1000,3)
     assert secret not in page.locator('body').inner_text() and not page.evaluate('location.hash')
     # Open the actual 20 file tabs, then the bounded large file; these are setup, not counted 1000.
     setup=time.perf_counter()
     for p in files[1:]:open_file(p)
     expect(page.locator('#editor-tabs button[data-path]')).to_have_count(20)
     large_t=time.perf_counter();open_file(large);expect(ed).to_contain_text('LARGE_START');page.keyboard.press(DOC_END);expect(ed).to_contain_text('LARGE_END')
     result['large_file_open_to_end_ms']=round((time.perf_counter()-large_t)*1000,3)
     page.locator('#close-tab').click();expect(page.locator('#editor-tabs button[data-path]')).to_have_count(20)
     result['setup_20_tabs_ms']=round((time.perf_counter()-setup)*1000,3)
     cdp=ctx.new_cdp_session(page);cdp.send('Performance.enable')
     def heap(collected=False):
      if collected:cdp.send('HeapProfiler.collectGarbage')
      d={x['name']:x['value'] for x in cdp.send('Performance.getMetrics')['metrics']}
      return {k:d.get(k) for k in ('JSHeapUsedSize','JSHeapTotalSize','Nodes','Documents','JSEventListeners')}
     result['before']=mem(proc);result['before_dom_nodes']=page.evaluate('()=>document.getElementsByTagName("*").length');result['before_heap_raw']=heap();result['before_heap_gc']=heap(True)
     idle=page.evaluate("""()=>new Promise(resolve=>{const times=[];const f=t=>{times.push(t);if(times.length>=40)resolve(times.slice(1).map((v,i)=>v-times[i]));else requestAnimationFrame(f)};requestAnimationFrame(f)})""")
     result['idle_frame_ms']=stats(idle);idle_median=statistics.median(idle)
     page.evaluate("""()=>{window.__benchRAF=[];window.__benchEntries={longtask:[],event:[]};window.__benchActive=true;const g=window.__benchGeneration=(window.__benchGeneration||0)+1;const record=(entries,kind)=>{if(g!==window.__benchGeneration||!window.__benchActive)return;for(const e of entries)window.__benchEntries[kind].push({name:e.name,duration:e.duration,start:e.startTime,processingStart:e.processingStart,processingEnd:e.processingEnd,interactionId:e.interactionId})};window.__benchObservers=[];for(const kind of ["longtask","event"]){if(PerformanceObserver.supportedEntryTypes.includes(kind)){const o=new PerformanceObserver(list=>record(list.getEntries(),kind));o.observe(kind==="event"?{type:kind,durationThreshold:16}:{type:kind});window.__benchObservers.push([kind,o]);}}window.__benchFlush=()=>{for(const [kind,o] of window.__benchObservers){record(o.takeRecords(),kind);o.disconnect()}return window.__benchEntries};const f=t=>{if(g!==window.__benchGeneration||!window.__benchActive)return;window.__benchRAF.push(t);requestAnimationFrame(f)};requestAnimationFrame(f)}""")
     actions=result['actions'];frame_cursor=0;checkpoint_time=time.perf_counter()
     def action(name,fn):
      t=time.perf_counter();fn();actions.append({'kind':name,'elapsed_ms':round((time.perf_counter()-t)*1000,3)})
     def select_tab(p):
      page.locator('#editor-tabs button[data-path="'+p+'"]').click();expect(page.locator('#active-file')).to_contain_text(p)
     def actual_edit(mark):
      ed.click();page.keyboard.press(DOC_END);page.keyboard.press('Enter');page.keyboard.type(mark);expect(page.locator('#active-file')).to_contain_text('unsaved')
     def save(p,mark):
      ed.focus();page.keyboard.press(MOD+'+s');expect(page.locator('#active-file')).not_to_contain_text('unsaved');assert mark in (ws/p).read_text('utf8')
     def quick_search(p):
      ed.focus();page.keyboard.press(MOD+'+p');page.locator('#palette-query').fill(p);page.locator('#palette-results button[data-path="'+p+'"]').click(timeout=15000);expect(page.locator('#active-file')).to_contain_text(p)
     def find():
      page.locator('#find-toggle').click();page.locator('#find-query').fill('value');page.locator('#find-next').click();page.locator('#find-toggle').click();assert page.evaluate('()=>String(getSelection())')=='value', 'Actual find selection missing'
     for i in range(a.cycles):
      p=files[(i*3)%20];other=files[(i*3+7)%20];mark=f'#workload-{i:03d}'
      action('tab_switch',lambda:select_tab(p))
      action('typing',lambda:actual_edit(mark))
      action('undo',lambda:(page.locator('#undo').click(),expect(page.locator('#active-file')).not_to_contain_text('unsaved')))
      action('redo',lambda:(page.locator('#redo').click(),expect(page.locator('#active-file')).to_contain_text('unsaved')))
      action('save',lambda:save(p,mark))
      action('indexed_search_open',lambda:quick_search(other))
      theme_before=page.locator('html').get_attribute('data-theme')
      action('theme_toggle',lambda:page.locator('#theme-toggle').click());assert page.locator('html').get_attribute('data-theme')!=theme_before
      action('sidebar_size',lambda:page.locator('#sidebar-size').select_option(['small','medium','large'][i%3]))
      action('terminal_size',lambda:page.locator('#terminal-size').select_option(['large','small','medium'][i%3]))
      action('find_next',find)
      if (i+1)%10==0 or i+1==a.cycles:
       page.evaluate('()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
       perf_entries=page.evaluate('()=>window.__benchFlush()')
       times=page.evaluate('()=>window.__benchRAF.slice()')
       intervals=[round(v-u,4) for u,v in zip(times[frame_cursor:],times[frame_cursor+1:]) if v>u];frame_cursor=max(0,len(times)-1)
       metrics=page_metric(page);assert metrics['document']<=metrics['viewport']+1;assert not metrics['targets'],metrics
       # Strict focus evidence by opening then closing palette via keyboard; not counted as workload action.
       page.keyboard.press(MOD+'+k');expect(page.locator('#palette')).to_be_visible();focus=page.evaluate("()=>{const e=document.activeElement,s=getComputedStyle(e);return {tag:e.tagName,visible:e.matches(':focus-visible'),outline:s.outlineStyle,width:parseFloat(s.outlineWidth)}}");assert focus['tag']!='BODY' and focus['outline']!='none' and focus['width']>0,focus;page.keyboard.press('Escape')
       m={'operations':len(actions),'wall_ms':round((time.perf_counter()-checkpoint_time)*1000,3),'intervals_ms':intervals,'frame':stats(intervals),'longtask_entries':perf_entries['longtask'],'event_timing_entries':perf_entries['event'],'long_frames_gt50ms':sum(d>50 for d in intervals),'estimated_missed_16_667ms_slots':sum(max(0,round(d/16.667)-1) for d in intervals),'estimated_missed_idle_cadence_slots':sum(max(0,round(d/idle_median)-1) for d in intervals),'memory':mem(proc),'heap_raw':heap(),'dom_nodes':page.evaluate('()=>document.getElementsByTagName("*").length'),'metric':metrics,'keyboard_focus':focus}
       # Exclude forced-GC instrumentation from timed workload frame samples.
       page.evaluate('()=>{window.__benchActive=false;window.__benchGeneration=(window.__benchGeneration||0)+1}')
       m['heap_post_gc']=heap(True)
       page.evaluate("""()=>{window.__benchRAF=[];window.__benchEntries={longtask:[],event:[]};window.__benchActive=true;const g=window.__benchGeneration=(window.__benchGeneration||0)+1;const record=(entries,kind)=>{if(g!==window.__benchGeneration||!window.__benchActive)return;for(const e of entries)window.__benchEntries[kind].push({name:e.name,duration:e.duration,start:e.startTime,processingStart:e.processingStart,processingEnd:e.processingEnd,interactionId:e.interactionId})};window.__benchObservers=[];for(const kind of ["longtask","event"]){if(PerformanceObserver.supportedEntryTypes.includes(kind)){const o=new PerformanceObserver(list=>record(list.getEntries(),kind));o.observe(kind==="event"?{type:kind,durationThreshold:16}:{type:kind});window.__benchObservers.push([kind,o]);}}window.__benchFlush=()=>{for(const [kind,o] of window.__benchObservers){record(o.takeRecords(),kind);o.disconnect()}return window.__benchEntries};const f=t=>{if(g!==window.__benchGeneration||!window.__benchActive)return;window.__benchRAF.push(t);requestAnimationFrame(f)};requestAnimationFrame(f)}""")
       frame_cursor=0
       result['checkpoints'].append(m);print(json.dumps({'checkpoint':len(actions),'frame':m['frame'],'rss':m['memory'],'errors':len(result['errors'])}),flush=True)
     page.evaluate('()=>{window.__benchActive=false;window.__benchGeneration=(window.__benchGeneration||0)+1}')
     result['after']=mem(proc);result['after_dom_nodes']=page.evaluate('()=>document.getElementsByTagName("*").length');result['operations_completed']=len(actions)
     assert len(actions)==a.cycles*10 and not result['errors'] and result['external']==0
     result['per_action']={k:stats([x['elapsed_ms'] for x in actions if x['kind']==k]) for k in sorted({x['kind'] for x in actions})}
     all_intervals=[v for c in result['checkpoints'] for v in c['intervals_ms']];result['all_frame']=stats(all_intervals);result['longtask_count']=sum(len(c['longtask_entries']) for c in result['checkpoints']);result['event_timing']=stats([x['duration'] for c in result['checkpoints'] for x in c['event_timing_entries']]);result['event_timing_note']='Chrome PerformanceEventTiming duration is paint-related and quantized; observer threshold16ms, not all inputs nor a site INP claim';result['long_frames_gt50ms']=sum(v>50 for v in all_intervals)
     result['estimated_missed_16_667ms_slots']=sum(max(0,round(d/16.667)-1) for d in all_intervals)
     result['status']='PASS';page.screenshot(path=str(out/'final-1280.png'),full_page=True);result['final_screenshot_sha256']=sha((out/'final-1280.png').read_bytes());ctx.close()
    finally:browser.close()
  except BaseException as e:
   result['status']='FAIL';result['failure']=type(e).__name__+': '+str(e).replace(secret,'[redacted]')[:400] if secret else type(e).__name__
   raise
  finally:
   terminate_owned(proc);err.close();time.sleep(.5)
   (out/'receipt.json').write_bytes((json.dumps(result,indent=2,ensure_ascii=False)+'\n').encode())
 print(json.dumps({k:result[k] for k in ('status','operations_completed','server_ready_ms','page_to_first_editor_ms','launch_to_first_editor_ms','all_frame','longtask_count','event_timing','estimated_missed_16_667ms_slots','before','after','large_file_bytes')},ensure_ascii=False))
if __name__=='__main__':main()

