from semver import Version
from .backend import compute
from v2.host import check


def migrate(doc, target):
    v, w = map(Version.parse, (doc["version"], target))
    check(all(1 <= x.major <= 3 and not x.prerelease for x in (v, w)), "UNSUPPORTED")
    check(
        set(doc["data"]) == {["", "text", "value", "payload"][v.major]}
        and isinstance(next(iter(doc["data"].values())), str)
    )
    steps = compute(dict(op="migrate", a=doc["data"], b=[v.major, w.major]))
    return dict(
        version=target,
        data=steps[-1] if steps else doc["data"],
        steps=steps,
        compatible=v.major == w.major and w >= v,
    )
