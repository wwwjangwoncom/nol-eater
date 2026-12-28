import os, sys, subprocess, time
from v2.host import check, raw, parse, ROOT
from .backend import compute


def attach(proc, limits):
    import win32job as j, win32api

    h = j.CreateJobObject(None, os.urandom(16).hex())
    cls = j.JobObjectExtendedLimitInformation
    info = j.QueryInformationJobObject(h, cls)
    b = info["BasicLimitInformation"]
    b["LimitFlags"] = (
        j.JOB_OBJECT_LIMIT_PROCESS_MEMORY
        | j.JOB_OBJECT_LIMIT_PROCESS_TIME
        | j.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    )
    b["PerProcessUserTimeLimit"] = limits["cpu_ms"] * 10000
    info["ProcessMemoryLimit"] = limits["memory_bytes"]
    j.SetInformationJobObject(h, cls, info)
    j.AssignProcessToJobObject(h, int(proc._handle))
    return h


def guarded(spec):
    limits = spec["limits"]
    keys = ["tokens", "cost_micro", "cpu_ms", "memory_bytes", "timeout_ms"]
    demand = [spec[k] for k in keys[:2]]
    caps = [limits[k] for k in keys]
    check(
        all(type(x) == int and 0 <= x < 2**53 for x in demand + caps)
        and min(caps[2:]) > 0
    )
    receipt = dict(limits=limits, usage=demand, ok=False)
    reason = compute(dict(op="limit", a=demand, b=caps[:2]))
    if reason >= 0:
        return dict(receipt, blocked=keys[reason])
    start = time.monotonic_ns()
    with subprocess.Popen(
        [sys.executable, "-m", "v3.limits"],
        cwd=ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as p:
        try:
            if os.name == "nt":
                job = attach(p, limits)
            b, _ = p.communicate(raw(spec), timeout=limits["timeout_ms"] / 1000)
            receipt.update(
                parse(b)
                if p.returncode == 0
                else dict(blocked="resource_or_fault", code=p.returncode)
            )
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            receipt.update(blocked="timeout_ms")
        finally:
            if p.poll() is None:
                p.kill()
    return dict(receipt, elapsed_ns=time.monotonic_ns() - start)


if __name__ == "__main__":
    spec = parse(sys.stdin.buffer.read())
    if os.name != "nt":
        import resource

        for k, n in [
            (resource.RLIMIT_AS, spec["limits"]["memory_bytes"]),
            (resource.RLIMIT_CPU, (spec["limits"]["cpu_ms"] + 999) // 1000),
        ]:
            resource.setrlimit(k, (n, n))
    from v2.host import call

    value = call("eval", **spec["task"])
    cpu = time.process_time_ns()
    sys.stdout.buffer.write(
        raw(
            dict(ok=False, blocked="cpu_ms", cpu_ns=cpu)
            if cpu > spec["limits"]["cpu_ms"] * 1000000
            else dict(ok=True, value=value, cpu_ns=cpu)
        )
    )
