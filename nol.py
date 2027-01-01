#!/usr/bin/env python3
"""Dependency-free interpreter for the pinned two-node NOL CLI preview."""
import hashlib
import json
import math
import re
import sys
import os
import struct
import subprocess
import time
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PIN = "112e52ef5c3460e43a02f9cc2f2f3009973c15fcf4a1f00a91d5892c6b674c87"
CORE_PIN = "01cb84d3fa8fdbbe5f952bf4082734c38bc44f1f66660b239a1389284cd4b32d"
UNIVERSE = "NOL-EATER CLI verified examples"
QA_FILE = ROOT / "src/cli/qa_nodes.py"
QA_PIN = "703b6a5cae4a13d12d957f20496f791bf60e14508457a564d64b1e9ab75b0b99"
WORKFLOW_FILE = ROOT / "src/cli/workflow_reuse.py"
WORKFLOW_PIN = "bd6ee07c8c1fe909533b1f1568ef591b3693f3956a246348a333fcb85bf98c97"
QA_FILE = ROOT / "src/cli/qa_nodes.py"
QA_PIN = "703b6a5cae4a13d12d957f20496f791bf60e14508457a564d64b1e9ab75b0b99"
CPP_AUTOMATION_FILE = ROOT / "src/cli/automation_native_cpp.py"
CPP_AUTOMATION_PIN = "bb5c3d353c123085ebab3af0d329a25a2acb2094e74761eb2614e8eb9bce09bd"
RUST_AUTOMATION_FILE = ROOT / "src/cli/automation_native_rust.py"
RUST_AUTOMATION_PIN = "fc4be59e46f979dc1e6aa3db1596de432019ec41e23e65c362159cc98681dc43"
AUTOMATION_PINS = {
    "checked_primitives.py": "fa49a5eeee20baa59eb0e5b11d7bd21fdb39a6a8ae508564d5197277cd5374d5",
    "search_snapshot_query.py": "ab715d20823873535e70e5ddf6c6a280f9cbea28d76f91076a60651d2e9fa5bc",
    "patec_3way.py": "5a638c36604613adc308e227c36959fde89db05f6a0de0858a469588b809b6ca",
    "patec_v31_stage_nodes.py": "37808a30228747e56b5e6e5e62463743736e5659a4bc2aa9a20e4874d2958e10",
    "patec_v32_stage_nodes.py": "f3e34a1bacd437f1afac8fc1eab38392d518832cb452a5cad87adaa2ed98083e",
    "lod_media_nodes.py": "bb6568bb9f2fbd5b147a52a919be144eebfca319b3b469a20905939d67ced7fe",
    "agent_assignment_coverage.py": "e8393e21246b093594b5c4680f15f916484acea4e3a1467abd4addc7c08eeb05",
    "universe_resource_index.py": "e23bd85102f180533015f3e2beeca9d295308599bf5111348afbacb0b39c81e0",
    "qa_node_role_gate.py": "8351fbcb470f79b304b3a33398ed58602ba1388273e570910e711357d3825976",
    "agent_bridge.py": "f7478f3b744cc7555e28b67259f702c376ede5839fdc6d75ec1de0ccd7776005",
    "agent_implementation_evidence_gate.py": "0fbf09270b02315094da15bdb565ce54d7e7e276e87ac07c9241dd1613ccd3d9",
    "launch3_delivery_gate.py": "519eca95a713750fa13be8250d8d444425d98b684421c1f03c121e76ee260756",
    "agent_execution_dag.py": "29c407b67408933e01a60273868ba36e00bd7fb9e6cea54cdf7bd62dacc52e21",
    "agent_model_constellation.py": "15dbe748316771b169883a04b70df8905ba96ff77b15ef07552b2ce7dc944a4d",
    "repo_dag.py": "6aa69f38935a9b09adc6a5231168c26742b43686346af13979ec064fbc95a3dc",
    "repo_checkout_integrity.py": "3a31a28f41d629555d4d7523c7a3d0708af81cc8413283a6b525f748e2f2b88c",
    "git_push_transport.py": "1e584d420a5cac9124f0afaf5fa82c6f074ae6e7da2368a14d2de5261a2cb506",
    "plugin_manifest.py": "e6d46a38d3e87e841eb649e613e57bacd383c65e309fbc5485a9fa9a6fe6cd81",
    "dev_multilang_orchestrate.py": "1a4caf649fb5843da8a0dd62ad3cef3b5c21e6e85a6778190b756b5b8ba17b88",
    "agent_cli_probe.py": "970e563f8cf6af40e3ae6acbfaef7a8a6e6250b49d002ded1b24b08c91ba2c90",
    "notion_chat_room.py": "0c95a2c9682fe510b30c945b22d43d3e615b3cf1d5046e8534a05519cc428f55",
    "promo_idea_capture.py": "bf762db17aa2ff5264132c685efc968ecfabdde232e87c210771768838cb9268",
    "agent_cli_route.py": "76076f4f775ac958afec640e34662f0b8459adeeaae1afb688476b4dddcd5614",
    "automation_calendar_lead.py": "cb34f668a1b3632229aba45dfc25cc102dc8a20b33cd57c05d70dc8912439f1f",
    "automation_priority.py": "157b0657a92362780b6970723e2665128c3553805ba9f9f23480e10315da43fb",
    "automation_secondary.py": "fec696726f303cc738f232d12100d67585237cbfa3bb2e35395f99c27366df5c",
    "agent_dispatch_status.py": "67ed20d9eca7e17d7fffbcc77e2cd6bfc0d6b8db41153229df72af5e61dee58b",
    "agent_catalog_refresh.py": "8ceff9249bc94d3eb46e9d4ec56f8ffef8eeee8ce82e8fdcfdad4ee2a3ea02e3",
    "debug_node_replay.py": "d1b16b09a202df1476e8189b8b593d57016da355650f066080f14c702dc1bcee",
    "dev_test_selection.py": "00f37328fa8fed71a0c1e9be828b4b6a4c7ffb7a11b4cbd1b19100524c03888c",
    "repo_snapshot_delta.py": "e8516ce0f6c62f40633f3f5edb973ddaf8254db82e354db735eac8fb55b6035c",
    "launch_phase1.py": "79463594686f6a7f6bbab363d1af3669018074749db9b5040910b49dc4f5ab3f",
    "launch_phase2a.py": "ce0660f14a67d82c62caf063157f27db66f36297d20b76d9103bc160230b329c",
    "launch_phase2b.py": "688ad220df6b97472b8b840ad51a8fa2cf9b56941ec33bf1b118b10a53429b8b",
    "launch_eta_progress.py": "39219869ce02223cbc6df233b50e5897c02281b26d61c2b94a3645f82f60aeb6",
    "launch_meta_nudge.py": "fa7741f12aff1f2242abfd62bf9e7a1a54e487fd5a41a7827ea42e10fa8b6021",
    "launch_integration_gate.py": "d1cd7637e41561c3b2602dc55fe4f1cd640997ff5a7ea13d53decd2205fc31f3",
    "launch_native_pin_gate.py": "f90ba933cdf95b196fa84a6dd34e7f4ec6bcde4787b8edd1a2f4d0ac5fefc66d",
    "launch_qa_aggregate.py": "04850b831d0216d2471371227027725e8473520c740830b25b8e5d4c0ab1cd69",
    "community_reply.py": "d299a4c299ca72671bf1ab720ddc0b99daed29c117c971751b275a5b0fa66711",
    "launch_publish.py": "2d2328208e6c6a6fc4bb2e5883fd9e477e88f390d55a5e601727022643c2d881",
    "design_systems_nodes.py": "ce1405fa6e1bd8afb6c066918241f671542764c185b7bcd97fcf0044ce726efa",
    "agent_dispatch_lifecycle.py": "bb626379d31d46474e924e95fc6b304b1182cc85d5f1415a8a434b334646817d",
    "rust_module_graph.py": "e3c88b7bea50471ce3c89a8e7380018a65d0223c070f89ab40d139c9a6e95298",
    "ci_runner_observation.py": "dffe5e23f5d76413bc15e3d1e87d4e3147d11bfcfb9545e3cd9077185812c78e"
}

def automation_registry():
    return _automation_registry()

def _automation_registry(only_files=None):
    import types
    nodes={}; verified=[]
    # Verify every registered source before executing any module. Explicitly
    # resolve already loaded pinned sibling modules; never add an unpinned
    # directory to sys.path. Restore prior module bindings after registration.
    for name,pin in AUTOMATION_PINS.items():
        file=ROOT/"src"/"cli"/name
        try:
            if file.is_symlink() or not file.is_file(): fail("INTEGRITY","Cannot read pinned automation source")
            source=file.read_bytes().decode("utf-8").replace("\r\n","\n")
        except (OSError,UnicodeError):
            fail("INTEGRITY","Cannot read pinned automation source")
        if sha(source)!=pin: fail("INTEGRITY","Automation source SHA-256 mismatch")
        verified.append((name,pin,file,source))
    saved={}
    try:
        for name,pin,file,source in verified:
            if only_files is not None and name not in only_files:continue
            module=types.ModuleType(name.removesuffix(".py"))
            module.__file__=str(file)
            key=module.__name__
            saved[key]=(key in sys.modules,sys.modules.get(key))
            sys.modules[key]=module
            exec(compile(source,str(file),"exec"),module.__dict__)
            for node_id in module.IDS:
                if not isinstance(node_id,str) or not re.fullmatch(r"[a-z][a-z0-9_.-]{1,120}\.v1",node_id) or node_id in nodes: fail("INTEGRITY","Duplicate or invalid automation node ID")
                nodes[node_id]=(module,pin)
    finally:
        for key,(present,previous) in saved.items():
            if present:sys.modules[key]=previous
            else:sys.modules.pop(key,None)
    return nodes

