import copy,json,os,pathlib,subprocess,sys,tempfile,hashlib
root=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(root/'src/cli'))
import repo_checkout_integrity as m,repo_checkout_receipt as h
def git(p,*a):
 return subprocess.check_output(['git','-C',str(p),*a],stderr=subprocess.PIPE,env=dict(os.environ,GIT_AUTHOR_DATE='2020-01-02T03:04:05Z',GIT_COMMITTER_DATE='2020-01-02T03:04:05Z'))
def dg(v):return hashlib.sha256(v).hexdigest()
def reseal(x):x['receipt_sha256']=m.sha({k:v for k,v in x.items() if k!='receipt_sha256'})
cases=[]
def add(n,d,status=None,ready=None):cases.append((n,copy.deepcopy(d),status,ready))
with tempfile.TemporaryDirectory(prefix='nol-synthetic-checkout-',dir=root) as tmp:
 t=pathlib.Path(tmp);orig=t/'origin';orig.mkdir();git(orig,'init');git(orig,'config','core.autocrlf','false');git(orig,'config','core.eol','native')
 (orig/'text.txt').write_bytes(b'one\ntwo\n');(orig/'bin.dat').write_bytes(b'\x00\r\n\xff')
 git(orig,'add','text.txt','bin.dat');git(orig,'-c','user.name=Synthetic','-c','user.email=synthetic@example.invalid','commit','-m','fixture')
 commit=git(orig,'rev-parse','HEAD').decode().strip();pins={'text.txt':dg(b'one\ntwo\n'),'bin.dat':dg(b'\x00\r\n\xff')}
 for name,mode in [('lf','false'),('crlf','true')]:
  dest=t/name
  subprocess.run(['git','-c','core.autocrlf='+mode,'clone','--config','core.autocrlf='+mode,'--no-hardlinks','--no-checkout',str(orig),str(dest)],check=True,capture_output=True)
  git(dest,'config','core.eol','native');git(dest,'checkout','--detach',commit)
  d=h.collect(dest,commit,pins);actual=m.run(m.NODE,d)
  if name=='lf':assert actual['checkout_ready'];add('actual_lf_clone',d,'RAW_MATCH',True);lf=copy.deepcopy(d)
  else:
   assert next(x for x in actual['entries'] if x['path']=='text.txt')['status']=='LINE_ENDING_ONLY'
   add('actual_crlf_clone',d,'LINE_ENDING_ONLY',False);crlf=copy.deepcopy(d)
   assert next(x for x in actual['entries'] if x['path']=='bin.dat')['status']=='RAW_MATCH'
 # only synthetic paths edited in isolated temp repo.
 dest=t/'lf';(dest/'text.txt').write_bytes(b'one\r\nDIFFERENT\r\n');add('actual_non_eol_edit',h.collect(dest,commit,pins),'HOLD',False)
 (dest/'text.txt').write_bytes(b'one\rtwo\n');add('actual_bare_cr',h.collect(dest,commit,pins),'HOLD',False)
 (dest/'text.txt').unlink();add('actual_missing',h.collect(dest,commit,pins),'HOLD',False)
 # actual symlink blob fixture: Windows may represent it as plain file, but mode 120000 always rejects.
 linkoid=subprocess.check_output(['git','-C',str(orig),'hash-object','-w','--stdin'],input=b'text.txt').decode().strip()
 git(orig,'update-index','--add','--cacheinfo','120000,'+linkoid+',link.txt')
 git(orig,'-c','user.name=Synthetic','-c','user.email=synthetic@example.invalid','commit','-m','symlink blob fixture')
 linkcommit=git(orig,'rev-parse','HEAD').decode().strip()
 # No checkout of synthetic symlink/link target needed: Git mode must fail closed even when file absent.
 add('actual_symlink_git_mode',h.collect(orig,linkcommit,{'link.txt':dg(b'text.txt')}),'HOLD',False)
 # If local OS permits symlinks, actual symlink worktree fixture; else supplied metadata test below.
 try:
  (dest/'text.txt').symlink_to(dest/'bin.dat');add('actual_symlink_worktree',h.collect(dest,commit,pins),'HOLD',False)
 except OSError:pass
