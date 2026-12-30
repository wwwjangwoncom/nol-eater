"""Deterministic, cwd-independent adversarial PATEC contract verification.

Historic Case 0 evidence is immutable. Print a receipt on success; optional
--output writes a new receipt under reports/v3-master-upgrade only.
"""
import argparse, json, pathlib, subprocess, sys, tempfile, os
ROOT = pathlib.Path(__file__).resolve().parents[1]
NODE = "p_bench.patec_3way.v1"
sys.path.insert(0, str(ROOT))
import nol

cases=[
('lead','intent=buy;machine=rolling_mill;verified=1','qualified'),
('lead',' VERIFIED = 1 ; MACHINE = rolling_mill ; INTENT = buy ','qualified'),
('lead','intent=buy;machine=rolling_mill','HOLD'),
('lead','intent=buy;machine=rolling_mill;verified=1;intent=sell','HOLD'),
('lead','intent=buy;machine=rolling_mill;verified=1;extra=1','HOLD'),
('lead','intent=invalid;machine=rolling_mill;verified=1','HOLD'),
('lead','intent=buy;machine=rolling_mill;verified=1;','HOLD'),
('lead','intent=buy=other;machine=rolling_mill;verified=1','HOLD'),
('notice','state=open;action=sell;machine=rolling_mill','sell'),
('mail','purpose=followup;attachment=0;machine=rolling_mill','opportunity'),
('quote','currency=USD;qty=2;unit=1000','USD:2000'),
('quote','currency=USD;qty=02;unit=1000','HOLD'),
('quote','currency=USD;qty=0;unit=1000','HOLD'),
('quote','currency=USD;qty=1;unit=9999','HOLD'),
('quote','currency=JPY;qty=1;unit=1000','HOLD'),
('bad','x=y','HOLD'),
([], 'x=y','HOLD'),
('lead',None,'HOLD')]

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=pathlib.Path)
    args = ap.parse_args(argv)
    destination = None
    if args.output is not None:
        destination = (ROOT / args.output).resolve()
        allowed = (ROOT / "reports/v3-master-upgrade").resolve()
        if not destination.is_relative_to(allowed) or destination == allowed or destination.suffix != ".json":
            ap.error("--output must be a JSON file under reports/v3-master-upgrade")
    module, pin = nol.automation_registry()[NODE]
    results = []
    for task, text, gold in cases:
        actual = module.run(NODE, {"task": task, "text": text})["label"]
        results.append({"task": task, "text": text, "gold": gold, "actual": actual, "pass": actual == gold})
    process = subprocess.run([sys.executable, "-B", str(ROOT / "nol.py"), "run", NODE, "--input", json.dumps({"task": "quote", "text": "currency=USD;qty=2;unit=1000"})], cwd=ROOT, capture_output=True, text=True, timeout=30)
    try:
        cli = json.loads(process.stdout)
    except json.JSONDecodeError:
        cli = {}
    valid = (all(x["pass"] for x in results) and process.returncode == 0 and cli.get("node_id") == NODE and cli.get("result") == {"type": "object", "value": {"label": "USD:2000"}} and cli.get("extra_llm_calls") == 0)
    if not valid:
        print(json.dumps({"status": "FAIL", "cases": results, "cli_exit": process.returncode, "cli_stdout": process.stdout}), file=sys.stderr)
        return 2
    receipt = {"status": "PASS", "case_count": len(results), "pass_count": sum(x["pass"] for x in results), "cases": results, "cli_exit": process.returncode, "cli_stdout": process.stdout, "source_pin": pin}
    encoded = json.dumps(receipt, indent=2, ensure_ascii=True) + "\n"
    if destination is not None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as f:
            temporary = pathlib.Path(f.name)
            try:
                f.write(encoded.encode("utf-8"))
                f.flush()
                os.fsync(f.fileno())
                f.close()
                os.replace(temporary, destination)
            finally:
                temporary.unlink(missing_ok=True)
    print("ADVERSARIAL PASS", len(results))
    print(encoded, end="")
    return 0

if __name__ == "__main__":
    sys.exit(main())