def describe_automation(node_id,entry):
    module,pin=entry
    info={**module.describe(node_id),"id":node_id,"source_sha256":pin,"backend":"python-automation","extra_llm_calls":0}
    if node_id in PATEC_NATIVE_IDS:info["supported_backends"]=["python","rust","native-auto"]
    return info

def bounded_automation_input(data):
    stack=[(data,0)];count=0
    while stack:
        value,depth=stack.pop();count+=1
        if depth>30 or count>30000: fail("SCHEMA","Automation input too large")
        if isinstance(value,dict):
            if any(k in ("__proto__","prototype","constructor") for k in value): fail("SCHEMA","Forbidden field")
            stack.extend((x,depth+1) for x in value.values())
        elif isinstance(value,list): stack.extend((x,depth+1) for x in value)
        elif isinstance(value,str) and len(value)>32768: fail("SCHEMA","Automation string too large")
        elif type(value) in (int,float) and not math.isfinite(value): fail("SCHEMA","Non-finite automation value")

def qa_registry():
    import types
    try:
        source = QA_FILE.read_bytes().decode("utf-8").replace("\r\n", "\n")
    except (OSError,UnicodeError):
        fail("INTEGRITY","Cannot read pinned QA source")
    if sha(source) != QA_PIN:
        fail("INTEGRITY", "QA source SHA-256 mismatch")
    module = types.ModuleType("nol_qa")
    exec(compile(source,str(QA_FILE),"exec"),module.__dict__)
    return module



class CLIError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def fail(code, message):
    raise CLIError(code, message)


def sha(data):
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


def file_hash(file):
    return sha(file.read_bytes().decode("utf-8").replace("\r\n", "\n"))


def registry():
    try:
        entries = []
        for directory in ("engine", "universe"):
            for file in sorted((ROOT / "src" / directory).iterdir()):
                if file.suffix in (".js", ".mjs", ".cjs"):
                    entries.append("src/" + directory + "/" + file.name + "\0" + file_hash(file) + "\n")
        if sha("".join(entries)) != CORE_PIN:
            fail("INTEGRITY", "Pinned execution core SHA-256 mismatch")
        file = ROOT / "src/cli/registry.json"
        if file_hash(file) != PIN:
            fail("INTEGRITY", "Pinned registry SHA-256 mismatch")
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        fail("INTEGRITY", "Cannot verify pinned registry/core: " + str(exc))
    if data.get("format") != "nol-cli-registry/1" or not isinstance(data.get("nodes"), list):
        fail("INTEGRITY", "Invalid registry format")
    ids = set()
    for node in data["nodes"]:
        ident = node.get("id")
        if not isinstance(ident, str) or not re.fullmatch(r"demo\.[a-z_]+\.v1", ident) or ident in ids:
            fail("INTEGRITY", "Invalid node ID")
        ids.add(ident)
        if any(node.get("capabilities", {}).values()):
            fail("INTEGRITY", "Node requires forbidden capabilities")
        if not isinstance(node.get("source"), str) or not isinstance(node.get("inputSource"), str):
            fail("INTEGRITY", "Missing pinned source")
    return data["nodes"]


def get(node_id):
    for node in registry():
        if node["id"] == node_id:
            return node
    fail("UNKNOWN_NODE", "Node is not in the pinned registry")


def describe(node):
    return dict(id=node["id"], name=node["name"], description=node["description"],
                universe=UNIVERSE, version=node["version"], ports=node["ports"],
                contracts=dict(input=node["ports"]["input"], output=node["ports"]["output"]),
                source_sha256=sha(node["source"]), capabilities=node["capabilities"])


def number_text(value):
    """Canonical binary64 shortest decimal, using JS JSON number formatting thresholds."""
    if value == 0:
        return "0"
    if not math.isfinite(value):
        fail("RESULT", "Result is not a finite number")
    sign = "-" if value < 0 else ""
    text = repr(abs(value))
    mantissa, _, exp = text.partition("e")
    exponent = int(exp or "0")
    whole, _, fraction = mantissa.partition(".")
    digits = (whole + fraction).lstrip("0")
    point = len(whole) + exponent - (len(whole + fraction) - len((whole + fraction).lstrip("0")))
    digits = digits.rstrip("0")
    if -5 <= point <= 21:
        if point <= 0:
            return sign + "0." + "0" * (-point) + digits
        if point >= len(digits):
            return sign + digits + "0" * (point - len(digits))
        return sign + digits[:point] + "." + digits[point:]
    exp = point - 1
    return sign + digits[0] + ("." + digits[1:] if len(digits) > 1 else "") + "e" + ("+" if exp >= 0 else "-") + str(abs(exp))


def native_arithmetic(backend, op, value, operand):
    path = ROOT / "src" / "cli" / "native"
    program = path / "bin" / ("nol_" + backend + (".exe" if os.name == "nt" else ""))
    source = path / ("nol_rust.rs" if backend == "rust" else "nol_cpp.cpp")
    if not program.is_file():
        fail("UNSUPPORTED", f"{backend} backend not built; use python3 build_native.py {backend}")
    try:
        manifest = json.loads((path / "bin" / (backend + ".json")).read_text(encoding="utf-8"))
        if manifest != {"source_sha256": sha(source.read_bytes()), "binary_sha256": sha(program.read_bytes())}:
            fail("INTEGRITY", "Native source/binary manifest mismatch")
        reply = subprocess.run([str(program), op, struct.pack(">d",value).hex(), struct.pack(">d",operand).hex()],
                               capture_output=True, text=True, timeout=5, check=False, shell=False)
        if reply.returncode != 0:
            fail("EXECUTION", "Native execution failed: finite numeric result required")
        text = reply.stdout.strip()
        if not re.fullmatch(r"[0-9a-f]{16}", text):
            fail("EXECUTION", "Malformed native result")
        return struct.unpack(">d", bytes.fromhex(text))[0]
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        fail("EXECUTION", "Native backend unavailable or invalid: " + str(exc))


def run_rust_automation(node_id,data):
    import types
    try:
        if RUST_AUTOMATION_FILE.is_symlink(): fail("INTEGRITY","Native adapter path is not trusted")
        source=RUST_AUTOMATION_FILE.read_bytes().decode("utf-8").replace("\r\n","\n")
    except (OSError,UnicodeError):
        fail("INTEGRITY","Cannot read pinned Rust automation adapter")
    if sha(source)!=RUST_AUTOMATION_PIN:
        fail("INTEGRITY","Pinned Rust automation adapter SHA-256 mismatch")
    module=types.ModuleType("nol_rust_automation")
    module.__file__=str(RUST_AUTOMATION_FILE)
    exec(compile(source,str(RUST_AUTOMATION_FILE),"exec"),module.__dict__)
    try:
        return module.run(node_id,data)
    except module.RustAutomationError as exc:
        fail(exc.code,str(exc))



def run_cpp_automation(node_id,data):
    import types
    try:
        if CPP_AUTOMATION_FILE.is_symlink(): fail("INTEGRITY","Native adapter path is not trusted")
        source=CPP_AUTOMATION_FILE.read_bytes().decode("utf-8").replace("\r\n","\n")
    except (OSError,UnicodeError):
        fail("INTEGRITY","Cannot read pinned C++ adapter")
    if sha(source)!=CPP_AUTOMATION_PIN:
        fail("INTEGRITY","Pinned C++ automation adapter mismatch")
    module=types.ModuleType("nol_cpp_automation")
    module.__file__=str(CPP_AUTOMATION_FILE)
    exec(compile(source,str(CPP_AUTOMATION_FILE),"exec"),module.__dict__)
    try:
        return module.run(node_id,data)
    except module.CppAutomationError as exc:
        fail(exc.code,str(exc))

PATEC_NATIVE_ADAPTER_PIN="035b29f52f1feef8bec5b505f9386464fea7ebc48a2c9088ede04eb8c4adba4b"
PATEC_NATIVE_LOCK_PIN="081d795440e4505eb1b0a8551e255cd09a846d032e6be71348e5602e19988e72"
PATEC_NATIVE_IDS={"p_bench.patec_3way.v1",*(f"p_bench.{x}_extract.v1" for x in ("lead","notice","mail","quote"))}
def run_patec_native(node_id,data,entry,backend):
    adapter,_=_load_patec_adapter()
    start=time.perf_counter()
    ref,pin=entry
    try:
        value,receipt=adapter.run(node_id,data,pin,PATEC_NATIVE_LOCK_PIN,backend)
    except adapter.NativeIntegrity as exc:fail("INTEGRITY",str(exc))
    except adapter.NativeUnavailable as exc:
        if backend!="native-auto":fail("EXECUTION",str(exc))
        try:value=ref.run(node_id,data)
        except (ValueError,TypeError,OverflowError,KeyError):fail("SCHEMA","Invalid PATEC input")
        receipt={"requested_backend":backend,"actual_backend":"python-automation","fallback_reason":str(exc),"reference_source_sha256":pin}
    except (ValueError,TypeError,OverflowError,KeyError):fail("SCHEMA","Invalid PATEC input")
    receipt["requested_backend"]=backend
    canonical=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
    return dict(node_id=node_id,result={"type":"object","value":value},result_sha256=sha(canonical),duration_ms=round((time.perf_counter()-start)*1000,3),backend=receipt["actual_backend"],native_receipt=receipt,extra_llm_calls=0)

