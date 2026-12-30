"""Opt-in durable transaction IDs for local finite side effects.

A PREPARED record is written before the effect, a COMPLETED receipt before audit.
A restarted PREPARED transaction becomes UNKNOWN and may never be dispatched again.
Only digests and status metadata are stored; no raw request/result/path/prompt.
This guards normal process interruption with atomic file replace+fsync; not a
distributed transaction or guarantee against filesystem loss or hostile disk edits.
"""
import hashlib, json, os, re, stat
from contextlib import contextmanager
from pathlib import Path
from v2.host import Project, check, read, raw, write

ID = re.compile(r"[0-9a-f]{32,64}\Z")
SHA = re.compile(r"[0-9a-f]{64}\Z")
OPS = {"snapshot", "llm"}
STATES = {"PREPARED","COMPLETED","UNKNOWN","RECONCILED_COMPLETED","RECONCILED_NO_EFFECT"}


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _request(txid, op, args):
    return _digest(json.dumps([txid,op,list(args)],ensure_ascii=True,separators=(",",":")).encode("ascii"))


def _check_id(txid):
    check(isinstance(txid,str) and ID.fullmatch(txid) is not None,"BAD_TRANSACTION_ID")


def _read(path, txid):
    row=read(path)
    check(isinstance(row,dict) and set(row)=={"version","transaction_id","op","request_sha256","state","result_sha256","audit_status","evidence_sha256","resolution"},"BAD_JOURNAL")
    check(row["version"]==1 and row["transaction_id"]==txid and row["op"] in OPS and row["state"] in STATES,"BAD_JOURNAL")
    check(isinstance(row["request_sha256"],str) and SHA.fullmatch(row["request_sha256"]),"BAD_JOURNAL")
    for key in ("result_sha256","evidence_sha256"):
        check(row[key] is None or isinstance(row[key],str) and SHA.fullmatch(row[key]),"BAD_JOURNAL")
    check(row["audit_status"] in {"NOT_STARTED","PENDING","RECORDED","HOLD"},"BAD_JOURNAL")
    check(row["state"]!="COMPLETED" or row["result_sha256"] is not None,"BAD_JOURNAL")
    check(row["state"] not in {"RECONCILED_COMPLETED","RECONCILED_NO_EFFECT"} or row["evidence_sha256"] is not None,"BAD_JOURNAL")
    check(row["resolution"] in (None,"operator_attested"),"BAD_JOURNAL")
    return row


def _sync_dir(path):
    if os.name!="nt":
        fd=os.open(path,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)


def _save(path,row):
    write(path,row)
    _sync_dir(path.parent)


@contextmanager
def _locked(txid):
    _check_id(txid)
    project=Project(os.environ.get("NOL_AUDIT_ROOT","."))
    project.dir.mkdir(exist_ok=True)
    folder=project.path("transactions")
    folder.mkdir(exist_ok=True)
    lock=project.path("transactions/"+txid+".lock")
    journal=project.path("transactions/"+txid+".json")
    with lock.open("a+b") as f:
        if os.name=="nt":
            import msvcrt
            f.seek(0); msvcrt.locking(f.fileno(),msvcrt.LK_LOCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX)
        yield journal


def _public(row, duplicate=False):
    state=row["state"]
    outcome="COMPLETED" if state in {"COMPLETED","RECONCILED_COMPLETED"} else "NO_EFFECT_ATTESTED" if state=="RECONCILED_NO_EFFECT" else "UNKNOWN"
    return dict(ok=outcome=="COMPLETED",transaction_id=row["transaction_id"],execution_status=outcome,
                transaction_status=state,result_sha256=row["result_sha256"],audit_status=row["audit_status"],
                retry_safe=False,duplicate=duplicate,evidence_sha256=row["evidence_sha256"],
                resolution=row["resolution"],next_action=("INSPECT_ORIGINAL_RESULT_DO_NOT_RERUN" if outcome=="COMPLETED" else
                                                          "NEW_ID_ONLY_AFTER_EXPLICIT_DECISION" if outcome=="NO_EFFECT_ATTESTED" else
                                                          "RECONCILE_EFFECT_DO_NOT_RERUN"))


