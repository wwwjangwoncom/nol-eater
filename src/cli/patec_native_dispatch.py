"""Pinned native runtime adapter for the five synthetic PATEC nodes only."""
import atexit, ctypes, platform, hashlib, json, pathlib, re, shutil, subprocess, sys, tempfile, threading, time

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / 'tools/patec_v3_native.rs'
LOCK = ROOT / 'tools/patec_v31_native.lock.json'
DISPATCH = 'p_bench.patec_3way.v1'
TASKS = {f'p_bench.{x}_extract.v1': x for x in ('lead', 'notice', 'mail', 'quote')}
MAX_BATCH_SIZE = 10000
_ALLOWED = {'lead': frozenset(('HOLD','qualified','other')),
            'notice': frozenset(('HOLD','buy','sell','other')),
            'mail': frozenset(('HOLD','opportunity','other')),
            'quote': frozenset(('HOLD',))}
_TASK_UTF8 = {task:task.encode("utf8") for task in _ALLOWED}
_QUOTE_LABEL = re.compile(r'(?:USD|EUR):[1-9][0-9]{3,4}')


class NativeUnavailable(Exception):
    pass


class NativeIntegrity(Exception):
    pass


def digest(x):
    return hashlib.sha256(x).hexdigest()


def _read_raw_untrusted_checked(p):
    if not p.is_file() or p.is_symlink():
        raise NativeIntegrity('native pin file unavailable')
    try:
        return p.read_bytes()
    except OSError:
        raise NativeIntegrity('native pin file unreadable') from None


def verified(p):
    return _read_raw_untrusted_checked(p).replace(b'\r\n', b'\n')


def _parse_item(node_id, data):
    if node_id == DISPATCH:
        if not isinstance(data, dict) or set(data) != {'task', 'text'}:
            raise ValueError('Schema')
        return data['task'], data['text']
    if node_id in TASKS:
        if not isinstance(data, dict) or set(data) != {'text'}:
            raise ValueError('Schema')
        return TASKS[node_id], data['text']
    raise ValueError('Unknown node')


