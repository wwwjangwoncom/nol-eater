"""Current public CI only: never substitutes for the full strict historical audit."""
import argparse
import json
import sys

try:
    from . import v32_release_gate as strict
except ImportError:
    import v32_release_gate as strict


def public_policy(system):
    """Execute every current gate supported on this exact runner, and no legacy gate."""
    strict.need(system in ("windows", "linux", "darwin"), "UNSUPPORTED_PUBLIC_RUNNER:" + system)
    gates = tuple(g for g in strict.POLICY.gates
                  if g.ref is None and (g.os is None or system in g.os))
    strict.need(bool(gates), "EMPTY_PUBLIC_POLICY")
    return strict.POLICY._replace(legacy_refs=(), gates=gates)


def assert_public_pass(raw, verified):
    strict.need(bool(raw["gates"]) and all(g["status"] == "PASS" for g in raw["gates"])
                and verified["verdict"] == "PASS", "PUBLIC_GATE_NOT_PASS")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", required=True)
    args = parser.parse_args(argv)
    system = strict.os_name()
    try:
        policy = public_policy(system)
        excluded = [{"id": g.id, "reason": "historical-audit" if g.ref else "other-runner"}
                    for g in strict.POLICY.gates if g not in policy.gates]
        result = strict.generate(strict.ROOT, args.evidence_dir, policy)
        receipt = strict.ROOT / result["receipt"]
        verified = strict.verify(strict.ROOT, receipt, result["receipt_sha256"], policy)
        raw = strict.load_json(receipt.read_bytes())
        assert_public_pass(raw, verified)
    except strict.GateError as exc:
        print(json.dumps({"scope": "public-current-only", "verdict": "NOT_PASS",
                          "reason": str(exc)}, sort_keys=True))
        return 1
    report = {"scope": "public-current-only", "os": system,
              "not_a_full_release_verdict": True, "excluded": excluded,
              "historical_audit": "separate workflow_dispatch; not certified here",
              **result}
    (receipt.parent / "public-scope.json").write_bytes(strict.canonical(report))
    print(json.dumps(report, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