def _restart(path,row):
    if row["state"]=="PREPARED":
        row=dict(row,state="UNKNOWN",audit_status="HOLD")
        _save(path,row)
    return row


def status(txid):
    with _locked(txid) as path:
        check(path.exists(),"TRANSACTION_NOT_FOUND")
        row=_restart(path,_read(path,txid))
        return _public(row,True)


def reconcile(txid,outcome,evidence_sha256):
    """Record operator attestation only, never repeat or compensate automatically."""
    check(outcome in {"completed","no-effect"},"RECONCILIATION_OUTCOME")
    check(isinstance(evidence_sha256,str) and SHA.fullmatch(evidence_sha256),"RECONCILIATION_EVIDENCE")
    with _locked(txid) as path:
        check(path.exists(),"TRANSACTION_NOT_FOUND")
        row=_restart(path,_read(path,txid))
        check(row["state"]=="UNKNOWN","NOT_RECONCILABLE")
        row=dict(row,state="RECONCILED_COMPLETED" if outcome=="completed" else "RECONCILED_NO_EFFECT",
                 evidence_sha256=evidence_sha256,resolution="operator_attested")
        _save(path,row)
        return _public(row,True)


def execute(txid, op, args, dispatcher):
    from .audit import current,record
    from .cli import _safe_error
    _check_id(txid)
    check(op in OPS,"TRANSACTION_UNSUPPORTED")
    check(op!="llm" or len(args)>=4 and args[3] in ("mock","replay"),"TRANSACTION_UNSUPPORTED")
    request=_request(txid,op,args)
    with _locked(txid) as path:
        if path.exists():
            row=_read(path,txid)
            check(row["op"]==op and row["request_sha256"]==request,"TRANSACTION_ID_CONFLICT")
            row=_restart(path,row)
            reply=_public(row,True)
            return reply, (0 if row["state"]=="COMPLETED" and row["audit_status"]=="RECORDED"
                           else 3 if reply["execution_status"]=="COMPLETED" else 4)
        try:
            pre=current()
        except Exception as exc:
            return dict(ok=False,error=_safe_error(exc),execution_status="NOT_STARTED",audit_status="HOLD",retry_safe=False),2
        row=dict(version=1,transaction_id=txid,op=op,request_sha256=request,state="PREPARED",
                 result_sha256=None,audit_status="NOT_STARTED",evidence_sha256=None,resolution=None)
        _save(path,row)
        try:
            result=dispatcher(op,*args)
        except Exception as exc:
            row=dict(row,state="UNKNOWN",audit_status="HOLD")
            _save(path,row)
            reply=_public(row);reply["error"]=_safe_error(exc);return reply,4
        # BaseException/process death is intentionally NOT caught: PREPARED remains.
        try:
            result_digest=_digest(raw(result))
            completed=dict(row,state="COMPLETED",result_sha256=result_digest,audit_status="PENDING")
            _save(path,completed)
        except Exception:
            # Effect completed but durable outcome may not be present; PREPARED on
            # next process becomes UNKNOWN. Never ask for automatic retry.
            return dict(ok=True,transaction_id=txid,result=result,execution_status="COMPLETED",
                        transaction_status="UNKNOWN",audit_status="HOLD",retry_safe=False,
                        next_action="RECONCILE_EFFECT_DO_NOT_RERUN"),4
        try:
            record(op,dict(transaction_id=txid,result_sha256=result_digest),expected=pre["head"])
        except Exception as exc:
            # Durable COMPLETED receipt exists. Failure to persist audit status
            # leaves PENDING, which is also non-retriable.
            try:_save(path,dict(completed,audit_status="HOLD"))
            except Exception:pass
            reply=_public(dict(completed,audit_status="HOLD"));reply["result"]=result;reply["audit_error"]=_safe_error(exc)
            return reply,3
        try:_save(path,dict(completed,audit_status="RECORDED"))
        except Exception:
            reply=_public(completed);reply["result"]=result;return reply,3
        reply=_public(dict(completed,audit_status="RECORDED"));reply["result"]=result
        return reply,0