class Engine:
    def __init__(self, source, src_sha, lock, backend):
        pre = lock.get('verified_prebuilt', {})
        compatible = (sys.platform == 'win32' and sys.maxsize > 2**32 and platform.machine().lower() in ('amd64', 'x86_64'))
        data = None
        prebuilt_path = None
        if compatible:
            if pre.get('filename') != 'patec_v31_native_win_x64.dll' or pre.get('platform') != 'win32' or pre.get('arch') != 'x86_64':
                raise NativeIntegrity('invalid native binary manifest')
            p = ROOT / 'tools' / pre['filename']
            if p.exists():
                if p.is_symlink() or not p.is_file():
                    raise NativeIntegrity('native binary path untrusted')
                try:
                    data = p.read_bytes()
                except OSError:
                    raise NativeIntegrity('native binary unreadable') from None
                if digest(data) != pre.get('binary_sha256') or len(data) != pre.get('size_bytes'):
                    raise NativeIntegrity('pinned native binary mismatch')
                prebuilt_path = p
        if data is None and backend == 'native-auto':
            raise NativeUnavailable('pinned_binary_not_installed' if compatible else 'platform_prebuilt_unavailable')
        rustc = shutil.which('rustc') if data is None else None
        if data is None and not rustc:
            raise NativeUnavailable('compiler_unavailable')
        self.temp = tempfile.TemporaryDirectory(prefix='nol-patec-native-')
        self.lib = None
        self.src_sha = src_sha
        self.prebuilt_path = prebuilt_path
        self.prebuilt_sha = pre.get('binary_sha256') if data is not None else None
        self.prebuilt_size = pre.get('size_bytes') if data is not None else None
        d = pathlib.Path(self.temp.name)
        src = d / 'verified.rs'
        binary = d / ('patec.dll' if sys.platform == 'win32' else 'libpatec.dylib' if sys.platform == 'darwin' else 'libpatec.so')
        self.binary_path = binary
        t = time.perf_counter_ns()
        try:
            if data is not None:
                binary.write_bytes(data)
                self.load_mode = 'pinned-prebuilt'
            else:
                src.write_bytes(source)
                subprocess.run([rustc, '--edition=2021', '--crate-type=cdylib', '-C', 'opt-level=3', '-C', 'strip=symbols', str(src), '-o', str(binary)], capture_output=True, check=True, timeout=60, cwd=d)
                if digest(src.read_bytes()) != src_sha:
                    raise NativeIntegrity('native source changed during build')
                self.load_mode = 'verified-source-build'
            raw_bin = _read_raw_untrusted_checked(binary)
            self.binary_sha = digest(raw_bin)
            self.binary_size = len(raw_bin)
            if data is not None and self.binary_sha != pre['binary_sha256']:
                raise NativeIntegrity('native private copy mismatch')
            self.lib = ctypes.CDLL(str(binary))
            self.f = self.lib.patec_extract
            self.f.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
            self.f.restype = ctypes.c_size_t
            self._output = ctypes.create_string_buffer(64)
            self.init_ms = (time.perf_counter_ns() - t) / 1e6
        except (OSError, subprocess.SubprocessError, AttributeError):
            self.close()
            raise NativeUnavailable('native_build_or_load_unavailable') from None
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.lib is not None:
            import _ctypes
            handle = self.lib._handle
            self.f = None
            self.lib = None
            if sys.platform == 'win32':
                _ctypes.FreeLibrary(handle)
            else:
                _ctypes.dlclose(handle)
        self.temp.cleanup()

    def label(self, task, text):
        if not isinstance(task, str) or task not in _ALLOWED or not isinstance(text, str) or len(text) > 4096:
            return 'HOLD'
        try:
            a = _TASK_UTF8[task]
            b = text.encode('utf8')
        except UnicodeEncodeError:
            return 'HOLD'
        out = self._output  # Access serialized by _gate; no per-record allocation.
        n = self.f(a, len(a), b, len(b), out, len(out))
        if not 0 < n <= len(out):
            raise NativeIntegrity('invalid native result length')
        try:
            label = out[:n].decode('ascii')
        except UnicodeError:
            raise NativeIntegrity('invalid native result encoding') from None
        if label not in _ALLOWED[task] and not (task == 'quote' and _QUOTE_LABEL.fullmatch(label)):
            raise NativeIntegrity('invalid native result contract')
        return label


_engine = None
_engine_key = None
_gate = threading.Lock()


def close():
    global _engine, _engine_key
    with _gate:
        if _engine is not None:
            _engine.close()
            _engine = None
            _engine_key = None

def _get_engine(source, source_sha, lock, lock_pin, reference_pin, backend):
    global _engine, _engine_key
    key = (source_sha, lock_pin, reference_pin)
    if _engine is not None and _engine_key != key:
        _engine.close()
        _engine = None
        _engine_key = None
    if _engine is not None and backend == 'native-auto':
        compatible = sys.platform == 'win32' and sys.maxsize > 2**32 and platform.machine().lower() in ('amd64','x86_64')
        if not compatible or _engine.load_mode != 'pinned-prebuilt':
            raise NativeUnavailable('pinned_binary_not_installed' if compatible else 'platform_prebuilt_unavailable')
    cold = _engine is None
    if cold:
        _engine = Engine(source, source_sha, lock, backend)
        _engine_key = key
        atexit.register(close)
    return _engine, cold


