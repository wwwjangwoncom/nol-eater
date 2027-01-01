"""Pure extraction of module/path facts from a pinned Rust Analyzer `parse --json` AST.

Scope: module/file declaration graph and path references only (no function,
trait, or macro-expansion semantics).
"""

from __future__ import annotations

from typing import Any

MAX_NODES = 200_000
MAX_DEPTH = 256
MAX_MODULES = 10_000
MAX_PATHS = 25_000
MAX_ISSUES = 5_000

_SEGMENT_TOKENS = frozenset({"IDENT", "CRATE_KW", "SELF_KW", "SUPER_KW", "SELF_TYPE_KW"})
_MACRO_NODES = frozenset({"MACRO_CALL", "MACRO_RULES", "MACRO_DEF"})
_UNSUPPORTED_ITEM_ATTRS = frozenset({"cfg", "cfg_attr", "derive"})


def _line_of(node: dict[str, Any]) -> int:
    start = node.get("start")
    if isinstance(start, (list, tuple)) and len(start) >= 2 and isinstance(start[1], int):
        return start[1] + 1
    return 0


def _children(node: dict[str, Any]) -> list[dict[str, Any]]:
    ch = node.get("children")
    return ch if isinstance(ch, list) else []


def _is_node(obj: Any, kind: str | None = None) -> bool:
    if not isinstance(obj, dict) or obj.get("type") != "Node":
        return False
    return kind is None or obj.get("kind") == kind


def _is_token(obj: Any, kind: str | None = None) -> bool:
    if not isinstance(obj, dict) or obj.get("type") != "Token":
        return False
    return kind is None or obj.get("kind") == kind


def _first_ident(node: dict[str, Any]) -> str | None:
    for child in _children(node):
        if _is_token(child, "IDENT") and isinstance(child.get("text"), str):
            return child["text"]
    return None


def _path_segments(path_node: dict[str, Any]) -> list[str] | None:
    """Flatten a left-nested rust-analyzer PATH node into identifier segments."""
    segments: list[str] = []
    cur: dict[str, Any] | None = path_node
    depth = 0
    while cur is not None:
        depth += 1
        if depth > MAX_DEPTH:
            return None
        nested: dict[str, Any] | None = None
        seg_text: str | None = None
        for child in _children(cur):
            if _is_node(child, "PATH"):
                nested = child
            elif _is_node(child, "PATH_SEGMENT"):
                for part in _children(child):
                    if _is_node(part, "NAME_REF"):
                        for tok in _children(part):
                            if _is_token(tok) and tok.get("kind") in _SEGMENT_TOKENS:
                                text = tok.get("text")
                                if isinstance(text, str):
                                    seg_text = text
                                    break
        if seg_text is not None:
            segments.append(seg_text)
        cur = nested
    segments.reverse()
    return segments if segments else None


def _unquote_simple_string(raw: str) -> str | None:
    if len(raw) < 2 or not (raw.startswith('"') and raw.endswith('"')):
        return None
    inner = raw[1:-1]
    if not inner or "\\" in inner or any(ord(c) < 0x20 for c in inner):
        return None
    if inner.startswith("/") or ":" in inner:
        return None
    parts = inner.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return None
    return inner


def _inspect_attr(
    attr_node: dict[str, Any],
    *,
    is_module: bool,
) -> tuple[str | None, list[tuple[str, int]]]:
    """Return (path_override, issues) for an ATTR node."""
    line = _line_of(attr_node)
    issues: list[tuple[str, int]] = []
    path_override: str | None = None

    # Only inert built-in presentation/lint attributes are accepted without a
    # semantic unknown. Every other attribute may configure or generate code.
    safe={"allow","warn","deny","forbid","doc","deprecated","must_use","inline","cold","repr","non_exhaustive"}
    for child in _children(attr_node):
        if not _is_node(child):continue
        kind=child.get("kind")
        if kind in {"CFG_META","CFG_ATTR_META"}:
            issues.append(("unsupported:conditional_attribute",line));continue
        name,literal=_parse_kv_meta(child)
        if name=="path" and is_module and kind=="KEY_VALUE_META":
            simple=_unquote_simple_string(literal) if literal is not None else None
            if simple is None:issues.append(("hold:invalid_module_path_override",line))
            else:path_override=simple
        elif name not in safe or kind not in {"TOKEN_TREE_META","PATH_META","KEY_VALUE_META"}:
            issues.append(("unsupported:attribute_semantics",line))
    return path_override, issues


