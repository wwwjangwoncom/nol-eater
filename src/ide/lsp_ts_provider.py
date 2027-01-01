"""TypeScript/JavaScript LSP provider spec for source-only mirrors."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

TSLS_VERSION = "6.1.0"
TS_VERSION = "5.9.3"
TSLS_ENTRY_REL = Path("typescript-language-server/lib/cli.mjs")
TSSERVER_REL = Path("typescript/lib/tsserver.js")
DEFAULT_INCLUDES = ("**/*.js", "**/*.jsx", "**/*.mjs", "**/*.cjs", "**/*.ts", "**/*.tsx")
LANGUAGE_IDS: dict[str, str] = {
    ".js": "javascript", ".jsx": "javascriptreact",
    ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".tsx": "typescriptreact",
}

def _safe_under(root: Path, rel: Path) -> Path:
    base = root.resolve(strict=False)
    target = (base / rel).resolve(strict=False)
    if target == base or base not in target.parents:
        raise ValueError(f"Path escapes root: {rel}")
    return target

def build_tsconfig(includes: Sequence[str] = DEFAULT_INCLUDES) -> dict[str, Any]:
    clean: list[str] = []
    for pat in includes:
        p = Path(pat)
        if p.is_absolute() or ".." in p.parts:
            raise ValueError(f"Invalid mirror include pattern: {pat}")
        clean.append(pat)
    return {
        "compilerOptions": {
            "noEmit": True, "strict": True, "allowJs": True, "checkJs": True,
            "skipLibCheck": True, "types": [], "plugins": [],
        },
        "typeAcquisition": {"enable": False, "include": [], "exclude": []},
        "include": clean,
        "exclude": ["**/node_modules/**", "**/.git/**"],
    }

def build_ts_provider_spec(
    mirror_root: Path | str,
    node_executable: Path | str,
    node_modules_dir: Path | str,
    *,
    write_config: bool = True,
    includes: Sequence[str] = DEFAULT_INCLUDES,
) -> dict[str, Any]:
    node = Path(node_executable)
    if not node.is_absolute():
        raise ValueError("node_executable must be an explicit absolute path")
    nm = Path(node_modules_dir)
    entry = _safe_under(nm, TSLS_ENTRY_REL)
    tsserver = _safe_under(nm, TSSERVER_REL)
    if write_config:
        cfg_path = _safe_under(Path(mirror_root), Path("tsconfig.json"))
        cfg_path.write_text(json.dumps(build_tsconfig(includes), indent=2) + "\n", encoding="utf-8")
    prefs = {"includePackageJsonAutoImports": "off", "includeCompletionsForModuleExports": False}
    return {
        "argv": [str(node), str(entry), "--stdio"],
        "settings": {
            "typescript": {"tsserver": {"path": str(tsserver)}, "preferences": prefs, "suggest": {"autoImports": False}},
            "javascript": {"preferences": prefs, "suggest": {"autoImports": False}},
        },
        "init_options": {
            "tsserver": {"path": str(tsserver), "useSeparateSyntaxServer": False},
            "disableAutomaticTypingAcquisition": True,
            "plugins": [],
            "preferences": prefs,
        },
        "languageIds": dict(LANGUAGE_IDS),
    }