def _verify_engine_identity(engine, source_sha, lock):
    if engine.src_sha != source_sha:
        raise NativeIntegrity('cached engine source mismatch')
    bin_raw = _read_raw_untrusted_checked(engine.binary_path)
    if digest(bin_raw) != engine.binary_sha or len(bin_raw) != engine.binary_size:
        raise NativeIntegrity('cached engine binary mismatch')
    if engine.load_mode == 'pinned-prebuilt':
        pre = lock.get('verified_prebuilt', {})
        if engine.binary_sha != pre.get('binary_sha256') or engine.prebuilt_sha != pre.get('binary_sha256'):
            raise NativeIntegrity('cached prebuilt manifest mismatch')
        if engine.prebuilt_path is None:
            raise NativeIntegrity('cached prebuilt path missing')
        pre_raw = _read_raw_untrusted_checked(engine.prebuilt_path)
        if digest(pre_raw) != pre.get('binary_sha256') or len(pre_raw) != pre.get('size_bytes'):
            raise NativeIntegrity('pinned native binary mismatch')


def _load_and_verify_pins(reference_pin, lock_pin):
    lock_raw_bytes = _read_raw_untrusted_checked(LOCK)
    lock_lf = lock_raw_bytes.replace(b'\r\n', b'\n')
    if digest(lock_lf) != lock_pin:
        raise NativeIntegrity('native lock mismatch')
    try:
        lock = json.loads(lock_lf)
    except ValueError:
        raise NativeIntegrity('native lock invalid') from None
    if not isinstance(lock, dict):
        raise NativeIntegrity('native lock must be an object')
    pre = lock.get('verified_prebuilt')
    if (not isinstance(pre, dict) or pre.get('filename') != 'patec_v31_native_win_x64.dll'
        or pre.get('platform') != 'win32' or pre.get('arch') != 'x86_64'
        or not isinstance(pre.get('binary_sha256'), str) or not re.fullmatch(r'[0-9a-f]{64}', pre['binary_sha256'])
        or type(pre.get('size_bytes')) is not int or pre['size_bytes'] <= 0):
        raise NativeIntegrity('invalid native binary manifest')
    src_raw_bytes = _read_raw_untrusted_checked(SRC)
    source = src_raw_bytes.replace(b'\r\n', b'\n')
    source_sha = digest(source)
    if lock.get('node_id') != DISPATCH or lock.get('reference_node_source_sha256') != reference_pin or source_sha != lock.get('native_source_lf_sha256'):
        raise NativeIntegrity('native source/reference pin mismatch')
    return lock, source, source_sha, (LOCK, digest(lock_raw_bytes), len(lock_raw_bytes)), (SRC, digest(src_raw_bytes), len(src_raw_bytes))


def snapshot_native_pins(reference_pin, lock_pin):
    lock, _, _, lock_snap, src_snap = _load_and_verify_pins(reference_pin, lock_pin)
    pre = lock['verified_prebuilt']
    p = ROOT / 'tools' / pre['filename']
    if p.is_symlink():
        raise NativeIntegrity('native binary path untrusted')
    if not p.exists():
        return (lock_snap, src_snap, (p, None, None))
    raw = _read_raw_untrusted_checked(p)
    if digest(raw) != pre['binary_sha256'] or len(raw) != pre['size_bytes']:
        raise NativeIntegrity('pinned native binary mismatch')
    return (lock_snap, src_snap, (p, digest(raw), len(raw)))

def recheck_native_pins(snapshot):
    for p, expected, size in snapshot:
        if expected is None:
            if p.exists() or p.is_symlink():
                raise NativeIntegrity('native binary appeared during batch')
        else:
            raw = _read_raw_untrusted_checked(p)
            if digest(raw) != expected or len(raw) != size:
                raise NativeIntegrity('native pin changed during batch')


