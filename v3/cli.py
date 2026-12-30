import sys, threading
from pathlib import Path
from v2.host import raw, parse, check, read


def dispatch(op, *args):
    if op == "nol-hub":
        from .hub import hub

        with hub(read(Path(args[0])), args[1], *map(int, args[2:])) as ports:
            print(*ports, flush=True)
            threading.Event().wait()
    if op == "migrate":
        from .version import migrate

        return migrate(read(Path(args[0])), args[1])
    if op in ("diff", "blame"):
        from .diff import compare

        return compare(*map(Path, args), blame=op == "blame")
    if op == "watch":
        from .engine import watch

        return watch(Path(args[0]), int(args[1]) if len(args) > 1 else None)
    if op in ("snapshot", "replay"):
        from .replay import snapshot, replay

        return (
            snapshot(*map(Path, args))
            if op == "snapshot"
            else replay(Path(args[0]), *args[1:])
        )
    if op in ("worker", "schedule"):
        from .workers import worker, schedule

        if op == "schedule":
            return schedule(Path(args[0]), *args[1:])
        with worker(int(args[0])) as port:
            print(port, flush=True)
            threading.Event().wait()
    if op == "guarded":
        from .limits import guarded

        return guarded(read(Path(args[0])))
    if op == "llm":
        from .llm import measure

        if len(args)<4 or (len(args)-4)%2: raise ValueError("USAGE")
        options={}
        for flag,value in zip(args[4::2], args[5::2]):
            if flag not in ("--model","--contract","--source") or flag[2:] in options: raise ValueError("USAGE")
            options[flag[2:]]=value
        return measure(args[0], args[1], Path(args[2]), args[3], **options)
    if op == "pack":
        from .packs import pack

        return pack(args[0], Path(args[1]))
    if op == "audit":
        from .audit import verify

        return verify(Path(args[0]), *args[1:])
    raise ValueError("USAGE")


READ_ONLY_OPS = {"audit", "migrate", "diff", "blame", "replay", "pack", "guarded", "schedule"}
SIDE_EFFECT_OPS = {"snapshot", "llm", "nol-hub", "worker", "watch"}


def _safe_error(exc):
    # Do not leak input text, prompts, credentials or user filesystem paths.
    key = str(exc)
    if key in {"ANCHOR_MISMATCH", "ANCHOR_FORMAT", "TAMPER", "PATH", "USAGE",
               "CACHE_BILLING_MISMATCH", "CACHE_VERSION_CONFLICT", "CORRUPT",
               "BAD_TRANSACTION_ID", "BAD_JOURNAL", "TRANSACTION_UNSUPPORTED",
               "TRANSACTION_ID_CONFLICT", "TRANSACTION_NOT_FOUND",
               "RECONCILIATION_OUTCOME", "RECONCILIATION_EVIDENCE", "NOT_RECONCILABLE"}:
        return key
    return type(exc).__name__


def execute(op, args, dispatcher=dispatch, *, transaction_id=None):
    """Return (receipt, exit code) separating execution outcome from audit status.

    For finite operations a preflight checks the chain and external expected head
    before effects. A compare-and-append guards the audit against concurrent
    mutation. If dispatch succeeds but audit fails, return the completed result
    and a distinct HOLD exit code; caller must reconcile, not rerun blindly.
    This does not claim atomic transactions over arbitrary external actions.
    """
    if transaction_id is not None:
        from .transaction import execute as transaction_execute
        try:
            return transaction_execute(transaction_id,op,args,dispatcher)
        except Exception as exc:
            return dict(ok=False,error=_safe_error(exc),execution_status="NOT_DISPATCHED_OR_UNKNOWN",retry_safe=False),2
    if op == "audit":
        try:
            return dispatcher(op, *args), 0
        except Exception as e:
            return dict(error=_safe_error(e), ok=False, execution_status="NOT_COMPLETED"), 2
    from .audit import current, record
    try:
        pre = current()
    except Exception as e:
        return dict(ok=False, error=_safe_error(e), execution_status="NOT_STARTED",
                    audit_status="HOLD", retry_safe=False), 2
    try:
        result = dispatcher(op, *args)
    except Exception as e:
        failure = dict(error=_safe_error(e), ok=False,
                       execution_status="FAILED_OR_UNKNOWN" if op in SIDE_EFFECT_OPS else "FAILED",
                       retry_safe=op in READ_ONLY_OPS)
        try:
            record(op, failure, expected=pre["head"])
            failure["audit_status"] = "RECORDED"
        except Exception:
            failure["audit_status"] = "HOLD"
        return failure, 2
    if op == "watch":
        # Streaming watch owns its per-event audit writes in the engine.
        return None, 0
    try:
        record(op, result, expected=pre["head"])
    except Exception as exc:
        return dict(ok=True, result=result, execution_status="COMPLETED",
                    audit_status="HOLD", audit_error=_safe_error(exc),
                    retry_safe=False, next_action="RECONCILE_AUDIT_DO_NOT_RERUN"), 3
    return result, 0


def main():
    args = sys.argv[1:]
    if args[:1] in (["txn-status"],["txn-reconcile"]):
        from .transaction import status,reconcile
        try:
            result = status(*args[1:]) if args[0]=="txn-status" else reconcile(*args[1:])
            code=0
        except Exception as exc:
            result=dict(ok=False,error=_safe_error(exc),retry_safe=False);code=2
        sys.stdout.buffer.write(raw(result));return code
    txid=None
    if args[:1]==["--txid"]:
        if len(args)<3: return 2
        txid,args=args[1],args[2:]
    if args[:1] not in [[op] for op in READ_ONLY_OPS | SIDE_EFFECT_OPS]:
        if txid is not None: return 2
        from v2.host import main as old
        return old()
    result, code = execute(args[0], args[1:],transaction_id=txid)
    if result is not None:
        sys.stdout.buffer.write(raw(result))
    return code