PATEC_BATCH_MAX = 10000
_patec_adapter_gate = threading.Lock()

def _snapshot_raw_pins(pin_map):
    snap = []
    sources = {}
    for path_obj, expected_lf_sha in sorted(pin_map.items(), key=lambda kv: str(kv[0])):
        if path_obj.is_symlink() or not path_obj.is_file():
            fail("INTEGRITY", "Cannot read pinned automation source")
        try:
            raw = path_obj.read_bytes()
            text = raw.decode("utf-8").replace("\r\n", "\n")
        except (OSError, UnicodeError):
            fail("INTEGRITY", "Cannot read pinned automation source")
        if sha(text) != expected_lf_sha:
            fail("INTEGRITY", "Automation source SHA-256 mismatch")
        snap.append((path_obj, hashlib.sha256(raw).hexdigest(), len(raw)))
        sources[path_obj] = text
    return tuple(snap), sources

def _recheck_raw_pins(snapshot):
    for path_obj, expected_raw_sha, expected_size in snapshot:
        if path_obj.is_symlink() or not path_obj.is_file():
            fail("INTEGRITY", "Pinned automation source unavailable after batch")
        try:
            raw = path_obj.read_bytes()
        except OSError:
            fail("INTEGRITY", "Pinned automation source unreadable after batch")
        if len(raw) != expected_size or hashlib.sha256(raw).hexdigest() != expected_raw_sha:
            fail("INTEGRITY", "Pinned automation source changed during batch")

def _load_patec_adapter(verified_source=None):
    import types
    file = ROOT / "src/cli/patec_native_dispatch.py"
    if verified_source is None:
        try:
            if file.is_symlink() or not file.is_file():
                fail("INTEGRITY", "Native adapter path is not trusted")
            verified_source = file.read_bytes().decode("utf8").replace("\r\n", "\n")
        except (OSError, UnicodeError):
            fail("INTEGRITY", "Cannot read pinned PATEC adapter")
    source = verified_source
    source_pin = sha(source)
    if source_pin != PATEC_NATIVE_ADAPTER_PIN:
        fail("INTEGRITY", "Native adapter SHA mismatch")
    global _patec_adapter, _patec_adapter_pin
    with _patec_adapter_gate:
        if "_patec_adapter" not in globals() or _patec_adapter_pin != source_pin:
            old=globals().get("_patec_adapter")
            if old is not None: old.close()
            module=types.ModuleType("nol_patec_native")
            module.__file__=str(file)
            exec(compile(source,str(file),"exec"),module.__dict__)
            _patec_adapter=module
            _patec_adapter_pin=source_pin
        return _patec_adapter,file


def _validate_patec_batch_items(node_id, items):
    if not isinstance(items, list) or not (1 <= len(items) <= PATEC_BATCH_MAX):
        fail("SCHEMA", "PATEC batch input must be a nonempty list of at most 10000 items")
    req_keys = {"task", "text"} if node_id == "p_bench.patec_3way.v1" else {"text"}
    for item in items:
        bounded_automation_input(item)
        if not isinstance(item, dict) or set(item) != req_keys:
            fail("SCHEMA", "Invalid PATEC batch item schema")

def _load_patec_ref(sources, tracked):
    import types
    ref_file = ROOT / "src/cli/patec_3way.py"
    pin = tracked[ref_file]
    ref = types.ModuleType("nol_patec_standalone_reference")
    ref.__file__ = str(ref_file)
    exec(compile(sources[ref_file], str(ref_file), "exec"), ref.__dict__)
    if set(ref.IDS) != PATEC_NATIVE_IDS or len(ref.IDS) != len(PATEC_NATIVE_IDS):
        fail("INTEGRITY", "PATEC node snapshot identity mismatch")
    return ref, pin

def _normalize_patec_single_input(node_id, data):
    # All non-string task/text values have the same deterministic HOLD contract.
    # Bounded validation has already checked every original nested value.
    req_keys = {"task", "text"} if node_id == "p_bench.patec_3way.v1" else {"text"}
    if not isinstance(data, dict) or set(data) != req_keys:
        fail("SCHEMA", "Invalid bounded automation input")
    return {k: str(data[k]) if isinstance(data[k],str) else None for k in req_keys}

def _patec_single_envelope(node_id, value, actual_backend, start, receipt=None):
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    env = dict(
        node_id=node_id,
        result={"type": "object", "value": value},
        result_sha256=sha(canonical),
        duration_ms=round((time.perf_counter() - start) * 1000, 3),
        backend=actual_backend,
        extra_llm_calls=0,
    )
    if receipt is not None:
        clean_receipt = {k: v for k, v in receipt.items() if k != "batch_size"}
        env["native_receipt"] = clean_receipt
    return env

def run_patec_single(node_id, data, backend):
    # Public five-ID PATEC single-record fast path for ('python', 'rust', 'native-auto').
    # Leaves 'cpp' untouched on the legacy automation_registry() path.
    start = time.perf_counter()
    bounded_automation_input(data)
    norm_data = _normalize_patec_single_input(node_id, data)
    tracked = {ROOT / "src" / "cli" / name: pin for name, pin in AUTOMATION_PINS.items()}
    if backend != "python":
        tracked[ROOT / "src/cli/patec_native_dispatch.py"] = PATEC_NATIVE_ADAPTER_PIN
    snap, sources = _snapshot_raw_pins(tracked)
    ref, pin = _load_patec_ref(sources, tracked)

    if backend == "python":
        try:
            value = ref.run(node_id, norm_data)
            env = _patec_single_envelope(node_id, value, "python-automation", start, receipt=None)
        except (ValueError, TypeError, OverflowError, RecursionError, KeyError):
            fail("SCHEMA", "Invalid bounded automation input")
        _recheck_raw_pins(snap)
        env["duration_ms"] = round((time.perf_counter() - start) * 1000, 3)
        return env

    # backend in ('rust', 'native-auto'): load fresh verified adapter bytes (no unverified cached module)
    # Note: execute adapter directly from verified `sources` bytes into an isolated module instance
    # or verify _load_patec_adapter against `sources` while guaranteeing exact verified bytes.
    adapter, _ = _load_patec_adapter(sources[ROOT / "src/cli/patec_native_dispatch.py"])
    try:
        native_snap = adapter.snapshot_native_pins(pin, PATEC_NATIVE_LOCK_PIN)
        try:
            # Keep the same verified native engine context through output
            # hashing and final raw-pin checks, including its private DLL.
            with adapter.VerifiedNativeBatch(node_id,pin,PATEC_NATIVE_LOCK_PIN,backend) as batch:
                values,receipt=batch.run_batch([norm_data])
                receipt["requested_backend"]=backend
                env=_patec_single_envelope(node_id,values[0],receipt["actual_backend"],start,receipt=receipt)
                batch._recheck_snapshot()
                _recheck_raw_pins(snap)
                adapter.recheck_native_pins(native_snap)
                env["duration_ms"]=round((time.perf_counter()-start)*1000,3)
                return env
        except adapter.NativeUnavailable as exc:
            if backend != "native-auto":
                fail("EXECUTION", str(exc))
            try:
                value = ref.run(node_id, norm_data)
            except (ValueError, TypeError, OverflowError, RecursionError, KeyError):
                fail("SCHEMA", "Invalid PATEC input")
            receipt = {
                "requested_backend": backend,
                "actual_backend": "python-automation",
                "fallback_reason": str(exc),
                "reference_source_sha256": pin,
            }
            env = _patec_single_envelope(node_id, value, receipt["actual_backend"], start, receipt=receipt)
            _recheck_raw_pins(snap)
            adapter.recheck_native_pins(native_snap)
            env["duration_ms"] = round((time.perf_counter() - start) * 1000, 3)
            return env
    except adapter.NativeIntegrity as exc:
        fail("INTEGRITY", str(exc))
    except (ValueError, TypeError, OverflowError, KeyError):
        fail("SCHEMA", "Invalid PATEC input")

def _patec_batch_envelope(node_id, values, receipt, start):
    rows = []
    aggregate = hashlib.sha256()
    # Cache immutable canonical bytes only for exact plain label dictionaries.
    # Every returned row keeps its own value identity and aggregate occurrence.
    # The cache lives for one verified batch; pins, schema, and rechecks remain unchanged.
    label_receipts = {}
    for value in values:
        label = value.get("label") if (type(value) is dict and len(value) == 1 and
            type(next(iter(value))) is str) else None
        cacheable = type(label) is str
        hit = label_receipts.get(label) if cacheable else None
        if hit is None:
            canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
            raw = canonical.encode("utf8")
            result_sha = hashlib.sha256(raw).hexdigest()
            if cacheable:
                label_receipts[label] = (raw, result_sha)
        else:
            raw, result_sha = hit
        aggregate.update(raw + b"\n")
        rows.append({"result": {"type": "object", "value": value}, "result_sha256": result_sha})
    return dict(node_id=node_id, rows=rows, count=len(rows), result_sha256=aggregate.hexdigest(),
                duration_ms=round((time.perf_counter()-start)*1000,3), backend=receipt["actual_backend"],
                native_receipt=receipt, extra_llm_calls=0)

