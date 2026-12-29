"""Pinned native runtime adapter for the five synthetic PATEC nodes only."""
import atexit, ctypes, platform, hashlib, json, pathlib, re, shutil, subprocess, sys, tempfile, threading, time
ROOT=pathlib.Path(__file__).resolve().parents[2]
SRC=ROOT/'tools/patec_v3_native.rs'
LOCK=ROOT/'tools/patec_v31_native.lock.json'
DISPATCH='p_bench.patec_3way.v1'
TASKS={f'p_bench.{x}_extract.v1':x for x in ('lead','notice','mail','quote')}
class NativeUnavailable(Exception):pass
class NativeIntegrity(Exception):pass
def digest(x):return hashlib.sha256(x).hexdigest()
def verified(p):
 if not p.is_file() or p.is_symlink():raise NativeIntegrity('native pin file unavailable')
 try:return p.read_bytes().replace(b'\r\n',b'\n')
 except OSError:raise NativeIntegrity('native pin file unreadable') from None
class Engine:
 def __init__(self,source,src_sha,lock,backend):
  pre=lock.get('verified_prebuilt',{})
  compatible=(sys.platform=='win32' and sys.maxsize>2**32 and platform.machine().lower() in ('amd64','x86_64'))
  data=None
  if compatible:
   if pre.get('filename')!='patec_v31_native_win_x64.dll' or pre.get('platform')!='win32' or pre.get('arch')!='x86_64':raise NativeIntegrity('invalid native binary manifest')
   p=ROOT/'tools'/pre['filename']
   if p.exists():
    if p.is_symlink() or not p.is_file():raise NativeIntegrity('native binary path untrusted')
    try:data=p.read_bytes()
    except OSError:raise NativeIntegrity('native binary unreadable') from None
    if digest(data)!=pre.get('binary_sha256') or len(data)!=pre.get('size_bytes'):raise NativeIntegrity('pinned native binary mismatch')
  if data is None and backend=='native-auto':raise NativeUnavailable('pinned_binary_not_installed' if compatible else 'platform_prebuilt_unavailable')
  rustc=shutil.which('rustc') if data is None else None
  if data is None and not rustc:raise NativeUnavailable('compiler_unavailable')
  self.temp=tempfile.TemporaryDirectory(prefix='nol-patec-native-')
  self.lib=None
  d=pathlib.Path(self.temp.name); src=d/'verified.rs'
  binary=d/('patec.dll' if sys.platform=='win32' else 'libpatec.dylib' if sys.platform=='darwin' else 'libpatec.so')
  t=time.perf_counter_ns()
  try:
   if data is not None:binary.write_bytes(data);self.load_mode='pinned-prebuilt'
   else:
    src.write_bytes(source)
    subprocess.run([rustc,'--edition=2021','--crate-type=cdylib','-C','opt-level=3',str(src),'-o',str(binary)],capture_output=True,check=True,timeout=60,cwd=d)
    if digest(src.read_bytes())!=src_sha:raise NativeIntegrity('native source changed during build')
    self.load_mode='verified-source-build'
   self.binary_sha=digest(binary.read_bytes())
   if data is not None and self.binary_sha!=pre['binary_sha256']:raise NativeIntegrity('native private copy mismatch')
   self.lib=ctypes.CDLL(str(binary));self.f=self.lib.patec_extract
   self.f.argtypes=[ctypes.c_char_p,ctypes.c_size_t,ctypes.c_char_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t];self.f.restype=ctypes.c_size_t
   self.init_ms=(time.perf_counter_ns()-t)/1e6
  except (OSError,subprocess.SubprocessError,AttributeError):
   self.close();raise NativeUnavailable('native_build_or_load_unavailable') from None
  except BaseException:
   self.close();raise
 def close(self):
  if self.lib is not None and sys.platform=='win32':
   import _ctypes
   handle=self.lib._handle;self.f=None;self.lib=None;_ctypes.FreeLibrary(handle)
  self.temp.cleanup()
 def label(self,task,text):
  if not isinstance(task,str) or task not in TASKS.values() or not isinstance(text,str) or len(text)>4096:return 'HOLD'
  try:a=task.encode('utf8');b=text.encode('utf8')
  except UnicodeEncodeError:return 'HOLD'
  out=ctypes.create_string_buffer(64)
  n=self.f(a,len(a),b,len(b),out,len(out))
  if not 0<n<=len(out):raise NativeIntegrity('invalid native result length')
  try:label=out.raw[:n].decode('ascii')
  except UnicodeError:raise NativeIntegrity('invalid native result encoding') from None
  allowed={'lead':{'HOLD','qualified','other'},'notice':{'HOLD','buy','sell','other'},'mail':{'HOLD','opportunity','other'},'quote':{'HOLD'}}
  if label not in allowed[task] and not (task=='quote' and re.fullmatch(r'(?:USD|EUR):[1-9][0-9]{3,4}',label)):raise NativeIntegrity('invalid native result contract')
  return label
_engine=None
_gate=threading.Lock()
def close():
 global _engine
 if _engine is not None:
  _engine.close();_engine=None
def run(node_id,data,reference_pin,lock_pin,backend):
 global _engine
 if node_id==DISPATCH:
  if not isinstance(data,dict) or set(data)!={'task','text'}:raise ValueError('Schema')
  task=data['task']
 elif node_id in TASKS:
  if not isinstance(data,dict) or set(data)!={'text'}:raise ValueError('Schema')
  task=TASKS[node_id]
 else:raise ValueError('Unknown node')
 with _gate:
  lock_raw=verified(LOCK)
  if digest(lock_raw)!=lock_pin:raise NativeIntegrity('native lock mismatch')
  try:lock=json.loads(lock_raw)
  except ValueError:raise NativeIntegrity('native lock invalid') from None
  source=verified(SRC);source_sha=digest(source)
  if lock.get('node_id')!=DISPATCH or lock.get('reference_node_source_sha256')!=reference_pin or source_sha!=lock.get('native_source_lf_sha256'):raise NativeIntegrity('native source/reference pin mismatch')
  if _engine is None:
   _engine=Engine(source,source_sha,lock,backend);atexit.register(close);cold=True
  else:cold=False
  t=time.perf_counter_ns();label=_engine.label(task,data['text']);ms=(time.perf_counter_ns()-t)/1e6
  return {'label':label},{'requested_backend':'rust','actual_backend':'rust-ffi','native_source_sha256':source_sha,'binary_sha256':_engine.binary_sha,'reference_source_sha256':reference_pin,'cold_start':cold,'load_mode':_engine.load_mode,'init_ms':_engine.init_ms if cold else 0,'execution_ms':ms,'fallback_reason':None}

