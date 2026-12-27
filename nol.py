#!/usr/bin/env python3
"""Dependency-free interpreter for the pinned two-node NOL CLI preview."""
import hashlib
import json
import math
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PIN = "112e52ef5c3460e43a02f9cc2f2f3009973c15fcf4a1f00a91d5892c6b674c87"
CORE_PIN = "ceff6f2e88d047e7b1cc7a0d1e5b4fcd80434d90f44c14a63ecc3cca067f178b"
UNIVERSE = "NOL-EATER CLI verified examples"


class CLIError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def fail(code, message):
    raise CLIError(code, message)


def sha(data):
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


def file_hash(file):
    return sha(file.read_bytes().decode("utf-8").replace("\r\n", "\n"))


def registry():
    try:
        entries = []
        for directory in ("engine", "universe"):
            for file in sorted((ROOT / "src" / directory).iterdir()):
                if file.suffix in (".js", ".mjs", ".cjs"):
                    entries.append("src/" + directory + "/" + file.name + "\0" + file_hash(file) + "\n")
        if sha("".join(entries)) != CORE_PIN:
            fail("INTEGRITY", "Pinned execution core SHA-256 mismatch")
        file = ROOT / "src/cli/registry.json"
        if file_hash(file) != PIN:
            fail("INTEGRITY", "Pinned registry SHA-256 mismatch")
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        fail("INTEGRITY", "Cannot verify pinned registry/core: " + str(exc))
    if data.get("format") != "nol-cli-registry/1" or not isinstance(data.get("nodes"), list):
        fail("INTEGRITY", "Invalid registry format")
    ids = set()
    for node in data["nodes"]:
        ident = node.get("id")
        if not isinstance(ident, str) or not re.fullmatch(r"demo\.[a-z_]+\.v1", ident) or ident in ids:
            fail("INTEGRITY", "Invalid node ID")
        ids.add(ident)
        if any(node.get("capabilities", {}).values()):
            fail("INTEGRITY", "Node requires forbidden capabilities")
        if not isinstance(node.get("source"), str) or not isinstance(node.get("inputSource"), str):
            fail("INTEGRITY", "Missing pinned source")
    return data["nodes"]


def get(node_id):
    for node in registry():
        if node["id"] == node_id:
            return node
    fail("UNKNOWN_NODE", "Node is not in the pinned registry")


def describe(node):
    return dict(id=node["id"], name=node["name"], description=node["description"],
                universe=UNIVERSE, version=node["version"], ports=node["ports"],
                contracts=dict(input=node["ports"]["input"], output=node["ports"]["output"]),
                source_sha256=sha(node["source"]), capabilities=node["capabilities"])


def number_text(value):
    """Canonical binary64 shortest decimal, using JS JSON number formatting thresholds."""
    if value == 0:
        return "0"
    if not math.isfinite(value):
        fail("RESULT", "Result is not a finite number")
    sign = "-" if value < 0 else ""
    text = repr(abs(value))
    mantissa, _, exp = text.partition("e")
    exponent = int(exp or "0")
    whole, _, fraction = mantissa.partition(".")
    digits = (whole + fraction).lstrip("0")
    point = len(whole) + exponent - (len(whole + fraction) - len((whole + fraction).lstrip("0")))
    digits = digits.rstrip("0")
    if -5 <= point <= 21:
        if point <= 0:
            return sign + "0." + "0" * (-point) + digits
        if point >= len(digits):
            return sign + digits + "0" * (point - len(digits))
        return sign + digits[:point] + "." + digits[point:]
    exp = point - 1
    return sign + digits[0] + ("." + digits[1:] if len(digits) > 1 else "") + "e" + ("+" if exp >= 0 else "-") + str(abs(exp))


def run(node_id, data):
    node = get(node_id)
    if not isinstance(data, dict):
        fail("SCHEMA", "Input must be an object")
    if set(data) != {"version", "value"}:
        fail("SCHEMA", "Input requires only version and value")
    if data["version"] != node["version"]:
        fail("VERSION", "Input version does not match the pinned contract")
    value = data["value"]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        fail("SCHEMA", "Value must be a finite number")
    try:
        value = float(value)
    except OverflowError:
        fail("SCHEMA", "Value must be a finite number")
    if not math.isfinite(value):
        fail("SCHEMA", "Value must be a finite number")
    # Interpret source, not node names or canned results. Only the declared
    # ingress and an arithmetic expression from the SHA-pinned registry are supported.
    if node["inputSource"] != "// @nol-out scalar@1.0.0\nreturn input.value":
        fail("UNSUPPORTED", "Unsupported ingress source")
    match = re.fullmatch(r"// @nol-in scalar@\^1\.0\.0\n// @nol-out scalar@1\.0\.0\nreturn input ([+*]) ([0-9]+)", node["source"])
    if not match or node["ports"] != {"input": "scalar@^1.0.0", "output": "scalar@1.0.0"}:
        fail("UNSUPPORTED", "Unsupported pinned source or port contract")
    start = time.perf_counter()
    operand = float(match.group(2))
    result = value + operand if match.group(1) == "+" else value * operand
    if not math.isfinite(result):
        fail("EXECUTION", "Execution failed: finite numeric result required")
    duration = round((time.perf_counter() - start) * 1000, 3)
    canonical = number_text(result)
    return dict(node_id=node_id, result=dict(type="number", value=result),
                result_sha256=sha(canonical), duration_ms=duration,
                backend="python-pinned", extra_llm_calls=0)


def parse_json(value):
    def reject_constant(_):
        raise ValueError("Non-JSON constant")
    try:
        return json.loads(value, parse_int=float, parse_float=float, parse_constant=reject_constant)
    except ValueError:
        fail("JSON", "Input must be valid JSON")


def main(args):
    if args == ["list"]:
        return dict(registry_sha256=PIN, universe=UNIVERSE, nodes=[describe(n) for n in registry()])
    if len(args) == 2 and args[0] == "inspect":
        return describe(get(args[1]))
    if len(args) == 4 and args[0] == "run" and args[2] == "--input":
        return run(args[1], parse_json(args[3]))
    fail("USAGE", "Usage: nol list | nol inspect <node-id> | nol run <node-id> --input <json>")


if __name__ == "__main__":
    try:
        print(json.dumps(main(sys.argv[1:]), ensure_ascii=False, allow_nan=False, separators=(",", ":")))
    except CLIError as error:
        print(json.dumps({"error": {"code": error.code, "message": str(error)}}, ensure_ascii=False))
        sys.exit(1)
