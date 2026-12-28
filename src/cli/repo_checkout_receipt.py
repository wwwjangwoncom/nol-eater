"""Read-only raw Git/worktree byte receipt collector for explicitly supplied protected pins."""
import hashlib,os,pathlib,stat,subprocess
from repo_checkout_integrity import path,dig,sha
LIMIT=16*1024*1024
def digest_bytes(raw):return hashlib.sha256(raw).hexdigest()
def git(repo,*argv,allow_missing=False):
    p=subprocess.run(['git','--literal-pathspecs','-C',str(repo),*argv],capture_output=True,stdin=subprocess.DEVNULL,timeout=15)
    if p.returncode:
        if allow_missing and p.returncode==1:return None
        raise RuntimeError("Git metadata command failed")
    return p.stdout
def raw_meta(raw):
    utf=True
    try:raw.decode('utf-8','strict')
    except UnicodeError:utf=False
    if b'\x00' in raw:utf=False
    return dict(worktree_sha256=digest_bytes(raw),worktree_size=len(raw),utf8_text=utf,lf_normalized_sha256=digest_bytes(raw.replace(b'\r\n',b'\n')) if utf else None,lf_normalized_size=len(raw.replace(b'\r\n',b'\n')) if utf else None,crlf_count=raw.count(b'\r\n') if utf else None,bare_cr_count=raw.count(b'\r')-raw.count(b'\r\n') if utf else None)
def worktree(repo,p):
    dest=repo
    nulls=dict(worktree_sha256=None,worktree_size=None,utf8_text=None,lf_normalized_sha256=None,lf_normalized_size=None,crlf_count=None,bare_cr_count=None)
    parts=p.split('/')
    for i,part in enumerate(parts):
        dest=dest/part
        try:st=dest.lstat()
        except FileNotFoundError:return dict(worktree_kind='missing',**nulls)
        if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0):return dict(worktree_kind='symlink',**nulls)
        if i<len(parts)-1 and not stat.S_ISDIR(st.st_mode):return dict(worktree_kind='other',**nulls)
    if not stat.S_ISREG(st.st_mode) or st.st_size>LIMIT:return dict(worktree_kind='other',**nulls)
    if dest.resolve()!=repo.joinpath(*parts).absolute():return dict(worktree_kind='other',**nulls)
    with dest.open('rb') as f:raw=f.read(LIMIT+1)
    if len(raw)>LIMIT:return dict(worktree_kind='other',**nulls)
    return dict(worktree_kind='regular',**raw_meta(raw))
def collect(repo,expected_commit,pins):
    # Caller explicitly supplies repository; read only validated relative protected paths.
    repo=pathlib.Path(repo).resolve(strict=True);expected_commit=dig(expected_commit,40)
    actual=git(repo,'rev-parse','HEAD').decode('ascii').strip();dig(actual,40)
    root=pathlib.Path(git(repo,'rev-parse','--show-toplevel').decode('utf-8').strip()).resolve(strict=True)
    if root!=repo:raise ValueError('repository must be exact root')
    def config(k,allowed,unset):
        raw=git(repo,'config','--get',k,allow_missing=True)
        if raw is None:return unset
        value=raw.decode('ascii','replace').strip().lower();return value if value in allowed else 'unknown'
    out=dict(expected_commit=expected_commit,actual_commit=actual,core_autocrlf=config('core.autocrlf',('false','true','input'),'unknown'),core_eol=config('core.eol',('lf','crlf','native'),'native'),source_verified=True,entries=[])
    if type(pins) is not dict or not 1<=len(pins)<=128:raise ValueError("Invalid pin set")
    seen=set()
    for p,expected in pins.items():
        path(p);dig(expected)
        if p.lower() in seen:raise ValueError('Duplicate path')
        seen.add(p.lower());mode=None;gh=None;size=None
        raw=git(repo,'ls-tree','-z',actual,'--',p)
        if raw:
            parts=raw.rstrip(b'\x00').split(b'\x00')
            if len(parts)!=1:raise ValueError('Ambiguous git path')
            info,name=parts[0].split(b'\t',1)
            if name.decode('utf-8')!=p:raise ValueError('Git path mismatch')
            mode,kind,oid=info.decode('ascii').split()
            if kind=='blob':
                size=int(git(repo,'cat-file','-s',oid).decode('ascii'))
                if not 0<=size<=LIMIT:raise ValueError('Git blob too large')
                blob=git(repo,'cat-file','blob',oid)
                if len(blob)!=size:raise ValueError('Git blob size mismatch')
                gh=digest_bytes(blob)
        r=dict(path=p,expected_sha256=expected,git_blob_sha256=gh,git_mode=mode,git_size=size,**worktree(repo,p));r['receipt_sha256']=sha(r);out['entries'].append(r)
    if git(repo,'rev-parse','HEAD').decode('ascii').strip()!=actual:out['source_verified']=False
    return out