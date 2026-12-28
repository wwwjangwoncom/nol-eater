import hashlib
import json
import re


def plan(existing, candidates):
    id_pattern = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*\.v1")
    module_patterns = {
        "python": re.compile(r"[a-z][a-z0-9_]{0,63}\.py"),
        "javascript": re.compile(r"[a-z][a-z0-9_]{0,63}\.mjs"),
    }
    hash_pattern = re.compile(r"[0-9a-f]{64}")
    fields = ("id", "backend", "module", "source_sha256")

    def index(rows, label):
        if type(rows) is not list or len(rows) > 4096:
            raise ValueError(f"{label} must be a list of at most 4096 rows")
        identities = {}
        module_pins = {}
        for position, row in enumerate(rows):
            if (type(row) is not dict or len(row) != len(fields)
                    or any(type(k) is not str or k not in fields for k in row)
                    or any(type(v) is not str for v in row.values())):
                raise ValueError(f"invalid {label} row at index {position}")
            node_id, backend, module, digest = (row[k] for k in fields)
            if (backend not in module_patterns or len(node_id)>128 or not id_pattern.fullmatch(node_id)
                    or not module_patterns[backend].fullmatch(module)
                    or not hash_pattern.fullmatch(digest)):
                raise ValueError(f"invalid {label} row at index {position}")
            key = (backend, node_id)
            if key in identities:
                if identities[key] != row:
                    raise ValueError(f"inconsistent {label} identity: {backend}/{node_id}")
                if label == "candidates":
                    raise ValueError(f"duplicate candidate: {backend}/{node_id}")
                continue
            module_key = (backend, module)
            if module_key in module_pins and module_pins[module_key] != digest:
                raise ValueError(f"inconsistent {label} module pin: {backend}/{module}")
            module_pins[module_key] = digest
            identities[key] = row.copy()
        return identities, module_pins

    current, current_pins = index(existing, "existing")
    proposed, proposed_pins = index(candidates, "candidates")
    conflicts = []
    for (backend, module), digest in proposed_pins.items():
        pinned = current_pins.get((backend, module))
        if pinned is not None and pinned != digest:
            conflicts.append(f"module pin conflict: {backend}/{module}")

    add = []
    reuse = []
    for key, row in sorted(proposed.items()):
        if key not in current:
            add.append(row)
        elif row == current[key]:
            reuse.append(current[key])
        else:
            conflicts.append(f"identity conflict: {key[0]}/{key[1]}")

    result = {
        "status": "HOLD" if conflicts else "PASS",
        "add": [] if conflicts else add,
        "reuse": reuse,
        "conflicts": sorted(conflicts),
        "external_actions": 0,
        "runtime_llm_calls": 0,
    }
    canonical = json.dumps(result, sort_keys=True, separators=(",", ":")).encode("utf-8")
    result["plan_sha256"] = hashlib.sha256(canonical).hexdigest()
    return result
