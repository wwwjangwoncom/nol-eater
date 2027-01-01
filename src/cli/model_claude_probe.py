"""Explicit trusted-host-only Claude subscription probe. Never called by roster refresh."""
from dataclasses import dataclass
import json, os, pathlib, re, subprocess, time
if __package__:
    from .model_cli_router import Provider, _bounded_run, _check_provider, _path_identity, _safe_env, digest
    from .model_catalog_discovery import _catalog_current, _sha, is_valid_claude_model_id, validate_claude_auth, confirm_claude_probe_result, RejectedClaudeProbe
else:
    from model_cli_router import Provider, _bounded_run, _check_provider, _path_identity, _safe_env, digest
    from model_catalog_discovery import _catalog_current, _sha, is_valid_claude_model_id, validate_claude_auth, confirm_claude_probe_result, RejectedClaudeProbe

@dataclass(frozen=True)
class ClaudeProbeApproval:
    model: str
    cli_version: str
    source_sha256: str
    account_binding_sha256: str
    executable_sha256: str
    workspace: str
    nonce: str
    issued_epoch: int
    expires_epoch: int
    user_approved: bool
    quota_reserved: bool
    no_overage_verified: bool
    managed_settings_no_overrides: bool

def _fail(status,reason,model_calls=0,**kw):
    return {"status":status,"reason":reason,"model_calls":model_calls,**kw}

def claude_account_binding(auth):
    """Local opaque binding only; never emit the account fields."""
    if not validate_claude_auth(auth):return None
    email=auth.get("email");org=auth.get("orgId")
    if not (type(email) is str and email and type(org) is str and org):return None
    return digest({"provider":"firstParty","email":email.casefold(),"org":org,"subscription":auth["subscriptionType"]})

def _unrecognized(text,requested):
    for line in text.splitlines():
        marker="[claude-code:unrecognized_model]"
        if not line.strip().startswith(marker):continue
        try:
            x=json.loads(line.split(marker,1)[1].strip())
            if type(x) is dict and x.get("model")==requested:return True
        except ValueError:pass
    return False

