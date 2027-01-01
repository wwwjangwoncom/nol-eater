"""Real authenticated project tools HTTP/browser proof against disposable test fixture."""
import hashlib,json,os,pathlib,subprocess,sys,tempfile,time,urllib.request,urllib.error
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as d:
 root=pathlib.Path(d).resolve(strict=True); (root/'note.txt').write_text('alpha alpha\n',encoding='utf8'); before=(root/'note.txt').read_bytes()
 (root/'test_bad.py').write_text('import unittest\nclass T(unittest.TestCase):\n def test_bad(self):\n  self.assertEqual(1,2)\n',encoding='utf8')
 (root/'test_slow.py').write_text('import unittest,time\nclass T(unittest.TestCase):\n def test_slow(self): time.sleep(20)\n',encoding='utf8')
 p=subprocess.Popen([sys.executable,'-B',str(ROOT/'nol.py'),'ide',str(root),'--no-browser','--allow-shell','--port','0'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding='utf8')
 try:
  launch=json.loads(p.stdout.readline());base=launch['url'];token=launch['token'];errors=[];external=[];assert base.startswith('http://127.0.0.1:')
  def request(route,body,authorized):
   headers={'Content-Type':'application/json','Origin':base};
   if authorized:headers['X-NOL-Session']=token
   req=urllib.request.Request(base+route,data=json.dumps(body).encode(),headers=headers)
   try:
    with urllib.request.urlopen(req,timeout=10) as r:return r.status,json.loads(r.read())
   except urllib.error.HTTPError as e:return e.code,{}
  assert request('/api/project/search',{'query':'alpha'},False)[0]==403
  with sync_playwright() as pw:
   opts={'headless':True,'args':['--disable-background-networking','--disable-sync']};chrome=os.environ.get('NOL_CHROMIUM',r'C:\Program Files\Google\Chrome\Application\chrome.exe')
   if pathlib.Path(chrome).is_file():opts['executable_path']=chrome
   browser=pw.chromium.launch(**opts);page=browser.new_page(viewport={'width':1440,'height':900})
   page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
   def route(r):
    if r.request.url.startswith(base+'/'):r.continue_()
    else:external.append('blocked');r.abort()
   page.route('**/*',route);page.goto(launch['launch_url']);page.locator('#open-workspace').click();host=page.locator('#project-tools-host');host.locator('summary').click(timeout=15000)
   def wait_text(locator,text):
    for _ in range(150):
     if text in locator.inner_text():return
     page.wait_for_timeout(100)
    raise AssertionError('Expected status not seen: '+text)
   def wait_disk(wanted):
    for _ in range(150):
     if (root/'note.txt').read_bytes()==wanted:return
     page.wait_for_timeout(100)
    raise AssertionError('disk content mismatch')
   host.get_by_label('Search query').fill('alpha');host.get_by_role('button',name='Search',exact=True).click();wait_text(host.get_by_label('Search results'),'note.txt')
   host.get_by_label('Replacement').fill('beta');host.get_by_role('button',name='Preview replacement').click();wait_text(host.get_by_label('Proposed changes'),'beta');assert (root/'note.txt').read_bytes()==before
   host.get_by_role('button',name='Apply preview').click();wait_disk(before.replace(b'alpha',b'beta'));host.get_by_role('button',name='Undo applied plan').click();wait_disk(before)
   host.get_by_role('button',name='Discover tests').click();wait_text(host.get_by_label('Discovered tests'),'test_bad.py');host.get_by_role('button',name='Run test_bad.py',exact=False).click();wait_text(host.get_by_label('Test diagnostics'),'test_bad.py')
   host.get_by_label('Test diagnostics').get_by_role('button').first.click();wait_text(page.locator('#active-file'),'test_bad.py')
   host.get_by_role('button',name='Run test_slow.py',exact=False).click();host.get_by_role('button',name='Cancel test').click();wait_text(host,'CANCELLED')
   assert not errors,errors; assert not external,external
   assert page.evaluate('document.documentElement.scrollWidth===innerWidth')
   browser.close()
  print(json.dumps({'status':'PASS_SCOPED','authenticated_http':True,'search_preview_did_not_write':True,'apply_undo_sha256':hashlib.sha256(before).hexdigest(),'discover_run_failure_jump':True,'test_cancel':True,'external_requests':0,'browser_errors':0,'viewport':1440,'limitations':'Actual desktop emulation, not universal accessibility or multi-file atomicity.'}))
 finally:p.terminate();p.wait(timeout=10);p.stdout.close();p.stderr.close()