def run_patec_batch(node_id, items, backend=None):
    start = time.perf_counter()
    if backend is None:
        backend = "native-auto" if node_id == "p_bench.patec_3way.v1" else "python"
    if backend not in ("python", "rust", "native-auto"):
        fail("UNSUPPORTED", "Unknown backend")
    if node_id not in PATEC_NATIVE_IDS:
        fail("UNSUPPORTED", "Batch mode only supports PATEC nodes")
    _validate_patec_batch_items(node_id,items)
    try:
        raw = json.dumps(items, ensure_ascii=False, separators=(",",":"), allow_nan=False)
        if len(raw.encode("utf8","backslashreplace")) > 2_000_000:
            fail("SCHEMA","Batch input too large")
        items = json.loads(raw)
    except (ValueError, TypeError, OverflowError, RecursionError, RuntimeError):
        fail("SCHEMA","Invalid PATEC batch input")
    _validate_patec_batch_items(node_id,items)
    tracked = {ROOT / "src" / "cli" / name: pin for name,pin in AUTOMATION_PINS.items()}
    if backend != "python":
        tracked[ROOT / "src/cli/patec_native_dispatch.py"] = PATEC_NATIVE_ADAPTER_PIN
    snap,sources = _snapshot_raw_pins(tracked)
    # Verify all pins but execute only the exact standalone PATEC source.
    ref,pin=_load_patec_ref(sources,tracked)
    def python_values():
        try:
            return [ref.run(node_id,item) for item in items]
        except (ValueError,TypeError,OverflowError,RecursionError,KeyError):
            fail("SCHEMA","Invalid PATEC batch input")
    if backend == "python":
        values=python_values()
        receipt={"requested_backend":backend,"actual_backend":"python-automation",
                 "fallback_reason":None,"reference_source_sha256":pin,"batch_size":len(items)}
        envelope=_patec_batch_envelope(node_id,values,receipt,start)
        _recheck_raw_pins(snap)
        envelope["duration_ms"]=round((time.perf_counter()-start)*1000,3)
        return envelope
    adapter,_ = _load_patec_adapter(sources[ROOT/"src/cli/patec_native_dispatch.py"])
    try:
        native_snap=adapter.snapshot_native_pins(pin,PATEC_NATIVE_LOCK_PIN)
        try:
            with adapter.VerifiedNativeBatch(node_id,pin,PATEC_NATIVE_LOCK_PIN,backend) as batch:
                values,receipt=batch.run_batch(items)
                envelope=_patec_batch_envelope(node_id,values,receipt,start)
                batch._recheck_snapshot()
                _recheck_raw_pins(snap)
                adapter.recheck_native_pins(native_snap)
                envelope["duration_ms"]=round((time.perf_counter()-start)*1000,3)
                return envelope
        except adapter.NativeUnavailable as exc:
            if backend != "native-auto": fail("EXECUTION",str(exc))
            values=python_values()
            receipt={"requested_backend":backend,"actual_backend":"python-automation",
                     "fallback_reason":str(exc),"reference_source_sha256":pin,"batch_size":len(items)}
            envelope=_patec_batch_envelope(node_id,values,receipt,start)
            _recheck_raw_pins(snap)
            adapter.recheck_native_pins(native_snap)
            envelope["duration_ms"]=round((time.perf_counter()-start)*1000,3)
            return envelope
    except adapter.NativeIntegrity as exc: fail("INTEGRITY",str(exc))
    except (ValueError,TypeError,OverflowError,KeyError): fail("SCHEMA","Invalid PATEC batch input")


def run(node_id, data, backend=None):
    if backend is None:backend="native-auto" if node_id=="p_bench.patec_3way.v1" else "python"
    if backend not in ("python", "rust", "cpp","native-auto"):
        fail("UNSUPPORTED", "Unknown backend")
    if not node_id.startswith("demo."):
        if node_id in PATEC_NATIVE_IDS and backend in ("python","rust","native-auto"):
            return run_patec_single(node_id,data,backend)
        automation=automation_registry()
        if node_id in automation:
            bounded_automation_input(data)
            if backend=="cpp": return run_cpp_automation(node_id,data)
            if backend=="rust": return run_rust_automation(node_id,data)
            if backend!="python": fail("UNSUPPORTED","Requested automation backend is unavailable")
            start=time.perf_counter()
            try:
                result=automation[node_id][0].run(node_id,data)
                canonical=json.dumps(result,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
            except (ValueError,TypeError,OverflowError,RecursionError,KeyError):
                fail("SCHEMA","Invalid bounded automation input")
            return dict(node_id=node_id,result={"type":"object","value":result},result_sha256=sha(canonical),duration_ms=round((time.perf_counter()-start)*1000,3),backend="python-automation",extra_llm_calls=0)
        qa = qa_registry()
        if node_id not in qa.IDS:
            fail("UNKNOWN_NODE", "Node is not in pinned registries")
        if backend != "python":
            fail("UNSUPPORTED", "QA nodes support only Python")
        start=time.perf_counter()
        try:
            result=qa.run(node_id,data)
        except (ValueError,TypeError,OverflowError,RecursionError) as exc:
            fail("SCHEMA",str(exc))
        canonical=json.dumps(result,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
        return dict(node_id=node_id,result={"type":"object","value":result},result_sha256=sha(canonical),
                    duration_ms=round((time.perf_counter()-start)*1000,3),backend="python-qa",extra_llm_calls=0)
    if backend=="native-auto":fail("UNSUPPORTED","native-auto only supports PATEC nodes")
    node = get(node_id)
    if not isinstance(data, dict):
        fail("SCHEMA", "Input must be an object")
    if set(data) != {"version", "value"}:
        fail("SCHEMA", "Input requires only version and value")
    if data["version"] != node["version"]:
        fail("VERSION", "Input version does not match the pinned contract")
    value = data["value"]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        fail("SCHEMA", "Value must be a finite number")
    try:
        value = float(value)
    except OverflowError:
        fail("SCHEMA", "Value must be a finite number")
    if not math.isfinite(value):
        fail("SCHEMA", "Value must be a finite number")
    # Interpret source, not node names or canned results. Only the declared
    # ingress and an arithmetic expression from the SHA-pinned registry are supported.
    if node["inputSource"] != "// @nol-out scalar@1.0.0\nreturn input.value":
        fail("UNSUPPORTED", "Unsupported ingress source")
    match = re.fullmatch(r"// @nol-in scalar@\^1\.0\.0\n// @nol-out scalar@1\.0\.0\nreturn input ([+*]) ([0-9]+)", node["source"])
    if not match or node["ports"] != {"input": "scalar@^1.0.0", "output": "scalar@1.0.0"}:
        fail("UNSUPPORTED", "Unsupported pinned source or port contract")
    start = time.perf_counter()
    operand = float(match.group(2))
    if backend == "python":
        result = value + operand if match.group(1) == "+" else value * operand
    else:
        result = native_arithmetic(backend, match.group(1), value, operand)
    if not math.isfinite(result):
        fail("EXECUTION", "Execution failed: finite numeric result required")
    duration = round((time.perf_counter() - start) * 1000, 3)
    canonical = number_text(result)
    return dict(node_id=node_id, result=dict(type="number", value=result),
                result_sha256=sha(canonical), duration_ms=duration,
                backend=backend + "-pinned", extra_llm_calls=0)


CHECKED_PRIMITIVE_IDS = frozenset({"primitive.u32_compare.v1","primitive.u32_increment.v1","primitive.u32_multiply.v1","primitive.order_select_text.v1"})

def parse_json(value, *, exact_int=False):
    def reject_constant(_):
        raise ValueError("Non-JSON constant")
    def unique_keys(pairs):
        result={}
        for key,item in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key]=item
        return result
    try:
        if len(value)>2_000_000: raise ValueError('Input too large')
        return json.loads(value, parse_int=int if exact_int else float, parse_float=float, parse_constant=reject_constant, object_pairs_hook=unique_keys)
    except ValueError:
        fail("JSON", "Input must be valid JSON")


def workflow_resolve(meta, requested_id="auto"):
    import types
    try:
        source=WORKFLOW_FILE.read_bytes().decode("utf-8").replace("\r\n","\n")
    except (OSError,UnicodeError):
        fail("INTEGRITY","Cannot read pinned workflow source")
    if sha(source)!=WORKFLOW_PIN:
        fail("INTEGRITY","Pinned workflow routing source SHA-256 mismatch")
    module=types.ModuleType("nol_workflow")
    exec(compile(source,str(WORKFLOW_FILE),"exec"),module.__dict__)
    # Existing registry and QA source pins must both verify before resolution.
    # Integration may add new verified registry IDs here only after source pin validation.
    demos=registry(); qa=qa_registry(); automation=automation_registry()
    verified_ids={node["id"] for node in demos} | set(qa.IDS) | set(automation)
    candidate=meta.get("candidate") if isinstance(meta,dict) else None
    if isinstance(meta,dict) and "candidate" in meta:
        meta={k:v for k,v in meta.items() if k!="candidate"}
        if candidate is None: fail("WORKFLOW_SCHEMA","Semantic candidate must be an object")
    catalog=[]
    if candidate is not None:
        descriptions={n["id"]:n for n in demos}
        descriptions.update({i:qa.describe(i) for i in qa.IDS})
        descriptions.update({i:describe_automation(i,e) for i,e in automation.items()})
        for i in sorted(verified_ids):
            n=descriptions[i]; ports=n.get("ports",{})
            descriptor={"id":i,"name":str(n.get("name") or i.rsplit(".",1)[0])[:128],
                        "tags":[t for t in i.split(".")[:-1]][:16],
                        "description":str(n.get("description") or n.get("role") or "")[:1024]}
            for direction in ("input","output"):
                contract=ports.get(direction) if isinstance(ports,dict) else None
                if isinstance(contract,str) and contract:
                    descriptor[direction+"_signature"]="sha256:"+sha(contract)
            catalog.append(descriptor)
    try:
        return module.resolve_workflow(meta,verified_ids,requested_id,candidate,catalog)
    except module.WorkflowError as exc:
        fail(exc.code,str(exc))


def run_with_workflow(node_id,data,backend,workflow):
    if backend not in ("python","rust","cpp"):
        fail("UNSUPPORTED","Unknown backend")
    resolution=workflow_resolve(workflow,node_id)
    if resolution["node_id"] is None:
        return dict(status="SEMANTIC_REVIEW_REQUIRED" if resolution["route"]=="SEMANTIC_REVIEW_REQUIRED" else "BUILD_REQUIRED",result=None,node_suggestion=resolution["node_suggestion"],
                    workflow_resolution=resolution,extra_llm_calls=0)
    result=run(resolution["node_id"],data,backend)
    return {**result,"node_suggestion":None,"workflow_resolution":resolution}



def plugin_host_command(args):
    """Local host execution is explicit and never a pure graph operation."""
    host = ROOT / "src/cli/plugin_host.py"
    if host.is_symlink() or not host.is_file() or sha(host.read_bytes()) != "e31ba4968e875db55941fc877179245d209735c70933af224df8cb5923f6a25c":
        fail("INTEGRITY", "Pinned plugin host unavailable or changed; use an extracted trusted checkout")
    rest = list(args[1:])
    if args[0] == "install":
        if len(rest) < 2 or rest[0] != "--state-dir":
            fail("USAGE", "nol install --state-dir DIR --manifest FILE --pin SHA --trust-unsigned-local --grant TOOL")
        rest[2:2] = ["attach"]
    return subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(host), *rest], check=False).returncode