def _parse_kv_meta(kv_node: dict[str, Any]) -> tuple[str | None, str | None]:
    name: str | None = None
    literal: str | None = None
    for child in _children(kv_node):
        if _is_node(child, "PATH") and name is None:
            segs = _path_segments(child)
            if segs:
                name = segs[-1]
        elif _is_node(child, "LITERAL") and literal is None:
            for tok in _children(child):
                if _is_token(tok, "STRING") and isinstance(tok.get("text"), str):
                    literal = tok["text"]
    return name, literal


def _structural_issues(tree):
    stack=[tree]; closers=[]; seen=0
    opening={"L_PAREN":"R_PAREN","L_BRACK":"R_BRACK","L_CURLY":"R_CURLY"}
    closing=set(opening.values())
    while stack:
        obj=stack.pop();seen+=1
        if seen>MAX_NODES:return [{"reason":"hold:ast_node_bound","line":0}]
        if type(obj) is not dict:return [{"reason":"hold:malformed_ast_node","line":0}]
        kind=obj.get("kind")
        if kind=="ERROR":return [{"reason":"hold:ast_error","line":_line_of(obj)}]
        if obj.get("type")=="Token":
            if kind in opening:closers.append(opening[kind])
            elif kind in closing:
                if not closers or closers.pop()!=kind:return [{"reason":"hold:unbalanced_delimiter","line":_line_of(obj)}]
        else:
            children=obj.get("children",[])
            if type(children) is not list:return [{"reason":"hold:malformed_children","line":_line_of(obj)}]
            stack.extend(reversed(children))
    return [{"reason":"hold:unbalanced_delimiter","line":0}] if closers else []

