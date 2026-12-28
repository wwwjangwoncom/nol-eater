def verify_registry_growth(baseline, current, inspect):
    import re

    backends = {
        "python": "py",
        "javascript": "mjs",
    }
    row_keys = {"id", "backend", "module", "source_sha256"}
    description_keys = {"id", "backend", "source_sha256"}

    def validate_rows(rows, name):
        assert isinstance(rows, list), f"{name} must be a list"
        by_key = {}
        module_hashes = {}
        hash_modules = {}
        for row in rows:
            assert isinstance(row, dict) and set(row) == row_keys, (
                f"malformed {name} row"
            )
            ident, backend, module, digest = (
                row["id"], row["backend"], row["module"], row["source_sha256"]
            )
            assert isinstance(ident, str) and re.fullmatch(r"[a-z][a-z0-9_.-]{1,120}\.v1", ident), f"invalid {name} id"
            assert isinstance(backend, str) and backend in backends, f"invalid {name} backend"
            assert isinstance(module, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,63}\." + backends[backend], module), (
                f"unsafe or mismatched {name} module"
            )
            assert isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest), (
                f"invalid {name} SHA256"
            )
            key = (backend, ident)
            assert key not in by_key, f"duplicate {name} key: {key}"
            by_key[key] = row
            module_key = (backend, module)
            assert module_hashes.setdefault(module_key, digest) == digest, (
                f"conflicting hashes for {module_key}"
            )
            hash_key = (backend, digest)
            assert hash_modules.setdefault(hash_key, module) == module, (
                f"hash maps to multiple modules: {hash_key}"
            )
        return by_key

    old = validate_rows(baseline, "baseline")
    new = validate_rows(current, "current")
    for key, pinned in old.items():
        assert key in new, f"missing baseline row: {key}"
        assert new[key] == pinned, f"changed baseline row: {key}"

    new_keys = sorted(set(new) - set(old))
    for backend, ident in new_keys:
        description = inspect(backend, ident)
        assert isinstance(description, dict) and description_keys <= set(description), (
            f"malformed CLI description: {(backend, ident)}"
        )
        assert description["id"] == ident, f"CLI id mismatch: {(backend, ident)}"
        assert description["backend"] == backend + "-automation", f"CLI backend mismatch: {(backend, ident)}"
        assert description["backend"] in ("python-automation","javascript-automation"), f"invalid CLI backend: {(backend, ident)}"
        assert isinstance(description["source_sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", description["source_sha256"]), (
            f"invalid CLI SHA256: {(backend, ident)}"
        )
        assert description["source_sha256"] == new[(backend, ident)]["source_sha256"], (
            f"CLI pin mismatch: {(backend, ident)}"
        )

    return {
        "baseline_count": len(old),
        "current_count": len(new),
        "new_count": len(new_keys),
        "new_inspect_calls": len(new_keys),
        "new_ids": new_keys,
    }