# Additive locked NOL @R reference language. Existing @G/VM/native and run ABI stay unchanged.
NOL_REF_PINS = {'nol_ref_parser': 'af90611fcef5c67f790a23a8d62a87eb8fcf9c227e380c53874f40383b6c38df', 'nol_ref_catalog': '44af2926cb07409302a36b4d58e4b7eabc9e007e283340c356a0a92181cd142b', 'nol_ref_parallel': '0e3bf34caec8c3b4d1b54290f56d671d33053dab9061c9f9964b1c68b43769c4', 'nol_ref_runtime': '55644ef595ddd470902fd055a0c1d8d4f94577d534ac638bd59f1cf2ff9068f2', 'nol_ref_sealed': 'c88a5558170386bf657eefd4fa4107b2301f748b3e7937d3e1e0bef86204a45d', 'nol_ref_registry': '31727dbf640b00c60375f2bb4faa24cda990ddb9e80b939c33159bd41f761c0e'}
_REF_LOCK=threading.RLock()
_REF_VERIFIED_MODULES=None
def ref_modules():
    with _REF_LOCK:return _ref_modules_locked()

def _ref_modules_locked():
    import types
    global _REF_VERIFIED_MODULES
    package="_nol_verified_reference"
    verified=[]
    for name,pin in NOL_REF_PINS.items():
        file=ROOT/"src"/"cli"/(name+".py")
        if file.is_symlink() or not file.is_file():fail("INTEGRITY","Reference compiler source missing")
        text=file.read_bytes().decode("utf-8").replace("\r\n","\n")
        if sha(text)!=pin:fail("INTEGRITY","Reference compiler source SHA mismatch")
        verified.append((name,file,text))
    if _REF_VERIFIED_MODULES is not None:
        if any(sys.modules.get(package+"."+name) is not mod for name,mod in _REF_VERIFIED_MODULES.items()):fail("INTEGRITY","Reference module identity changed")
        return dict(_REF_VERIFIED_MODULES)
    pkg=types.ModuleType(package);pkg.__path__=[];sys.modules[package]=pkg
    result={}
    for name,file,text in verified:
        full=package+"."+name;m=types.ModuleType(full);m.__file__=str(file);m.__package__=package
        sys.modules[full]=m;exec(compile(text,str(file),"exec"),m.__dict__);result[name]=m
    _REF_VERIFIED_MODULES=result
    return dict(result)

def ref_analyze(text):
    with _REF_LOCK:return _ref_analyze_locked(text)

def _ref_analyze_locked(text):
    modules=ref_modules();parser=modules["nol_ref_parser"]
    try:
        cat=modules["nol_ref_catalog"].catalog(automation_registry())
        g=parser.compile_source(text,cat);formatted=parser.format_graph(g)
        if parser.compile_source(formatted,cat)!=g:fail("INTEGRITY","Reference formatter changed graph")
        return {"status":"COMPILED","graph":g,"formatted_source":formatted,"graph_sha256":g["graph_sha256"],"runtime_llm_calls":0}
    except parser.NolDiagnostic as e:
        return {"status":"HOLD","error":{"code":e.code,"message":e.message,"line":e.line,"column":e.column},"runtime_llm_calls":0}

def ref_session_runner(loaded, allowed):
    # Registry already verified each source before compiling this immutable session.
    # Compare exact source bytes again at the graph boundary; no reusable filesystem
    # proof from stat/mtime, and no repeated module import on each deterministic leaf.
    def verify():
        seen=set()
        for node_id in allowed:
            module,pin=loaded[node_id];file=Path(module.__file__)
            if (file,pin) in seen:continue
            seen.add((file,pin))
            if file.is_symlink() or not file.is_file() or sha(file.read_bytes().decode('utf-8').replace('\r\n','\n'))!=pin:
                fail('INTEGRITY','Reference leaf source SHA mismatch')
    def execute(node_id, data):
        if node_id not in allowed:fail('UNSUPPORTED','Unknown reference session leaf')
        bounded_automation_input(data)
        start=time.perf_counter()
        try:
            value=loaded[node_id][0].run(node_id,data)
            canonical=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
        except (ValueError,TypeError,OverflowError,RecursionError,KeyError):
            fail('SCHEMA','Invalid bounded automation input')
        return dict(node_id=node_id,result={'type':'object','value':value},result_sha256=sha(canonical),duration_ms=round((time.perf_counter()-start)*1000,3),backend='python-automation-reference-session',extra_llm_calls=0)
    verify()
    return execute,verify

def ref_proof_session():
    """Fresh built-in source-pinned proof runner; no caller callbacks are trusted."""
    loaded=automation_registry()
    cat=ref_modules()["nol_ref_catalog"].catalog(loaded)
    execute,verify=ref_session_runner(loaded,cat)
    return cat,execute,verify

def ref_parallel_execute_node(node_id, payload):
    modules=ref_modules();runtime=modules['nol_ref_runtime']
    if node_id not in modules['nol_ref_catalog'].PORTS:fail('UNSUPPORTED','Unknown parallel reference leaf')
    raw=runtime._encode(payload)
    if len(raw)>2_000_000:fail('SCHEMA','Reference leaf input too large')
    p=subprocess.run([sys.executable,'-B',str(ROOT/'nol.py'),'ref-leaf',node_id],input=raw,capture_output=True,timeout=30,shell=False)
    if p.returncode or len(p.stdout)>4*1024*1024:fail('INTEGRITY','Parallel reference leaf failed')
    result=runtime._decode(p.stdout)
    if result.get('node_id')!=node_id or result.get('extra_llm_calls')!=0:fail('INTEGRITY','Parallel leaf receipt mismatch')
    return result

def ref_leaf(args):
    modules=ref_modules();runtime=modules['nol_ref_runtime']
    if len(args)!=1 or args[0] not in modules['nol_ref_catalog'].PORTS:fail('UNSUPPORTED','Unknown parallel reference leaf')
    raw=sys.stdin.buffer.read(2_000_001)
    if len(raw)>2_000_000:fail('SCHEMA','Reference leaf input too large')
    return run(args[0],runtime._decode(raw))