def extract(tree: Any) -> dict[str, Any]:
    """Extract module declarations, paths, and semantic/structural issues."""
    modules: list[dict[str, Any]] = []
    paths: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []

    def add_issue(reason: str, line: int) -> None:
        if len(issues) < MAX_ISSUES:
            issues.append({"reason": reason, "line": line})

    def add_module(
        context: list[str],
        name: str,
        external: bool,
        path_override: str | None,
        line: int,
    ) -> None:
        if len(modules) < MAX_MODULES:
            modules.append(
                {
                    "context": context,
                    "name": name,
                    "external": external,
                    "path_override": path_override,
                    "line": line,
                }
            )
        else:
            add_issue("cap:max_modules_exceeded", line)

    def add_path(
        context: list[str],
        segments: list[str],
        kind: str,
        line: int,
    ) -> None:
        if len(paths) < MAX_PATHS:
            paths.append(
                {
                    "context": context,
                    "segments": segments,
                    "kind": kind,
                    "line": line,
                }
            )
        else:
            add_issue("cap:max_paths_exceeded", line)

    if not isinstance(tree, dict) or tree.get("type") != "Node" or tree.get("kind")!="SOURCE_FILE" or not isinstance(tree.get("children"), list):
        add_issue("hold:malformed_ast_root", 0)
        return {"modules": modules, "paths": paths, "issues": issues}

    issues.extend(_structural_issues(tree))
    # Stack items: (node, context_tuple, depth, in_use_tree, skip_nested_path)
    stack: list[tuple[dict[str, Any], tuple[str, ...], int, bool, bool]] = [
        (tree, (), 0, False, False)
    ]
    visited = 0

    while stack:
        node, ctx, depth, in_use, skip_path = stack.pop()
        visited += 1
        if visited > MAX_NODES:
            add_issue("hold:max_nodes_exceeded", _line_of(node))
            break
        if depth > MAX_DEPTH:
            add_issue("hold:max_depth_exceeded", _line_of(node))
            continue

        if not isinstance(node, dict):
            add_issue("hold:malformed_ast_node", 0)
            continue

        ntype = node.get("type")
        kind = node.get("kind")
        line = _line_of(node)

        if ntype == "Token":
            if kind == "ERROR":
                add_issue("hold:ast_error_token", line)
            continue

        if ntype != "Node" or not isinstance(kind, str):
            add_issue("hold:malformed_ast_node", line)
            continue

        if kind == "ERROR":
            add_issue("hold:ast_error_node", line)
            continue

        if kind == "EXTERN_CRATE":
            add_issue("unsupported:extern_crate", line)
            continue

        if kind in _MACRO_NODES:
            add_issue(f"unsupported:{kind.lower()}", line)
            # Check for include!-like macro call without emitting source text.
            if kind == "MACRO_CALL":
                for ch in _children(node):
                    if _is_node(ch, "PATH"):
                        segs = _path_segments(ch)
                        if segs and segs[-1] in ("include", "include_str", "include_bytes"):
                            add_issue(f"unsupported:macro_{segs[-1]}", line)
                        break
            continue

        if kind == "ATTR":
            _, attr_issues = _inspect_attr(node, is_module=False)
            for reason, iline in attr_issues:
                add_issue(reason, iline)
            continue

        if kind == "MODULE":
            mod_name: str | None = None
            has_semi = False
            item_list: dict[str, Any] | None = None
            path_override: str | None = None
            path_override_count = 0

            for ch in _children(node):
                if _is_node(ch, "NAME"):
                    mod_name = _first_ident(ch)
                elif _is_token(ch, "SEMICOLON"):
                    has_semi = True
                elif _is_node(ch, "ITEM_LIST"):
                    item_list = ch
                elif _is_node(ch, "ATTR"):
                    ov, attr_issues = _inspect_attr(ch, is_module=True)
                    if ov is not None:
                        path_override_count += 1
                        if path_override_count > 1:
                            add_issue("hold:multiple_module_path_overrides", _line_of(ch))
                        else:
                            path_override = ov
                    for reason, iline in attr_issues:
                        add_issue(reason, iline)

            if not mod_name:
                add_issue("hold:module_missing_name", line)
                continue

            if item_list is not None:
                add_module(list(ctx), mod_name, False, path_override, line)
                new_ctx = ctx + (mod_name,)
                ch_list = _children(item_list)
                for ch in reversed(ch_list):
                    if isinstance(ch, dict):
                        stack.append((ch, new_ctx, depth + 1, False, False))
            elif has_semi:
                add_module(list(ctx), mod_name, True, path_override, line)
            else:
                add_issue("hold:module_missing_body_or_semicolon", line)
            continue

        if kind == "USE_TREE":
            in_use_next = True
            has_group = False
            has_rename = False
            has_glob = False
            for ch in _children(node):
                if _is_node(ch, "USE_TREE_LIST"):
                    has_group = True
                elif _is_node(ch, "RENAME"):
                    has_rename = True
                elif _is_token(ch, "STAR"):
                    has_glob = True
            if has_group:
                add_issue("hold:use_tree_group_unresolved", line)
            if has_rename:
                add_issue("hold:use_tree_rename_unresolved", line)
            if has_glob:
                add_issue("hold:use_tree_glob_unresolved", line)
            for ch in reversed(_children(node)):
                if isinstance(ch, dict) and not _is_node(ch,"USE_TREE_LIST"):
                    stack.append((ch, ctx, depth + 1, in_use_next, False))
            continue

        if kind == "PATH":
            if not skip_path:
                segs = _path_segments(node)
                if segs is not None:
                    if in_use or len(segs)>1:add_path(list(ctx), segs, "use" if in_use else "qualified", line)
                else:
                    add_issue("hold:malformed_path", line)
            # Do not re-emit nested PATH prefixes as separate paths.
            for ch in reversed(_children(node)):
                if isinstance(ch, dict):
                    if _is_node(ch, "PATH"):
                        stack.append((ch, ctx, depth + 1, in_use, True))
                    else:
                        stack.append((ch, ctx, depth + 1, in_use, False))
            continue

        ch_list = node.get("children")
        if ch_list is None:
            continue
        if not isinstance(ch_list, list):
            add_issue("hold:malformed_ast_children", line)
            continue
        for ch in reversed(ch_list):
            if isinstance(ch, dict):
                stack.append((ch, ctx, depth + 1, in_use, False))

    unique={}
    for p in paths:
        key=(tuple(p["context"]),tuple(p["segments"]),p["kind"])
        if key not in unique:unique[key]=p
    return {"modules": modules, "paths": list(unique.values()), "issues": issues}