class VerifiedNativeBatch:
    def __init__(self, node_id, reference_pin, lock_pin, backend, extra_pins=None):
        if node_id != DISPATCH and node_id not in TASKS:
            raise ValueError('Unknown node')
        self.node_id = node_id
        self.reference_pin = reference_pin
        self.lock_pin = lock_pin
        self.backend = backend
        self.extra_pins = dict(extra_pins) if extra_pins else {}
        self._held = False
        self._snapshot = ()
        self._cold = False
        self._source_sha = None
        self._lock = None

    def __enter__(self):
        global _engine
        _gate.acquire()
        self._held = True
        try:
            lock, source, source_sha, lock_snap, src_snap = _load_and_verify_pins(self.reference_pin, self.lock_pin)
            tracked = [lock_snap, src_snap]
            for path_obj, expected_lf_sha in sorted(self.extra_pins.items(), key=lambda kv: str(kv[0])):
                p = pathlib.Path(path_obj)
                raw = _read_raw_untrusted_checked(p)
                if digest(raw.replace(b'\r\n', b'\n')) != expected_lf_sha:
                    raise NativeIntegrity('tracked source pin mismatch')
                tracked.append((p, digest(raw), len(raw)))
            _, self._cold = _get_engine(source, source_sha, lock, self.lock_pin, self.reference_pin, self.backend)
            _verify_engine_identity(_engine, source_sha, lock)
            tracked.append((_engine.binary_path, _engine.binary_sha, _engine.binary_size))
            if _engine.load_mode == 'pinned-prebuilt' and _engine.prebuilt_path is not None:
                tracked.append((_engine.prebuilt_path, _engine.prebuilt_sha, _engine.prebuilt_size))
            self._snapshot = tuple(tracked)
            self._source_sha = source_sha
            self._lock = lock
            return self
        except BaseException:
            if self._held:
                self._held = False
                _gate.release()
            raise

    def _recheck_snapshot(self):
        if _engine is None:
            raise NativeIntegrity('native engine closed during batch')
        _verify_engine_identity(_engine, self._source_sha, self._lock)
        for p, expected_raw_sha, expected_size in self._snapshot:
            raw = _read_raw_untrusted_checked(p)
            if len(raw) != expected_size or digest(raw) != expected_raw_sha:
                raise NativeIntegrity('tracked file changed during batch')

    def run_batch(self, items):
        if not self._held:
            raise NativeIntegrity('batch context not active')
        if not isinstance(items, list) or not (1 <= len(items) <= MAX_BATCH_SIZE):
            raise ValueError('Schema')
        parsed = [_parse_item(self.node_id, item) for item in items]
        t = time.perf_counter_ns()
        labels = [_engine.label(task, text) for task, text in parsed]
        ms = (time.perf_counter_ns() - t) / 1e6
        self._recheck_snapshot()
        results = [{'label': lbl} for lbl in labels]
        receipt = {
            'requested_backend': self.backend,
            'actual_backend': 'rust-ffi',
            'native_source_sha256': self._source_sha,
            'binary_sha256': _engine.binary_sha,
            'reference_source_sha256': self.reference_pin,
            'cold_start': self._cold,
            'load_mode': _engine.load_mode,
            'init_ms': _engine.init_ms if self._cold else 0,
            'execution_ms': ms,
            'fallback_reason': None,
            'batch_size': len(items),
        }
        return results, receipt

    def __exit__(self, exc_type, exc, tb):
        if self._held:
            self._held = False
            _gate.release()
        return False


def run(node_id, data, reference_pin, lock_pin, backend):
    global _engine
    task, text = _parse_item(node_id, data)
    with _gate:
        lock, source, source_sha, _, _ = _load_and_verify_pins(reference_pin, lock_pin)
        _, cold = _get_engine(source, source_sha, lock, lock_pin, reference_pin, backend)
        t = time.perf_counter_ns()
        label = _engine.label(task, text)
        ms = (time.perf_counter_ns() - t) / 1e6
        return {'label': label}, {
            'requested_backend': 'rust',
            'actual_backend': 'rust-ffi',
            'native_source_sha256': source_sha,
            'binary_sha256': _engine.binary_sha,
            'reference_source_sha256': reference_pin,
            'cold_start': cold,
            'load_mode': _engine.load_mode,
            'init_ms': _engine.init_ms if cold else 0,
            'execution_ms': ms,
            'fallback_reason': None,
        }
