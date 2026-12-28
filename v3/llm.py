import time, statistics
from v2.host import check, call, write, read


def measure(provider, prompt, folder, mode="mock", adapter=None, runs=3):
    rates = {"claude": 3, "codex": 2, "gemini": 1}
    check(
        provider in rates and mode in ("mock", "live", "replay") and 1 <= runs <= 1000
    )
    key = call("lock", manifest=[provider, prompt])
    path = folder / (key + ".json")

    def mock(name, text):
        answer = name + " " + call("eval", kind="sha", inputs=[text], value=name)
        return dict(text=answer, tokens=(len(text.encode()) + len(answer) + 3) // 4)

    rows = []
    for i in range(runs):
        t = time.perf_counter_ns()
        if mode == "replay":
            record = read(path)
            check(
                record["key"] == key
                and call("lock", manifest=record["result"]) == record["hash"]
            )
            result = record["result"]
        else:
            result = (adapter if mode == "live" else mock)(provider, prompt)
        elapsed = time.perf_counter_ns() - t
        check(
            isinstance(result["text"], str)
            and type(result["tokens"]) == int
            and result["tokens"] >= 0
        )
        h = call("lock", manifest=result)
        if not i and mode != "replay":
            write(path, dict(key=key, result=result, hash=h))
        rows.append(
            dict(
                hash=h,
                ns=elapsed,
                cost_micro=(
                    0
                    if mode == "replay"
                    else result.get("cost_micro", rates[provider] * result["tokens"])
                ),
            )
        )
    return dict(
        mode=mode,
        provider=provider,
        rows=rows,
        drift=sum(x["hash"] != rows[0]["hash"] for x in rows),
        latency_sd_ns=statistics.pstdev(x["ns"] for x in rows),
        result=result,
    )