d=copy.deepcopy(lf);d['core_autocrlf']='unknown';add('unknown_autocrlf',d,'RAW_MATCH',False)
d=copy.deepcopy(lf);d['core_eol']='unknown';add('unknown_eol',d,'RAW_MATCH',False)
d=copy.deepcopy(lf);d['core_autocrlf']='true';add('true_config_current_raw',d,'RAW_MATCH',False)
d=copy.deepcopy(lf);d['source_verified']=False;add('unverified_source',d,'HOLD',False)
d=copy.deepcopy(lf);d['actual_commit']='a'*40;add('wrong_commit',d,'HOLD',False)
d=copy.deepcopy(lf);d['entries'][0]['expected_sha256']='f'*64;reseal(d['entries'][0]);add('wrong_pin',d,'HOLD',False)
d=copy.deepcopy(lf);d['entries'][0]['receipt_sha256']='f'*64;add('bad_receipt',d,'HOLD',False)
d=copy.deepcopy(lf);x=d['entries'][0];x['worktree_kind']='symlink'
for k in ('worktree_sha256','worktree_size','lf_normalized_sha256','lf_normalized_size','crlf_count','bare_cr_count','utf8_text'):x[k]=None
reseal(x);add('supplied_symlink_metadata',d,'HOLD',False)
d=copy.deepcopy(lf);d['entries'][0]['path']='../outside.txt';reseal(d['entries'][0]);add('traversal',d,'INVALID')
d=copy.deepcopy(lf);d['entries'][0]['path']='C:/outside.txt';reseal(d['entries'][0]);add('absolute_path',d,'INVALID')
d=copy.deepcopy(lf);d['entries'][0]['path']='src/.git/config';reseal(d['entries'][0]);add('git_admin_path',d,'INVALID')
d=copy.deepcopy(lf);d['entries'].append(copy.deepcopy(d['entries'][0]));add('duplicate',d,'INVALID')
d=copy.deepcopy(crlf);x=next(x for x in d['entries'] if x['path']=='text.txt');x['lf_normalized_sha256']='f'*64;reseal(x);add('wrong_normalized_hash',d,'HOLD',False)
d=copy.deepcopy(crlf);x=next(x for x in d['entries'] if x['path']=='text.txt');x['bare_cr_count']=1;reseal(x);add('bare_cr_claim',d,'HOLD',False)
d=copy.deepcopy(crlf);x=next(x for x in d['entries'] if x['path']=='text.txt');x['lf_normalized_size']+=1;reseal(x);add('false_normalization_size',d,'INVALID')
js="import {run} from './src/cli/repo_checkout_integrity.mjs';let b='';for await(const c of process.stdin)b+=c;try{console.log(JSON.stringify(run('repo.checkout_integrity.v1',JSON.parse(b))))}catch(e){process.exitCode=2}"
rows=[]
for name,d,status,ready in cases:
 try:a=m.run(m.NODE,d)
 except ValueError:a=None
 p=subprocess.run(['node','--input-type=module','-e',js],cwd=root,input=json.dumps(d).encode(),capture_output=True)
 b=json.loads(p.stdout) if p.returncode==0 else None
 assert a==b,(name,a,b,p.stderr)
 if status=='INVALID':assert a is None
 else:assert a is not None and status in [r['status'] for r in a['entries']] and a['checkout_ready']==ready,(name,a)
 rows.append(dict(name=name,sha256=None if a is None else a['result_sha256'],status=status))
f=root/'fixtures/repo_checkout_integrity';f.mkdir(exist_ok=True)
(f/'vectors.json').write_text(json.dumps([dict(name=n,data=d,status=s,ready=r) for n,d,s,r in cases],indent=2),encoding='utf-8')
(f/'results.json').write_text(json.dumps(dict(scenarios=len(rows),checks=len(rows)*2,rows=rows),indent=2),encoding='utf-8')
print(len(rows),'scenarios',len(rows)*2,'checks; actual synthetic Git checkout LF/CRLF plus raw binary, missing, changed content and Git symlink mode verified')