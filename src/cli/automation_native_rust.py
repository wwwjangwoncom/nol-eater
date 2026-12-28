"""Dispatch a pinned native Rust executable; no Python automation logic or fallback."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[2]
CRATE=ROOT/"src/cli/native/automation-rust"
BIN=ROOT/"src/cli/native/bin"
SUPPORTED_IDS=frozenset(("notion.poll_diff.v1","radar.metrics_diff.v1","mail.triage_filter.v1","slack.thread_diff.v1",
    "daily.midnight_stats.v1","deals.board_html.v1","briefing.rank_pack.v1","customs.shipment_verify.v1",
    "calendar.event_check.v1","patec.lead_filter.v1","patec.outro_contact_check.v1","notion.chat_room.v1","promo.idea_capture.v1","social.text_weight_check.v1","promo.publish_pack.v1"))
SOURCE_PINS={'Cargo.toml': 'e76238d5e6a49795b637e5a0b1c34abbe9ad4f506ff569dedfb5c26e3fffedb6', 'Cargo.lock': '2edd178a27664b6a951afdd5f29c479949631f57c075d1c1d81635c6c1dfa816', 'src/main.rs': 'c012b8226c490bdec4ecdba999aef10a5ae5676b936e8503af9e2430b9618810', 'src/casefold.rs': 'a4dca46c87046a57696e590add22ab64a4a8de542c7dfcc3a6e18024b5bd2529', 'src/notion_room.rs': 'd7a0c184cc9e7b5655403632e7e1a734367ba22b891802769b93de3a76f60a57', 'src/promo_idea.rs': '6226befa1fa316c6fa7acacddd2b0d29e6317f265001d729de5b9883d8b740c7', 'src/launch_phase1.rs': '2bec7a1642742701f580804929d667d018dfc427ff769ff3921e80d51bff57d4', 'src/launch_publish.rs': '48dae7db48b2f66bc0d223353fc92976abd0251d466c7ad319f8046292142555'}

class RustAutomationError(ValueError):
    def __init__(self,code,message):
        super().__init__(message)
        self.code=code

def fail(code,message):
    raise RustAutomationError(code,message)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def source_digest():
    if CRATE.is_symlink() or (CRATE/"src").is_symlink():
        fail("INTEGRITY","Native source path is not trusted")
    for name,expected in SOURCE_PINS.items():
        f=CRATE/name
        if f.is_symlink() or not f.is_file() or sha(f.read_bytes().replace(b"\r\n",b"\n"))!=expected:
            fail("INTEGRITY","Pinned native Rust source mismatch")
    return sha(canonical(SOURCE_PINS))

def paths():
    artifact=BIN/("nol_automation_rust.exe" if os.name=="nt" else "nol_automation_rust")
    manifest=BIN/"automation_rust.json"
    return artifact,manifest

def run(node_id,data):
    if node_id not in SUPPORTED_IDS:
        fail("UNSUPPORTED","Native Rust implementation not registered for this automation node")
    source=source_digest()
    artifact,manifest=paths()
    if BIN.is_symlink() or artifact.is_symlink() or manifest.is_symlink():
        fail("INTEGRITY","Native executable path is not trusted")
    if not artifact.is_file() or not manifest.is_file():
        fail("UNSUPPORTED","Native Rust automation binary not built; run python3 build_automation_rust.py")
    try:
        actual=json.loads(manifest.read_text(encoding="utf-8"))
        if actual!={"source_sha256":source,"binary_sha256":sha(artifact.read_bytes())}:
            fail("INTEGRITY","Native Rust source/binary manifest mismatch")
        request=canonical(data)
        if len(request)>2*1024*1024:fail("SCHEMA","Input too large")
        p=subprocess.run([str(artifact),node_id],input=request,capture_output=True,timeout=30,shell=False,check=False)
        out=json.loads(p.stdout.decode("utf-8"))
    except (OSError,UnicodeError,subprocess.TimeoutExpired,json.JSONDecodeError):
        fail("EXECUTION","Native Rust executable failed or returned invalid JSON")
    result_value=out.get("result") if isinstance(out,dict) else None
    result_data=result_value.get("value") if isinstance(result_value,dict) else None
    quiet=(node_id=="notion.chat_room.v1" and p.returncode==1 and isinstance(result_data,dict)
           and result_data.get("quiet") is True)
    if p.returncode and not quiet:
        fail("SCHEMA","Invalid bounded native automation input")
    if not isinstance(out,dict) or out.get("node_id")!=node_id or out.get("backend")!="rust-native-automation" or out.get("extra_llm_calls")!=0:
        fail("INTEGRITY","Invalid native result metadata")
    result=out.get("result")
    if not isinstance(result,dict) or result.get("type")!="object" or not isinstance(result.get("value"),dict):
        fail("INTEGRITY","Invalid native result contract")
    try:
        actual_hash=sha(canonical(result["value"]))
    except (ValueError,TypeError,OverflowError):
        fail("INTEGRITY","Native result canonical JSON invalid")
    if actual_hash!=out.get("result_sha256"):
        fail("INTEGRITY","Native result canonical SHA-256 mismatch")
    # Only Rust computed value; Python verified transport/hash and dispatch.
    return out
