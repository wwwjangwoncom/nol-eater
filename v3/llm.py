import time, statistics, hashlib, os, tempfile
from pathlib import Path
from v2.host import check, call, raw, read

MOCK_MODEL = "mock-sha-v1"
MOCK_CONTRACT = "mock-contract-v1"
UNKNOWN = dict(status="unknown")
NOT_APPLICABLE = dict(status="not_applicable")


def _ident(x):
    return isinstance(x, str) and x.strip() == x and bool(x)


def _billing(result):
    c = result.get("cost_micro")
    if (
        type(c) == int
        and c >= 0
        and result.get("cost_unit") == "micro_usd"
        and result.get("cost_source") in ("measured", "estimated")
    ):
        return dict(
            status="reported", cost_micro=c, unit="micro_usd", source=result["cost_source"]
        )
    return dict(UNKNOWN)


def _publish_immutable(path, record):
    """Atomic create without replacing another immutable cache entry."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(raw(record))
            f.flush()
            os.fsync(f.fileno())
            f.close()
            try:
                os.link(temp, path)
            except FileExistsError:
                check(read(path) == record, "CACHE_VERSION_CONFLICT")
        finally:
            temp.unlink(missing_ok=True)


def measure(
    provider,
    prompt,
    folder,
    mode="mock",
    adapter=None,
    runs=3,
    *,
    model=None,
    contract=None,
    source=None,
):
    providers = {"claude", "codex", "gemini"}
    check(
        provider in providers and isinstance(prompt, str) and mode in ("mock", "live", "replay") and type(runs) is int and 1 <= runs <= 1000
    )
    check((model is None) == (contract is None))
    check(model is None or (_ident(model) and _ident(contract)))
    check(model is None or model.lower() not in ("latest", "default", "auto"))
    if mode == "live":
        check(callable(adapter))  # fail closed: no adapter, no API call
        check(source in (None, "live"))
        src = "live"
    elif mode == "mock":
        check(source in (None, "mock"))
        check(model in (None, MOCK_MODEL) and contract in (None, MOCK_CONTRACT))
        src = "mock"
    else:
        src = source or "mock"
        check(src in ("mock", "live"))
        check(src == "mock" or model is not None)
    if src == "mock":
        check(model in (None, MOCK_MODEL) and contract in (None, MOCK_CONTRACT))
        model, contract = MOCK_MODEL, MOCK_CONTRACT
    folder = Path(folder)
    identified = model is not None
    meta = dict(
        provider=provider,
        prompt_sha=hashlib.sha256(prompt.encode()).hexdigest(),
        model=model,
        contract=contract,
        source=src,
    )
    key = path = None
    if identified:
        key = call(
            "lock",
            manifest=[provider, meta["prompt_sha"], model, contract, src],
        )
        path = folder / (key + ".json")
    check(mode != "replay" or identified)

    def mock(name, text):
        answer = name + " " + call("eval", kind="sha", inputs=[text], value=name)
        return dict(text=answer, tokens=(len(text.encode()) + len(answer) + 3) // 4)

    rows = []
    original = dict(UNKNOWN)
    for i in range(runs):
        t = time.perf_counter_ns()
        if mode == "replay":
            check(path.exists())
            record = read(path)
            check(
                record["key"] == key
                and record["meta"] == meta
                and call("lock", manifest=record["result"]) == record["hash"]
            )
            result = record["result"]
            original = dict(NOT_APPLICABLE) if src == 'mock' else _billing(result)
            check(record.get('billing') == original, 'CACHE_BILLING_MISMATCH')
        else:
            result = (adapter if mode == "live" else mock)(provider, prompt)
        elapsed = time.perf_counter_ns() - t
        check(
            isinstance(result["text"], str)
            and type(result["tokens"]) == int
            and result["tokens"] >= 0
        )
        h = call("lock", manifest=result)
        if mode == "replay":
            runtime = 0
        elif mode == "mock":
            original, runtime = dict(NOT_APPLICABLE), None
        else:
            original = _billing(result)
            runtime = original.get("cost_micro")
        if not i and mode != "replay" and identified:
            if path.exists():
                old = read(path)
                if not (
                    old.get("key") == key
                    and old.get("meta") == meta
                    and old.get("hash") == h
                    and old.get("result") == result
                    and old.get("billing") == original
                ):
                    raise AssertionError("HOLD: immutable cache entry differs: " + key)
            else:
                _publish_immutable(path, dict(key=key, meta=meta, result=result, hash=h, billing=original))
        rows.append(dict(hash=h, ns=elapsed, cost_micro=runtime, billing=original))
    return dict(
        mode=mode,
        provider=provider,
        source=src,
        model=model,
        contract=contract,
        replayable=identified,
        direct_provider_calls=0,
        adapter_calls=(runs if mode == 'live' else 0),
        paid_live_call=(None if mode == 'live' else False),
        evidence_kind=('injected_adapter_unverified' if src == 'live' else 'synthetic_mock'),
        runtime_billing=({'status':'no_provider_call','cost_micro':0} if mode == 'replay' else {'status':'not_applicable'} if mode == 'mock' else {'status':'adapter_reported_or_unknown'}),
        source_billing=original,
        rows=rows,
        drift=sum(x["hash"] != rows[0]["hash"] for x in rows),
        latency_sd_ns=statistics.pstdev(x["ns"] for x in rows),
        result=result,
    )