NOL_COMPOSER_PINS = {'nol_ref_composer': '69c2be0d65a07bc6a6f288ce63065b929c54d03e63936c34d3be7d779eb69324', 'nol_ref_composer_host': 'a860ab26302f9397965223f2c4d7609a998f15b58fa21dfb5a79dabc5f7a1878', 'nol_composer_selected_count': 'af471e0e05dd37e8eaac803f0258c4e6f547e262feef3a555ce9b22819387949'}
def ref_compose_session():
    """Load the verified catalog once. Each fresh graph still verifies source boundaries."""
    import types
    modules=ref_modules();parser=modules["nol_ref_parser"]
    def verify_composer():
        for name,pin in NOL_COMPOSER_PINS.items():
            f=ROOT/"src"/"cli"/(name+".py")
            if f.is_symlink() or not f.is_file() or sha(f.read_bytes().decode("utf8").replace("\r\n","\n"))!=pin:fail("INTEGRITY","First-build composer source SHA mismatch")
    verify_composer();loaded_composer={}
    for name,pin in NOL_COMPOSER_PINS.items():
        path=ROOT/"src"/"cli"/(name+".py");text=path.read_bytes().decode("utf8").replace("\r\n","\n")
        if sha(text)!=pin:fail("INTEGRITY","First-build composer source changed")
        module=types.ModuleType("_nol_verified_composer."+name);module.__file__=str(path)
        exec(compile(text,str(path),"exec"),module.__dict__);loaded_composer[name]=module
    # The exact pin manifest below was fully inventoried (90 distinct IDs), so
    # only reviewed eligible sources + their audited dependency need importing.
    # Every source byte is still checked before any execution. Changed manifests
    # use full registration (including duplicate-ID validation), not stale metadata.
    pin_manifest_sha=sha(json.dumps(AUTOMATION_PINS,sort_keys=True,separators=(",",":")))
    certified_manifest="0509475ec77c56211ef9672e18c4e46a2cd59b0187653018f12ac3dadabb71c5"
    catalog_module=modules["nol_ref_catalog"]
    selected_files={v[0]+".py" for v in (*catalog_module.BASE_PINS.values(),*catalog_module.ADAPTERS.values())}|{"launch_phase2a.py"}
    selective=pin_manifest_sha==certified_manifest
    loaded=_automation_registry(selected_files) if selective else automation_registry();cat=catalog_module.catalog(loaded)
    runner,verify=ref_session_runner(loaded,cat)
    def verify_dependency():
        if sha(json.dumps(AUTOMATION_PINS,sort_keys=True,separators=(",",":")))!=pin_manifest_sha:fail("INTEGRITY","Composer automation pin manifest changed")
        f=ROOT/"src/cli/launch_phase2a.py"
        if f.is_symlink() or not f.is_file() or sha(f.read_bytes().decode("utf8").replace("\r\n","\n"))!=AUTOMATION_PINS["launch_phase2a.py"]:fail("INTEGRITY","Composer leaf dependency source SHA mismatch")
    verify_dependency()
    roles=loaded_composer["nol_ref_composer"].ROLE_BINDINGS
    contract_sha=sha(json.dumps([cat,roles],sort_keys=True,separators=(",",":")))
    def execute(action,request):
        try:
            ref_modules();verify_composer();verify();verify_dependency()
            if sha(json.dumps([cat,roles],sort_keys=True,separators=(",",":")))!=contract_sha:fail("INTEGRITY","Composer session contract changed")
            raw=modules["nol_ref_runtime"]._encode(request)
            if len(raw)>2_000_000:return {"status":"HOLD","reason":"composer input exceeded bound","runtime_llm_calls":0,"external_actions":0}
            request=modules["nol_ref_runtime"]._decode(raw)
            if action=="compose-catalog":
                return {"status":"READY","schema":"nol.first-build.catalog.v1","catalog":json.loads(json.dumps(cat)),"port_roles":json.loads(json.dumps(roles)),"inventory":modules["nol_ref_catalog"].inventory(automation_registry() if selective else loaded),"registry_load":"selective_verified_manifest" if selective else "full_dynamic_registry","runtime_llm_calls":0,"external_actions":0,"composer_source_sha256":sha(json.dumps(NOL_COMPOSER_PINS,sort_keys=True,separators=(",",":")))}
            result=loaded_composer["nol_ref_composer_host"].execute(action,request,loaded_composer["nol_ref_composer"],loaded_composer["nol_composer_selected_count"],NOL_COMPOSER_PINS["nol_composer_selected_count"],modules,cat,runner,verify,verify_composer,ROOT)
            result["composer_source_sha256"]=sha(json.dumps(NOL_COMPOSER_PINS,sort_keys=True,separators=(",",":")))
            result["registry_load"]="selective_verified_manifest" if selective else "full_dynamic_registry"
            return result
        except parser.NolDiagnostic as e:
            return {"status":"HOLD","reason":e.code,"runtime_llm_calls":0,"external_actions":0}
        except (OSError,ValueError,UnicodeError,TypeError,KeyError,subprocess.SubprocessError):
            return {"status":"HOLD","reason":"composer input or execution rejected","runtime_llm_calls":0,"external_actions":0}
    return execute

def ref_compose_command(action,args):
    if action=="compose-catalog":
        if args:fail("USAGE","nol ref compose-catalog")
    elif len(args)!=2 or args[0]!="--input":fail("USAGE","nol ref compose|compose-run|compose-promote-run --input -")
    modules=ref_modules();parser=modules["nol_ref_parser"]
    try:
        raw=b"{}" if action=="compose-catalog" else (sys.stdin.buffer.read(2_000_001) if args[1]=="-" else args[1].encode("utf8"))
        if len(raw)>2_000_000:return {"status":"HOLD","reason":"composer input exceeded bound","runtime_llm_calls":0,"external_actions":0}
        request=modules["nol_ref_runtime"]._decode(raw.decode("utf8","strict"))
        return ref_compose_session()(action,request)
    except parser.NolDiagnostic as e:
        return {"status":"HOLD","reason":e.code,"runtime_llm_calls":0,"external_actions":0}
    except ValueError as exc:
        reason=str(exc) if str(exc) in {"reference_registry_mismatch","reference_node_unavailable"} else "composer input or execution rejected"
        return {"status":"HOLD","reason":reason,"runtime_llm_calls":0,"external_actions":0}
    except (OSError,UnicodeError,TypeError,KeyError,subprocess.SubprocessError):
        return {"status":"HOLD","reason":"composer input or execution rejected","runtime_llm_calls":0,"external_actions":0}

NOL_PROOF_PIN = 'e1a499e9bc19fe3e2986cb354178540fbf637a8514eae16e1917a3569fca95da'
_REF_PROOF_MODULE=None
def ref_proof_module():
    import types
    global _REF_PROOF_MODULE
    with _REF_LOCK:
        ref_modules()
        file=ROOT/'src'/'cli'/'nol_ref_proof.py'
        if file.is_symlink() or not file.is_file():fail('INTEGRITY','Graph proof source unavailable')
        text=file.read_bytes().decode('utf-8').replace('\r\n','\n')
        if sha(text)!=NOL_PROOF_PIN:fail('INTEGRITY','Graph proof source SHA mismatch')
        package='_nol_verified_reference';full=package+'.nol_ref_proof'
        if _REF_PROOF_MODULE is not None:
            if sys.modules.get(full) is not _REF_PROOF_MODULE:fail('INTEGRITY','Graph proof module identity changed')
            return _REF_PROOF_MODULE
        m=types.ModuleType(full);m.__file__=str(file);m.__package__=package;sys.modules[full]=m
        exec(compile(text,str(file),'exec'),m.__dict__);_REF_PROOF_MODULE=m
        return m

NOL_ARTIFACT_PINS = {'nol_ref_artifact': '1cfc75fdf971812baeea0671baff218cc707f720447e9b0a3b1c5f1c4a016ac6', 'nol_ref_artifact_host': '2f2658b2e8ab38a1b6e27fa85731eff906c1824be2e5ee32c84360de8cc6b85b', 'nol_ref_geometry': '4c8cbe6fe92f6e24ceb7b1b4b84c802cd3deef3a50e3d39863f8918a38ef2ace'}
def ref_artifact_modules():
    import types
    def verify():
        for name,pin in NOL_ARTIFACT_PINS.items():
            file=ROOT/"src"/"cli"/(name+".py")
            if file.is_symlink() or not file.is_file() or sha(file.read_bytes().decode("utf8").replace("\r\n","\n"))!=pin:
                fail("INTEGRITY","Reference artifact codec source SHA mismatch")
    verify();result={}
    for name,pin in NOL_ARTIFACT_PINS.items():
        path=ROOT/"src"/"cli"/(name+".py");text=path.read_bytes().decode("utf8").replace("\r\n","\n")
        if sha(text)!=pin:fail("INTEGRITY","Reference artifact codec source changed")
        module=types.ModuleType("_nol_verified_artifact."+name);module.__file__=str(path)
        exec(compile(text,str(path),"exec"),module.__dict__);result[name]=module
    return result,verify

