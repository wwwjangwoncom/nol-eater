"""Dispatch actual pinned C++ automation executable; no Python compute fallback."""
import hashlib,json,os
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[2]
NATIVE=ROOT/"src/cli/native"
BIN=NATIVE/"bin"
SUPPORTED_IDS=frozenset(("mail.reply_extract.v1","community.reply_fetch.v1","notion.poll_diff.v1","radar.metrics_diff.v1","mail.triage_filter.v1","slack.thread_diff.v1",
    "daily.midnight_stats.v1","deals.board_html.v1","briefing.rank_pack.v1","customs.shipment_verify.v1",
    "calendar.event_check.v1","patec.lead_filter.v1","patec.outro_contact_check.v1","notion.chat_room.v1","promo.idea_capture.v1",
    "profile.sync_manifest.v1","github.profile_readme_sync.v1","launch.report_bundle.v1","promo.draft_from_diff.v1","launch.preflight_check.v1","launch.channel_capability_check.v1","launch.post_monitor.v1","release.github_publish.v1","promo.publish_pack.v1",
    "task.eta_progress.v1","meta.repeat_detect_nudge.v1","release.asset_pack.v1","release.facts_verify.v1","social.text_weight_check.v1","social.verify_live.v1"))
SOURCE_PINS={'automation_cpp.cpp': '91a090a5ca0ee5d8a5881d8152a4d8b0cf29828e7a1065595ac82d0fd5fc0d48', 'launch_eta_progress_cpp.inc': '8bce10d39ac36bad7e3df3038c17dca35257b7aa37e6b2811ce18be5aaa69a44', 'launch_meta_nudge.hpp': '126a845e7699c34ed9dc25801ab96f61747adbe231367cae9bbacc609a6c0eec', 'launch_phase1.hpp': 'd2c78d44d1dad9efe173bc90bb6e816f82b9295d5b0439962b87ec76b08778d6', 'launch_phase2a_cpp.inc': 'cd10e5fc51ab51145f2b3daf8d19655b1df39f6fb69fced2cf2abf5987af9a19', 'launch_phase2b.hpp': '9a646f1bd34a3ca5126ba0371bcaa3bb0592e4b49a5a74cd724b12fdf1b18f83', 'launch_publish.hpp': '8e65a333df430b6f83fe6ae4bfb3a6bad34c521c84b95b943d86bde9bb18e22f', 'community_reply.hpp': '6dae3b574b9b5ea56f2350eab705ea07042d57946bd587446eb09a78fd85d369'}
class CppAutomationError(ValueError):
    def __init__(self,code,message):
        super().__init__(message);self.code=code
def fail(code,message):raise CppAutomationError(code,message)
def sha(data):return hashlib.sha256(data).hexdigest()
def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")
def source_digest():
    if NATIVE.is_symlink():fail("INTEGRITY","Native source path is not trusted")
    for name,expected in SOURCE_PINS.items():
        f=NATIVE/name
        if f.is_symlink() or not f.is_file() or sha(f.read_bytes().replace(b"\r\n",b"\n"))!=expected:
            fail("INTEGRITY","Pinned native C++ source mismatch")
    return sha(canonical(SOURCE_PINS))
def paths():
    return BIN/("nol_automation_cpp.exe" if os.name=="nt" else "nol_automation_cpp"),BIN/"automation_cpp.json"
def run(node_id,data):
    if node_id not in SUPPORTED_IDS:fail("UNSUPPORTED","Native C++ implementation unregistered")
    source=source_digest();artifact,manifest=paths()
    if BIN.is_symlink() or artifact.is_symlink() or manifest.is_symlink():
        fail("INTEGRITY","Native executable path is not trusted")
    if not artifact.is_file() or not manifest.is_file():fail("UNSUPPORTED","Native C++ automation binary not built; run python3 build_automation_cpp.py")
    try:
        actual=json.loads(manifest.read_text(encoding="utf-8"))
        if actual!={"source_sha256":source,"binary_sha256":sha(artifact.read_bytes())}:fail("INTEGRITY","Native C++ source/binary manifest mismatch")
        request=canonical(data)
        if len(request)>2*1024*1024:fail("SCHEMA","Input too large")
        p=subprocess.run([str(artifact),node_id],input=request,capture_output=True,timeout=30,shell=False,check=False)
        out=json.loads(p.stdout.decode("utf-8"))
    except (OSError,UnicodeError,subprocess.TimeoutExpired,json.JSONDecodeError):
        fail("EXECUTION","Native C++ executable failed or returned invalid JSON")
    result=out.get("result") if isinstance(out,dict) else None
    value=result.get("value") if isinstance(result,dict) else None
    quiet=(node_id=="notion.chat_room.v1" and p.returncode==1 and isinstance(value,dict) and value.get("quiet") is True)
    if p.returncode and not quiet:fail("SCHEMA","Invalid bounded native C++ automation input")
    if not isinstance(out,dict) or out.get("node_id")!=node_id or out.get("backend")!="cpp-automation" or out.get("extra_llm_calls")!=0:
        fail("INTEGRITY","Invalid native C++ result metadata")
    if not isinstance(result,dict) or result.get("type")!="object" or not isinstance(value,dict):fail("INTEGRITY","Invalid native result contract")
    try:actual_hash=sha(canonical(value))
    except (ValueError,TypeError,OverflowError):fail("INTEGRITY","Native result canonical JSON invalid")
    if actual_hash!=out.get("result_sha256"):fail("INTEGRITY","Native result canonical SHA-256 mismatch")
    return out
