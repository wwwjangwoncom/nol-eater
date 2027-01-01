import pathlib,sys,os,subprocess,tempfile,json,time,hashlib,re
from playwright.sync_api import sync_playwright,expect
REPO=pathlib.Path(__file__).resolve().parents[1]
IDE=REPO/'src'/'ide'
MOD='Meta' if sys.platform=='darwin' else 'Control'
DOC_START='Meta+ArrowUp' if sys.platform=='darwin' else 'Control+Home'
DOC_END='Meta+ArrowDown' if sys.platform=='darwin' else 'Control+End'
SERVER='''
import sys,pathlib,json
sys.path.insert(0,sys.argv[1])
from server import Server
from session_restore import SessionStore
s=Server(pathlib.Path(sys.argv[2]),0,False)
s.session_recovery=SessionStore(s.workspace,state_dir=pathlib.Path(sys.argv[3]))
print(json.dumps({'launch_url':s.origin+'/#session='+s.token}),flush=True)
s.serve_forever()
'''
def start(root,state):
 p=subprocess.Popen([sys.executable,'-B','-c',SERVER,str(IDE),str(root),str(state)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf8',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 line=p.stdout.readline()
 if not line:raise RuntimeError('IDE launch failed')
 return p,json.loads(line)['launch_url']
def stop(p):
 if p.poll() is None:p.kill()
 p.wait(timeout=10)
 if p.stdout:p.stdout.close()
def text(p,s):p.write_bytes(s.encode('utf8'))
def launch_browser(pw):
 path=os.environ.get('NOL_TEST_CHROME')
 if not path and os.name=='nt':
  candidate=pathlib.Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe')
  if candidate.is_file():path=str(candidate)
 return pw.chromium.launch(headless=True,**({'executable_path':path} if path else {}))
def by_label(page,pattern):
 return page.get_by_role('button',name=re.compile(pattern,re.I))
with tempfile.TemporaryDirectory(prefix='nol-recovery-fixture-') as temp:
 base=pathlib.Path(temp).resolve();workspace=base/'workspace';workspace.mkdir();state=base/'private-state';state.mkdir(mode=0o700)
 a=workspace/'a.txt';b=workspace/'b.txt';text(a,'alpha alpha alpha\n');text(b,'original beta\n'+''.join(f'line {i}\n' for i in range(1,180)))
 a0=a.read_bytes();b0=b.read_bytes();a_sha=hashlib.sha256(a0).hexdigest();b_sha=hashlib.sha256(b0).hexdigest()
 procs=[]
 with sync_playwright() as pw:
  browser=launch_browser(pw)
  try:
   proc,url=start(workspace,state);procs.append(proc)
   page=browser.new_page(viewport={'width':1280,'height':900});page.goto(url);page.locator('#open-workspace').click()
   page.locator('#file-tree button[data-path="a.txt"]').click();ed=page.locator('[data-testid=editor-content]');expect(ed).to_contain_text('alpha alpha alpha')
   recovery=page.get_by_role('checkbox',name=re.compile('session recovery|recover session|remember session',re.I));expect(recovery).not_to_be_checked();recovery.check()
   ed.click();page.keyboard.press(DOC_START);[page.keyboard.press('Shift+ArrowRight') for _ in range(5)];page.keyboard.press(MOD+'+d');expect(page.locator('#language-status')).to_contain_text('2 selections');page.keyboard.type('draft-a')
   page.locator('#file-tree button[data-path="b.txt"]').click();expect(ed).to_contain_text('original beta');ed.click();page.keyboard.press(DOC_END);page.keyboard.type('draft-b')
   page.locator('#sidebar-size').select_option('large');page.locator('#terminal-size').select_option('small');page.locator('#theme-toggle').check()
   page.locator('#editor-tabs button[data-path="a.txt"]').click();expect(ed).to_contain_text('draft-a draft-a')
   # Wait for actual backend revision including both dirty drafts; no assumption about UI timer.
   def snapshot(pg):return pg.evaluate("async()=>window.nolIde.api('/api/session-state')")
   saved=None
   for _ in range(100):
    d=snapshot(page);tabs=d.get('state',{}).get('tabs',[]) if isinstance(d.get('state'),dict) else []
    if len(tabs)==2 and all('draft_text'in t for t in tabs) and d['state'].get('active')=='a.txt' and d['state'].get('layout',{}).get('sidebar')=='large':saved=d;break
    page.wait_for_timeout(100)
   assert saved and saved['revision'], 'No actual durable snapshot'
   assert a.read_bytes()==a0 and b.read_bytes()==b0
   assert {t['path']:t['original_sha256'] for t in saved['state']['tabs']}=={'a.txt':a_sha,'b.txt':b_sha}
   byt={t['path']:t for t in saved['state']['tabs']}
   assert len(byt['a.txt']['selection'])==2 and byt['b.txt']['scrollTop']>0
   if os.name=='nt':
    raw=next(state.rglob('*.session')).read_bytes();assert raw.startswith(b'NOLSESS1D\n') and b'draft-a' not in raw and b'draft-b' not in raw
   # Force-kill actual server, do not allow graceful drain or page close before kill.
   stop(proc);page.close(run_before_unload=False)
   # Externally changed disk must not be overwritten by recovery.
   external=b'external beta, keep me\n';b.write_bytes(external)
   proc2,url2=start(workspace,state);procs.append(proc2);page2=browser.new_page(viewport={'width':1280,'height':900});page2.goto(url2)
   restore=by_label(page2,'restore.*session|restore.*recover');expect(restore).to_be_visible();restore.click()
   expect(page2.locator('#editor-tabs button[data-path="a.txt"]')).to_be_visible();expect(page2.locator('#editor-tabs button[data-path="b.txt"]')).to_be_visible()
   expect(page2.locator('#editor-tabs button[data-path="a.txt"]')).to_have_attribute('aria-selected','true')
   ed2=page2.locator('[data-testid=editor-content]');expect(ed2).to_contain_text('draft-a draft-a')
   expect(page2.locator('#sidebar-size')).to_have_value('large');expect(page2.locator('#terminal-size')).to_have_value('small');expect(page2.locator('#theme-toggle')).to_be_checked()
   expect(page2.locator('#autosave-toggle')).not_to_be_checked()
   # Actual restored dual cursors, not merely saved JSON. Typing applies to both proposals.
   page2.keyboard.type('!');expect(ed2).to_contain_text('draft-a! draft-a!')
   page2.locator('#editor-tabs button[data-path="b.txt"]').click();expect(ed2).to_contain_text('draft-b');expect(page2.locator('#active-file')).to_contain_text('conflict')
   page2.wait_for_timeout(250);assert page2.locator('.cm-scroller').evaluate('(e)=>e.scrollTop')>0
   page2.wait_for_timeout(1000);assert b.read_bytes()==external and a.read_bytes()==a0
   # Re-kill while unresolved; original draft state must not be prematurely deleted.
   stop(proc2);page2.close(run_before_unload=False)
   proc3,url3=start(workspace,state);procs.append(proc3);page3=browser.new_page();page3.goto(url3);clear=by_label(page3,'clear.*session|clear.*recover');expect(clear).to_be_visible()
   page3.on('dialog',lambda d:d.accept());clear.click();page3.wait_for_timeout(500)
   assert a.read_bytes()==a0 and b.read_bytes()==external
   # Verify clear via API after auth, not a hidden button alone.
   d=snapshot(page3);assert not d.get('state'),d
   stop(proc3);page3.close(run_before_unload=False)
   print(json.dumps({'status':'PASS','forced_server_terminations':3,'two_unsaved_drafts_restored':True,'active_layout_theme':True,'real_multi_cursor_restore':True,'actual_scroll_restore':True,'encrypted_at_rest_windows':os.name=='nt','original_sha_preserved':True,'external_conflict_no_overwrite':True,'unresolved_recovery_survived_2nd_kill':True,'clear_no_workspace_mutation':True,'backend_storage_snapshot_revision':saved['revision']}))
  finally:
   browser.close()
   for p in procs:stop(p)
   time.sleep(1)

