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

        return measure(args[0], args[1], Path(args[2]), args[3])
    if op == "pack":
        from .packs import pack

        return pack(args[0], Path(args[1]))
    if op == "audit":
        from .audit import verify

        return verify(Path(args[0]), *args[1:])
    raise ValueError("USAGE")


def main():
    if sys.argv[1:2] not in [
        ["nol-hub"],
        ["audit"],
        ["pack"],
        ["llm"],
        ["guarded"],
        ["worker"],
        ["schedule"],
        ["snapshot"],
        ["replay"],
        ["watch"],
        ["diff"],
        ["blame"],
        ["migrate"],
    ]:
        from v2.host import main as old

        return old()
    try:
        result = dispatch(*sys.argv[1:])
        if sys.argv[1] == "watch":
            return 0
        if sys.argv[1] != "audit":
            from .audit import record

            record(sys.argv[1], result)
        sys.stdout.buffer.write(raw(result))
    except Exception as e:
        failure = dict(error=str(e), ok=False)
        if sys.argv[1] != "audit":
            from .audit import record

            try:
                record(sys.argv[1], failure)
            except Exception:
                failure["audit"] = "HOLD"
        sys.stdout.buffer.write(raw(failure))
        return 2
    return 0