def ref_geometry_command(args):
    if args not in (["--input","-"],["--roles","-"]):fail("USAGE","nol ref geometry --input - | --roles -")
    modules=ref_modules();parser=modules["nol_ref_parser"];runtime=modules["nol_ref_runtime"]
    try:
        raw=sys.stdin.buffer.read(2_000_001)
        if len(raw)>2_000_000:raise ValueError("geometry request bound")
        req=runtime._decode(raw)
        if args==["--roles","-"]:
            loaded=automation_registry();cat=modules["nol_ref_catalog"].catalog(loaded)
            artifacts,verify_artifacts=ref_artifact_modules();verify_artifacts()
            return {"status":"READY","roles":req,"pin_sha256":artifacts["nol_ref_geometry"].compact_pin_sha256(req,cat),"runtime_llm_calls":0,"external_actions":0}
        if type(req) is not dict:raise ValueError("geometry request required")
        child_graphs=req.pop("attachments",[])
        if type(child_graphs) is not list or len(child_graphs)>8:raise ValueError("geometry attachments bound")
        loaded=automation_registry();cat=modules["nol_ref_catalog"].catalog(loaded);runner,verify=ref_session_runner(loaded,cat)
        registry=modules["nol_ref_registry"].GraphRegistry(cat,runner,verify_sources=verify)
        for child in child_graphs:registry.attach(child)
        artifacts,verify_artifacts=ref_artifact_modules()
        verify_artifacts()
        result=artifacts["nol_ref_geometry"].execute(req,registry,parser,artifacts["nol_ref_artifact"],runtime)
        result["authoring_mode"]="DIRECT_GRAPH_IR"
        result["geometry_source_sha256"]=NOL_ARTIFACT_PINS["nol_ref_geometry"]
        return result
    except parser.NolDiagnostic as e:
        return {"status":"HOLD","error":{"code":e.code,"message":e.message,"line":e.line,"column":e.column},"runtime_llm_calls":0,"external_actions":0}
    except (ValueError,TypeError,KeyError,UnicodeError,OSError,RecursionError):
        return {"status":"HOLD","reason":"graph geometry contract or transaction rejected","runtime_llm_calls":0,"external_actions":0}