def run_approved_claude_probe(cfg,model,catalog,approval,consume_approval,*,verify_host_approval=None,now=None,run=None):
    """Only trusted host callers. verify_host_approval verifies live quota/no-overage/managed-settings
    attestation with exact account/executable/catalog/nonce binding; consume_approval atomically consumes nonce.
    Caller-supplied approval booleans alone are never sufficient.
    A malformed/unavailable native CLI remains HOLD. Failed/unknown turns never fall back or retry.
    """
    clock=lambda:int(time.time()) if now is None else now
    ts=clock();invoke=run or _bounded_run
    if not (type(approval) is ClaudeProbeApproval and callable(consume_approval) and callable(verify_host_approval) and isinstance(cfg,Provider)
            and is_valid_claude_model_id(model) and approval.model==model
            and approval.user_approved is True and approval.quota_reserved is True
            and approval.no_overage_verified is True and approval.managed_settings_no_overrides is True
            and type(approval.issued_epoch) is int and type(approval.expires_epoch) is int
            and 0<approval.expires_epoch-approval.issued_epoch<=300 and approval.issued_epoch<=ts<approval.expires_epoch
            and type(approval.nonce) is str and re.fullmatch(r"[A-Za-z0-9_.-]{16,128}",approval.nonce)
            and _catalog_current(catalog,ts,approval.cli_version)
            and approval.source_sha256==catalog["source_sha256"]
            and model in {c["model"] for c in catalog["candidates"]}
            and _sha(cfg.account_binding_sha256) and cfg.account_binding_sha256==approval.account_binding_sha256
            and cfg.executable_sha256==approval.executable_sha256 and cfg.workspace_paths_exclusively_controlled is True):
        return _fail("HOLD","missing_or_invalid_bound_approval")
    exe=pathlib.Path(cfg.executable)
    if not _check_provider(cfg) or exe.suffix.lower() in {".cmd",".bat",".ps1",".vbs",".js",".jse",".wsf"}:
        return _fail("HOLD","unverified_or_unsupported_native_executable")
    cwd=cfg.workspaces.get(approval.workspace)
    ident=_path_identity(cwd,directory=True) if cwd else None
    if ident is None:return _fail("HOLD","unsafe_workspace")
    env=_safe_env()
    kwargs=dict(env=env,cwd=cwd,timeout=10,check=False,stdin=subprocess.DEVNULL)
    try:
        ver=invoke([str(exe),"--version"],**kwargs)
        auth=invoke([str(exe),"auth","status"],**kwargs)
        x=json.loads(auth.stdout)
        version=re.fullmatch(r"(?:Claude Code |claude-code )?(\d{1,5}\.\d{1,5}\.\d{1,5})(?: \(Claude Code\))?\s*",ver.stdout)
    except (OSError,ValueError,subprocess.SubprocessError):return _fail("HOLD","metadata_failed")
    if not (ver.returncode==0 and auth.returncode==0 and version and version[1]==approval.cli_version
            and claude_account_binding(x)==approval.account_binding_sha256):
        return _fail("HOLD","auth_or_version_changed")
    def still_bound(t):
        return (approval.issued_epoch<=t<approval.expires_epoch
                and _catalog_current(catalog,t,approval.cli_version)
                and catalog["source_sha256"]==approval.source_sha256
                and model in {c["model"] for c in catalog["candidates"]}
                and cfg.account_binding_sha256==approval.account_binding_sha256
                and cfg.executable_sha256==approval.executable_sha256
                and cfg.workspace_paths_exclusively_controlled is True
                and cfg.workspaces.get(approval.workspace)==cwd
                and _check_provider(cfg) and ident==_path_identity(cwd,directory=True))
    if not still_bound(clock()):return _fail("HOLD","metadata_or_workspace_changed")
    binding={"requested_model":model,"cli_version":approval.cli_version,"account_binding_sha256":approval.account_binding_sha256,
             "executable_sha256":approval.executable_sha256,"source_sha256":approval.source_sha256,"approval_nonce":approval.nonce}
    try:
        if verify_host_approval(approval,binding) is not True:return _fail("HOLD","live_host_attestation_unverified")
        if consume_approval(approval) is not True:return _fail("HOLD","approval_consumption_failed")
    except Exception:return _fail("HOLD","approval_consumption_failed")
    if not still_bound(clock()):return _fail("HOLD","expired_or_changed_after_consumption")
    args=[str(exe),"--print","--model",model,"--tools","","--output-format","json",
          "--no-session-persistence","--strict-mcp-config","--disable-slash-commands",
          "--setting-sources","","--max-turns","1","Reply NOL_MODEL_PROBE_OK exactly."]
    try:
        res=invoke(args,env=env,cwd=cwd,timeout=60,check=False,stdin=subprocess.DEVNULL)
    except Exception:return _fail("UNKNOWN","probe_interrupted",model_calls="unknown_no_retry")
    if type(res.returncode) is int and res.returncode!=0 and (_unrecognized(res.stdout,model) or _unrecognized(res.stderr,model)):
        reject=RejectedClaudeProbe(model,approval.cli_version,clock(),approval.account_binding_sha256,
                                  approval.executable_sha256,approval.source_sha256,approval.nonce)
        return _fail("PROBE_REJECTED","unrecognized_model",model_calls="unknown_no_retry",proof=reject)
    try:out=json.loads(res.stdout)
    except ValueError:return _fail("UNKNOWN","invalid_probe_output",model_calls="unknown_no_retry")
    if type(out) is not dict:return _fail("UNKNOWN","invalid_probe_output",model_calls="unknown_no_retry")
    receipt={"requested_model":model,"cli_version":approval.cli_version,"account_binding_sha256":approval.account_binding_sha256,
             "executable_sha256":approval.executable_sha256,"source_sha256":approval.source_sha256,"approval_nonce":approval.nonce,
             "trusted_host_authorized":True,"no_overage_verified":True,"sanitized_environment_verified":True,
             "external_override_present":False,"auto_fallback":False,"exit_code":res.returncode,"timestamp":clock(),
             "result":out.get("result"),"result_type":out.get("type"),"result_subtype":out.get("subtype"),
             "is_error":out.get("is_error"),"modelUsage":out.get("modelUsage")}
    proof=confirm_claude_probe_result(model,approval.cli_version,x,receipt,catalog=catalog,
              account_binding_sha256=approval.account_binding_sha256,executable_sha256=approval.executable_sha256,
              verify_host_receipt=lambda r,b:r is receipt and b==binding,now=clock())
    if proof is None:return _fail("UNKNOWN","exact_probe_not_verified",model_calls="unknown_no_retry")
    return {"status":"PROBE_CONFIRMED","model_calls":1,"proof":proof}
