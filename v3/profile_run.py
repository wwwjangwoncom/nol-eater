import cProfile, statistics, time, os
from .bench import dataset
from .engine import Graph, encode_graph
from v2.host import raw, call, check


class Reference(Graph):
    # Frozen execution loop from 7407fc4
    def execute(self, dirty=None):
        dirty = set(self.nodes if dirty is None else dirty)
        done = []
        for layer in self.layers:
            for k in layer:
                if k in dirty or dirty.intersection(self.nodes[k]["deps"]):
                    self.values[k] = call("eval", **self.task(k))
                    done.append(k)
                    dirty.add(k)
        return done


def compare(d):
    check(os.getenv("NOL_BACKEND", "python") == "python")
    doc = dataset(10000)
    before, after = Reference(doc, d), Graph(doc, d)

    def profile(g, encode):
        p = cProfile.Profile()
        p.enable()
        g.execute()
        g.execute(["100"])
        encode(doc)
        p.disable()
        return [
            [
                str(getattr(x.code, "co_name", x.code)),
                x.callcount,
                round(x.inlinetime * 1e6),
            ]
            for x in sorted(p.getstats(), key=lambda x: -x.inlinetime)[:10]
        ]

    profiles = [profile(before, raw), profile(after, encode_graph)]
    checks = {}
    for label, args in [
        ("full", None),
        ("fanout", ["0"]),
        ("leaf", ["100"]),
        ("no_changes", []),
        ("json", None),
    ]:
        samples = [[], []]
        for i in range(15):
            for j in [i % 2, 1 - i % 2]:
                g = [before, after][j]
                encode = [raw, encode_graph][j]
                start = time.perf_counter_ns()
                if label == "json":
                    data = encode(doc)
                else:
                    ids = g.execute(args)
                samples[j].append(time.perf_counter_ns() - start)
                if label == "json":
                    check(data == raw(doc))
            check(before.values == after.values)
        checks[label] = [statistics.median(xs) for xs in samples]
    return dict(profile_us=profiles, medians_ns=checks)
