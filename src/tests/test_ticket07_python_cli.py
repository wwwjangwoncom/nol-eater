"""Compare Python CLI to independent original Node geometry implementation."""
import json
import math
import os
import random
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.chdir(ROOT)
PYTHON = [sys.executable, "-I", "-S", str(ROOT / "nol.py")]

def cli(cmd, args):
    p = subprocess.run(cmd + args, encoding="utf-8", capture_output=True, check=False)
    return p.returncode, json.loads(p.stdout)

assert cli(PYTHON, ["list"]) == cli(["node", "nol.mjs"], ["list"])
nodes = cli(PYTHON, ["list"])[1]["nodes"]
for node in nodes:
    assert cli(PYTHON, ["inspect", node["id"]]) == cli(["node", "nol.mjs"], ["inspect", node["id"]])
rng = random.Random(719)
values = [0, -0.0, 7, -1, 0.1, 0.49999999999999994, 1e-7, 1e-6, 1e20, 1e21,
          -1e21, 2**53-1, 2**53, 2**53+1, 5e-324, 1e308, 1.7976931348623157e308]
while len(values) < 160:
    val = struct.unpack(">d", rng.getrandbits(64).to_bytes(8, "big"))[0]
    if math.isfinite(val):
        values.append(val)
requests = [[node["id"], {"version": "1.0.0", "value": v}] for node in nodes for v in values]
oracle = r"""
import {nolRun,errorObject} from './src/cli/nol_core.mjs';
let input='';for await(const x of process.stdin)input+=x;
let result=[];for(const [id,req] of JSON.parse(input)){try{const x=await nolRun(id,req);result.push(x)}catch(e){result.push(errorObject(e))}}
console.log(JSON.stringify(result));
"""
node = subprocess.run(["node", "--input-type=module", "-e", oracle], input=json.dumps(requests), encoding="utf-8", capture_output=True, check=True, env={**os.environ, "NOL_SAFE_MODE":"1"})
expected = json.loads(node.stdout)
success = rejected = 0
for (node_id, data), wanted in zip(requests, expected):
    code, actual = cli(PYTHON, ["run", node_id, "--input", json.dumps(data)])
    if "error" in wanted:
        assert code != 0 and actual["error"]["code"] == wanted["error"]["code"], (node_id,data,actual,wanted)
        rejected += 1
    else:
        assert code == 0 and actual["result"] == wanted["result"] and actual["result_sha256"] == wanted["result_sha256"], (node_id,data,actual,wanted)
        assert actual["backend"] == "python-pinned" and actual["extra_llm_calls"] == 0
        success += 1
errors = [
    (["inspect","missing"],"UNKNOWN_NODE"),
    (["run","missing","--input",'{"value":1,"version":"1.0.0"}'],"UNKNOWN_NODE"),
    (["run","demo.double.v1","--input","{bad}"],"JSON"),
    (["run","demo.double.v1","--input",'{"value":NaN,"version":"1.0.0"}'],"JSON"),
    (["run","demo.double.v1","--input",'{"value":1e999,"version":"1.0.0"}'],"SCHEMA"),
    (["run","demo.double.v1","--input",'{"value":true,"version":"1.0.0"}'],"SCHEMA"),
    (["run","demo.double.v1","--input",'{"value":"7","version":"1.0.0"}'],"SCHEMA"),
    (["run","demo.double.v1","--input",'{"value":7,"version":"2.0.0"}'],"VERSION"),
    (["run","demo.double.v1","--input",'{"value":7,"version":"1.0.0","source":"evil"}'],"SCHEMA"),
    (["run","demo.double.v1","--input",'[]'],"SCHEMA"),
    (["unknown"],"USAGE"),
]
for args, expected_code in errors:
    code, actual = cli(PYTHON, args)
    assert code != 0 and actual["error"]["code"] == expected_code, (args, actual)
registry = ROOT / "src/cli/registry.json"
original = registry.read_bytes()
try:
    registry.write_bytes(original.replace(b"\n", b"\r\n"))
    assert cli(PYTHON, ["list"])[0] == 0
    registry.write_bytes(original + b" ")
    assert cli(PYTHON, ["list"])[1]["error"]["code"] == "INTEGRITY"
finally:
    registry.write_bytes(original)
tamper = ROOT / "src/engine/__python_cli_test_tamper__.js"
assert not tamper.exists()
try:
    tamper.write_text("// test-only mutation\n")
    assert cli(PYTHON, ["list"])[1]["error"]["code"] == "INTEGRITY"
finally:
    tamper.unlink()
# Run with an empty PATH, Python isolated from all third-party site packages.
p = subprocess.run(PYTHON + ["run","demo.double.v1","--input",'{"version":"1.0.0","value":7}'],
    encoding="utf-8", capture_output=True, check=True, env={"PATH":""})
out = json.loads(p.stdout)
assert out["result_sha256"] == "8527a891e224136950ff32ca212b45bc93f69fbb801c3b1ebedac52775f99e61"
print(json.dumps(dict(list_inspect=3, oracle_success=success, oracle_rejection=rejected,
    negative=len(errors), integrity=3, empty_path=1, result=out), indent=2))