RUST_IMPORT_PINS = {'src/cli/rust_module_graph.py':'e3c88b7bea50471ce3c89a8e7380018a65d0223c070f89ab40d139c9a6e95298','src/cli/rust_ast_facts.py':'b96d55b324104ec40a01a88c1095c774e38c51b0ff77e866341b437986e5c5c4','src/cli/rust_import_host.py':'9286a8bd0a638164c9fc58c8226c42191e268da26096f6a070b2c50e6c838f30','src/cli/rust_project_snapshot.py':'89dde704b72852c0b6f0c907426db1ae33b6b7bd2f7edd8ae0cd4c4f941a0fb5','src/ide/lsp_rust_provider.py':'da56c13c7b58b3049e1f8f8f0b5bcdbe794e1464c984d8eb01f10a88798d1d4a','src/ide/workspace.py':'e6965bc4127c7a1bea064ab7d43f3f394674a8ebf7c2fc318807b2a99600cf1a'}
def rust_import_command(args):
    usage="nol ref rust-import --project absolute-path --tool pinned-absolute-path [--cache-in file --cache-sha256 trusted-sha] [--cache-out new-file]"
    if len(args)%2:fail("USAGE",usage)
    opts={}
    for k,v in zip(args[::2],args[1::2]):
        if k not in {"--project","--tool","--cache-in","--cache-sha256","--cache-out"} or k in opts:fail("USAGE",usage)
        opts[k]=v
    if not {"--project","--tool"}<=set(opts) or ("--cache-in" in opts)!=("--cache-sha256" in opts):fail("USAGE",usage)
    try:
        for rel,pin in RUST_IMPORT_PINS.items():
            p=ROOT/rel
            if p.is_symlink() or not p.is_file() or sha(p.read_bytes().decode("utf8").replace("\r\n","\n"))!=pin:fail("INTEGRITY","Rust import adapter source changed")
        from src.cli.rust_import_host import RustImportSession
        with RustImportSession(opts["--tool"],opts["--project"]) as session:
            if "--cache-in" in opts:
                p=Path(opts["--cache-in"])
                if not p.is_absolute() or p.is_symlink() or p.resolve()!=p or not p.is_file():raise ValueError("invalid cache path")
                with p.open("rb") as stream:raw=stream.read(32*1024*1024+1)
                if len(raw)>32*1024*1024 or hashlib.sha256(raw).hexdigest()!=opts["--cache-sha256"]:raise ValueError("cache too large or trusted digest mismatch")
                cached=json.loads(raw.decode("utf8"))
                if raw!=json.dumps(cached,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode():raise ValueError("noncanonical cache")
                session.load_cache(cached,opts["--cache-sha256"])
            result=session.index_project(opts["--project"])
            if "--cache-out" in opts:
                p=Path(opts["--cache-out"])
                if not p.is_absolute() or p.is_symlink() or p.resolve()!=p or p.parent.resolve()!=p.parent or not p.parent.is_dir():raise ValueError("invalid cache path")
                raw=json.dumps(session.export_cache(),sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode()
                with p.open("xb") as stream:stream.write(raw)
                result["cache_sha256"]=sha(raw.decode("ascii"))
                result["cache_bytes"]=len(raw)
            return result
    except (ValueError,TypeError,OSError,RuntimeError,UnicodeError,RecursionError):
        return {"status":"HOLD","reason":"Rust module import rejected or unsupported","runtime_llm_calls":0,"external_actions":0,"full_semantic_impact_status":"HOLD"}

def ref_command(args):
    if args and args[0]=="rust-import":return rust_import_command(args[1:])
    if args and args[0]=="geometry":return ref_geometry_command(args[1:])
    if args and args[0] in ("compose","compose-run","compose-promote-run","compose-catalog"):return ref_compose_command(args[0],args[1:])
    if not args or args[0] not in ("compile","format","format-pattern","run","prove","verify","pack","unpack","run-packed","verify-packed"):
        fail("USAGE","nol ref compile|format|format-pattern|run|prove|verify --source file.nol | pack --source file.nol --artifact file.nolg | unpack|run-packed|verify-packed --artifact file.nolg [--input -] [--attach child.nol]")
    action=args[0];rest=args[1:];opts={};attached=[]
    if len(rest)%2:fail("USAGE","Reference command expects option/value pairs")
    for flag,value in zip(rest[::2],rest[1::2]):
        if flag=="--attach":attached.append(value)
        elif flag in ("--source","--input","--workers","--artifact","--proof-sha","--artifact-version","--expected-graph-sha","--expected-artifact-sha","--certificate","--property","--outputs") and flag not in opts:opts[flag]=value
        else:fail("USAGE","Unknown or duplicate reference option")
    required={"compile":{"--source"},"format":{"--source"},"format-pattern":{"--source"},"run":{"--source","--input"},"prove":{"--source","--input"},"verify":{"--source","--input","--certificate"},
              "pack":{"--source","--artifact"},"unpack":{"--artifact"},"run-packed":{"--artifact","--input"},"verify-packed":{"--artifact","--source","--input","--certificate"}}[action]
    optional={"compile":set(),"format":set(),"format-pattern":set(),"run":{"--workers"},"prove":{"--property","--outputs"},"verify":{"--property","--outputs"},"pack":{"--proof-sha","--artifact-version"},
              "unpack":{"--expected-graph-sha","--expected-artifact-sha"},
              "run-packed":{"--expected-graph-sha","--expected-artifact-sha","--workers"},"verify-packed":{"--expected-graph-sha","--expected-artifact-sha","--property","--outputs"}}[action]
    if not required<=set(opts) or set(opts)-required-optional or len(attached)>8:
        fail("USAGE","Reference command source/input mismatch")
    modules=ref_modules();parser=modules["nol_ref_parser"]
    def source(path):
        p=Path(path)
        if p.suffix.lower()!=".nol" or not p.is_file() or p.is_symlink() or p.resolve()!=p.absolute() or p.stat().st_size>parser.MAX_BYTES:fail("SCHEMA","Reference requires bounded regular .nol source")
        before=p.stat();raw=p.read_bytes();after=p.stat()
        if len(raw)>parser.MAX_BYTES or (before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns):fail("INTEGRITY","Reference source changed")
        return raw.decode("utf-8","strict")
    try:
        workers=int(opts.get("--workers","1"))
        if not 1<=workers<=8:raise ValueError("invalid workers")
        loaded=automation_registry();cat=modules["nol_ref_catalog"].catalog(loaded);runner,verify=ref_session_runner(loaded,cat);registry=modules["nol_ref_registry"].GraphRegistry(cat,ref_parallel_execute_node if workers>1 else runner,verify_sources=verify)
        attached_info={};child_graphs=[]
        for child in attached:
            child_text=source(child);child_graph=parser.compile_source(child_text,cat)
            child_ref=registry.attach(child_graph);child_graphs.append(child_graph);attached_info[child_ref["node_id"]]=(child_graph,len(child_text.encode("utf8")))
        if action in ("pack","unpack","run-packed","verify-packed"):
            artifacts,verify_artifact=ref_artifact_modules()
            code_paths=[ROOT/"nol.py",*[ROOT/"src"/"cli"/(name+".py") for name in (*NOL_REF_PINS,*NOL_ARTIFACT_PINS)]]
            if action=="verify-packed":code_paths.append(ROOT/"src"/"cli"/"nol_ref_proof.py")
            result=artifacts["nol_ref_artifact_host"].execute(action,opts,source,registry,parser,modules["nol_ref_runtime"],
                artifacts["nol_ref_artifact"],loaded,attached_info,code_paths,verify_artifact,attached,
                native_verify=ref_proof_module().verify_certificate if action=="verify-packed" else None,child_graphs=tuple(child_graphs))
            result["artifact_codec_source_sha256"]=sha(json.dumps(NOL_ARTIFACT_PINS,sort_keys=True,separators=(",",":")))
            return result
        text=source(opts["--source"]);g=parser.compile_source(text,registry.catalog())
        if action in ("compile","format","format-pattern"):
            result={"status":"COMPILED","graph_sha256":g["graph_sha256"],"graph":g,"runtime_llm_calls":0}
            if action=="format":result["formatted_source"]=parser.format_graph(g)
            if action=="format-pattern":
                formatted=parser.format_pattern_graph(g)
                if parser.compile_source(formatted,registry.catalog())!=g:fail("INTEGRITY","Pattern formatter changed graph")
                result["formatted_source"]=formatted
        else:
            raw=sys.stdin.buffer.read(2_000_001) if opts["--input"]=="-" else opts["--input"].encode("utf-8")
            if len(raw)>2_000_000:fail("JSON","Reference input too large")
            payload=modules["nol_ref_runtime"]._decode(raw.decode("utf-8","strict"))
            if action=="run":result=registry.run(g,payload,parallel_workers=workers,parallel_safe=workers>1)
            else:
                proof=ref_proof_module()
                requested=opts["--outputs"].split(',') if "--outputs" in opts else None
                common=dict(child_graphs=child_graphs,requested_outputs=requested,property_id=opts.get("--property"))
                if action=="prove":
                    cert=proof.issue_certificate(text,payload,registry,**common)
                    result={"status":"PROVED_BOUNDED","certificate":cert,"certificate_sha256":cert['certificate_sha256'],"runtime_llm_calls":0}
                else:
                    cert_path=Path(opts["--certificate"])
                    if cert_path.is_symlink() or not cert_path.is_file() or cert_path.resolve()!=cert_path.absolute() or cert_path.stat().st_size>4*1024*1024:fail("SCHEMA","Bounded regular proof JSON required")
                    cert_raw=cert_path.read_bytes()
                    if len(cert_raw)>4*1024*1024:fail("SCHEMA","Proof JSON too large")
                    cert=modules["nol_ref_runtime"]._decode(cert_raw)
                    if type(cert) is dict and 'certificate' in cert:
                        inner=cert['certificate']
                        if type(inner) is not dict or cert.get('certificate_sha256')!=inner.get('certificate_sha256'):fail("INTEGRITY","Proof wrapper digest mismatch")
                        cert=inner
                    proof.verify_certificate(cert,text,payload,registry,**common)
                    result={"status":"VERIFIED_BOUNDED","certificate_sha256":cert['certificate_sha256'],"graph_sha256":cert['graph_sha256'],"contract_sha256":cert['contract_sha256'],"input_sha256":cert['input_sha256'],"output_sha256":cert['output_sha256'],"runtime_llm_calls":0}
                result['proof_runtime_sha256']=NOL_PROOF_PIN
        result["source_sha256"]=sha(text);result["reference_runtime_sha256"]=sha(json.dumps(NOL_REF_PINS,sort_keys=True,separators=(",",":")))
        return result
    except parser.NolDiagnostic as e:
        return {"status":"HOLD","error":{"code":e.code,"message":e.message,"line":e.line,"column":e.column},"runtime_llm_calls":0}
    except (OSError,UnicodeError,ValueError,KeyError,TypeError) as e:
        return {"status":"HOLD","error":{"code":"E_REF_INPUT","message":"Reference input or registry unavailable","line":1,"column":1},"runtime_llm_calls":0}

def main(args):
    if args and args[0]=='ref-leaf':return ref_leaf(args[1:])
    if args and args[0]=='ref':return ref_command(args[1:])
    if args == ["list"]:
        return dict(registry_sha256=PIN, universe=UNIVERSE, nodes=[describe(n) for n in registry()])
    if args == ["list","--automation"]:
        nodes=automation_registry()
        return {"automation_source_sha256":AUTOMATION_PINS,"nodes":[describe_automation(n,nodes[n]) for n in sorted(nodes)]}
    if args in (["list","--qa"],["list","--all"]):
        qa=qa_registry()
        nodes=[qa.describe(n) for n in qa.IDS]
        if args[-1]=="--all":
            automation=automation_registry()
            nodes=[describe(n) for n in registry()]+nodes+[describe_automation(n,automation[n]) for n in sorted(automation)]
            return {"qa_source_sha256":QA_PIN,"automation_source_sha256":AUTOMATION_PINS,"nodes":nodes}
        return {"qa_source_sha256":QA_PIN,"nodes":nodes}
    if len(args) == 2 and args[0] == "inspect":
        if args[1].startswith("demo."):
            return describe(get(args[1]))
        automation=automation_registry()
        if args[1] in automation: return describe_automation(args[1],automation[args[1]])
        qa=qa_registry()
        if args[1] not in qa.IDS:
            fail("UNKNOWN_NODE","Node is not in pinned registries")
        return qa.describe(args[1])
    if len(args)==3 and args[0] in ("resolve","preflight") and args[1]=="--workflow":
        return workflow_resolve(parse_json(args[2]))
    if len(args) in (4,6) and args[0]=="run-batch" and args[2]=="--input":
        if len(args)==6 and args[4]!="--backend": fail("USAGE","Batch accepts only --backend")
        backend=args[5] if len(args)==6 else None
        try:
            raw=sys.stdin.buffer.read(2_000_001) if args[3]=="-" else args[3].encode("utf8","strict")
            if len(raw)>2_000_000: fail("JSON","Input too large")
            data=parse_json(raw.decode("utf8","strict"))
        except UnicodeError: fail("JSON","Input must be valid UTF-8 JSON")
        return run_patec_batch(args[1],data,backend)
    if len(args) in (4,6,8) and args[0]=="run" and args[2]=="--input":
        extras=args[4:]
        if len(set(extras[::2]))==len(extras[::2]) and set(extras[::2])<={"--workflow","--backend"}:
            opts=dict(zip(extras[::2],extras[1::2]))
            backend=opts.get("--backend","native-auto" if args[1]=="p_bench.patec_3way.v1" else "python")
            if args[3]=="-":
                try:
                    raw=sys.stdin.buffer.read(2_000_001)
                    if len(raw)>2_000_000: fail("JSON","Input too large")
                    data=parse_json(raw.decode("utf-8","strict"),exact_int=args[1] in CHECKED_PRIMITIVE_IDS)
                except UnicodeError: fail("JSON","Input must be valid UTF-8 JSON")
            else: data=parse_json(args[3],exact_int=args[1] in CHECKED_PRIMITIVE_IDS)
            if "--workflow" in opts:
                return run_with_workflow(args[1],data,backend,parse_json(opts["--workflow"]))
            return run(args[1],data,backend)
    fail("USAGE", "Usage: nol list | nol inspect <node-id> | nol preflight --workflow <json> | nol run-batch <p_bench node-id> --input <json-array> [--backend python|rust|native-auto] | nol run <node-id|auto> --input <json> [--backend python|rust|cpp|native-auto] [--workflow <json>]")


def room_invocation(args):
    if len(args)>1 and args[0]=="run":
        if args[1]=="notion.chat_room.v1":return True
        if args[1]=="auto" and "--workflow" in args:
            try:
                meta=json.loads(args[args.index("--workflow")+1]);return isinstance(meta,dict) and meta.get("signature")=="notion.chat_room.v1"
            except (ValueError,IndexError):pass
    return False


if __name__ == "__main__":
    if sys.argv[1:2] == ["ide"]:
        import runpy
        server=ROOT / "src/ide/server.py"
        sys.path.insert(0,str(server.parent));sys.argv=[str(server),*sys.argv[2:]]
        runpy.run_path(str(server),run_name="__main__")
        sys.exit(0)
    if sys.argv[1:3] == ["list", "--t15"] or (
        len(sys.argv) >= 3 and sys.argv[1] in ("run", "inspect") and
        sys.argv[2] in ["qa.require_4lang_parity.v1","reply.check_nol_offer.v1","launch.channel_media_caps.v1","launch.media_upload_pack.v1","launch.publish_api.v1"]
    ):
        sys.path.insert(0, str(ROOT / "src/cli/t15"))
        from nodes import cli
        sys.exit(cli(sys.argv[1:]))
    if sys.argv[1:2] == ['universe.auto_capture.v1']:
        sys.path.insert(0, str(ROOT / 'src/cli/auto_capture'))
        from capture import cli
        cli(sys.argv[2:])
        sys.exit(0)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict")
    try:
        if sys.argv[1:2] and sys.argv[1] in ("plugin", "install"):
            raise SystemExit(plugin_host_command(sys.argv[1:]))
        result=main(sys.argv[1:])
        print(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")))
        if sys.argv[1:2]==["ref"] and result.get("status") in ("HOLD","PROPOSED"):sys.exit(2)
        if isinstance(result,dict) and result.get("node_id")=="notion.chat_room.v1" and result.get("result",{}).get("value",{}).get("quiet") is True:
            sys.exit(1)
    except CLIError as error:
        print(json.dumps({"error": {"code": error.code, "message": str(error)}}, ensure_ascii=False))
        sys.exit(2 if room_invocation(sys.argv[1:]) else 1)
