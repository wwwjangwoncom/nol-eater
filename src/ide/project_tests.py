"""Project test explorer core: AST-only discovery and approved, contained unittest runs.

Discovery never imports or executes workspace code. Running requires explicit human
approval plus an enabled Terminal, and only ever launches the fixed invocation
``<sys.executable> -I -B <project_test_runner.py> <validated/relative/path.py>``; the runner
imports stdlib unittest in isolated mode and loads exactly that file by path.
"""
import ast
import pathlib
import re
import sys
import warnings

MAX_FILE_BYTES = 256 * 1024
MAX_DIRS = 2000
MAX_FILES = 500
MAX_TESTS = 2000
MAX_OUTPUT_POLL = 200_000
MAX_DIAGNOSTICS = 100
SKIP_DIRS = {".git", "private", "build", "node_modules", "cache", ".cache", "__pycache__",
             ".venv", "venv", ".tox", ".pytest_cache", ".mypy_cache", "dist"}
RUNNER = pathlib.Path(__file__).resolve().with_name("project_test_runner.py")
_FILE = re.compile(r"(?:test_.*|.*_test)\.py", re.I)
_SAFE_PATH = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:/[A-Za-z_][A-Za-z0-9_]*)*\.py")
_SAFE_EXE = re.compile(r"[A-Za-z0-9 _.\-:\\/+]+")
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

SUPPORTED = {
    "language": "python",
    "discovery": "static ast.parse only; files are never imported or executed",
    "files": "UTF-8 files named test_*.py or *_test.py, <=256 KiB, plain identifier path components",
    "unittest": "top-level classes with a base spelled TestCase or *.TestCase; methods named test* "
                "(def / async def); nested classes, dynamic generation and aliased bases are not seen",
    "pytest": "top-level test_* functions and Test* classes are listed as framework=pytest, "
              "runnable=false (HOLD: pytest execution is not supported or verified)",
    "run": "unittest only, whole file (no per-test selection); mixed files run their unittest tests only",
    "skipped_dirs": sorted(SKIP_DIRS),
}


def _base_is_testcase(b):
    return (isinstance(b, ast.Name) and b.id == "TestCase") or \
           (isinstance(b, ast.Attribute) and b.attr == "TestCase")


def _is_test_fn(n):
    return isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")


def _scan(path, text):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree = ast.parse(text, filename=path)
    out = []
    for n in tree.body:
        if isinstance(n, ast.ClassDef):
            if any(_base_is_testcase(b) for b in n.bases):
                for m in n.body:
                    if _is_test_fn(m):
                        out.append(("unittest", f"{n.name}.{m.name}", m.lineno))
            elif n.name.startswith("Test") and not any(
                    isinstance(m, ast.FunctionDef) and m.name == "__init__" for m in n.body):
                for m in n.body:
                    if _is_test_fn(m):
                        out.append(("pytest", f"{n.name}.{m.name}", m.lineno))
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_"):
            out.append(("pytest", n.name, n.lineno))
    return out


class ProjectTests:
    def __init__(self, workspace, terminal):
        self.workspace = workspace
        self.terminal = terminal
        root = getattr(terminal, "root", None)
        if root is None or pathlib.Path(root).resolve() != pathlib.Path(workspace.root).resolve():
            raise ValueError("Terminal and workspace roots differ")
        self._runs = {}

    def dispatch(self, action, payload=None):
        payload = {} if payload is None else payload
        if not isinstance(payload, dict):
            raise ValueError("Invalid payload")
        if action == "discover":
            return self.discover()
        if action == "run":
            return self.run(payload.get("path"), payload.get("approved"))
        if action == "poll":
            return self.poll(payload.get("id"), payload.get("cursor", 0))
        if action == "cancel":
            return self.cancel(payload.get("id"))
        raise ValueError("Unknown action")

    # ---- discovery -------------------------------------------------------------
    def _candidates(self):
        pending, files, dirs, truncated = [""], [], 0, False
        while pending:
            rel = pending.pop()
            dirs += 1
            if dirs > MAX_DIRS:
                return files, True
            try:
                entries = self.workspace.tree(rel)["entries"]
            except (OSError, ValueError, PermissionError):
                continue
            for e in entries:
                if e["type"] == "directory":
                    if e["name"].casefold() not in SKIP_DIRS:
                        pending.append(e["path"])
                elif _FILE.fullmatch(e["name"]):
                    files.append(e["path"])
                    if len(files) > MAX_FILES:
                        return sorted(files)[:MAX_FILES], True
        return sorted(files), truncated

    def _file_tests(self, path):
        try:
            text = self.workspace.read(path)["text"]
            if len(text.encode("utf-8")) > MAX_FILE_BYTES:
                return None, "too large"
            return _scan(path, text), None
        except SyntaxError as e:
            return None, f"syntax error line {e.lineno or 1}"
        except (OSError, ValueError, PermissionError, RecursionError, MemoryError, UnicodeError) as e:
            return None, type(e).__name__

    def discover(self):
        candidates, truncated = self._candidates()
        tests, files, skipped = [], [], []
        for path in candidates:
            found, err = self._file_tests(path)
            if found is None:
                skipped.append({"path": path, "reason": err})
                continue
            if not found:
                continue
            runnable = any(f == "unittest" for f, _, _ in found)
            files.append({"path": path, "runnable": runnable,
                          "hold": None if runnable else "HOLD: pytest execution unsupported"})
            for fw, name, line in sorted(found, key=lambda t: (t[2], t[1])):
                if len(tests) >= MAX_TESTS:
                    truncated = True
                    break
                tests.append({"id": f"{path}::{name}", "path": path, "name": name, "line": line,
                              "framework": fw, "runnable": fw == "unittest"})
        return {"status": "OK", "files": files, "tests": tests, "skipped": skipped,
                "truncated": truncated, "supported": SUPPORTED}

    # ---- run -------------------------------------------------------------------
    def _command(self, path):
        exe = str(sys.executable)
        runner = str(RUNNER)
        if not _SAFE_EXE.fullmatch(exe) or not _SAFE_EXE.fullmatch(runner) or not RUNNER.is_file() \
                or not _SAFE_PATH.fullmatch(path):
            raise ValueError("Unsafe executable, runner or test path")
        q = (lambda s: f'"{s}"') if self.terminal.default == "cmd" else (lambda s: "'" + s + "'")
        return f"{q(exe)} -I -B {q(runner)} {q(path)}"

    def run(self, path, approved):
        if approved is not True:
            raise PermissionError("Human approval required (approved: true)")
        if not getattr(self.terminal, "enabled", False):
            raise PermissionError("Terminal disabled; launch with --allow-shell")
        if not isinstance(path, str) or not _SAFE_PATH.fullmatch(path):
            raise ValueError("Unsafe or invalid test path")
        if any(part.casefold() in SKIP_DIRS for part in path.split("/")[:-1]) or path not in self._candidates()[0]:
            raise ValueError("Test path outside bounded discovery scope")
        found, err = self._file_tests(path)
        if found is None:
            raise ValueError(f"Not a discoverable test file: {err}")
        if not any(f == "unittest" for f, _, _ in found):
            if found:
                return {"status": "HOLD", "reason": "pytest execution unsupported", "supported": SUPPORTED}
            raise ValueError("No tests discovered in file")
        if not _FILE.fullmatch(path.rsplit("/", 1)[-1]):
            raise ValueError("Not a test file name")
        started = self.terminal.start(self._command(path))
        self._runs = {k:v for k,v in self._runs.items() if k in self.terminal.jobs}
        self._runs[started["id"]] = {"path": path, "cancelled": False}
        return {"status": "STARTED", "id": started["id"], "path": path, "supported": SUPPORTED}

    @staticmethod
    def _clean(s):  # length-preserving so terminal cursors stay valid
        return _CTRL.sub("?", s)

    def poll(self, run_id, cursor=0):
        run = self._runs.get(run_id)
        if run is None:
            raise ValueError("Unknown run")
        if type(cursor) is not int:
            raise ValueError("Invalid cursor")
        r = self.terminal.poll(run_id, cursor)
        out = self._clean(r["output"][:MAX_OUTPUT_POLL])
        next_cursor = cursor + len(out)
        diags = []
        for d in r["diagnostics"][:MAX_DIAGNOSTICS]:
            diags.append({"path": d["path"], "line": d["line"], "column": d.get("column", 1),
                          "message": self._clean(d["message"])})
        res = {"id": run_id, "path": run["path"], "output": out, "cursor": next_cursor,
               "done": r["done"], "exit_code": r["exit_code"], "diagnostics": diags}
        if not r["done"]:
            res["status"] = "RUNNING"
        else:
            full = self.terminal.poll(run_id, 0)["output"]
            ran = re.search(r"^Ran (\d+) tests? in ", full, re.M)
            summary = None
            for m in re.finditer(r"^NOL-RESULT run=(\d+) skipped=(\d+)", full, re.M):
                summary = m
            total = int(ran[1]) if ran else 0
            skipped = int(summary[2]) if summary else 0
            if run["cancelled"] and r["exit_code"] != 0:
                res["status"] = "CANCELLED"
            elif r["exit_code"] != 0:
                res["status"] = "FAIL"
            elif summary is None or total == 0:
                res["status"] = "NO_TESTS"
            elif skipped >= total:
                res["status"] = "SKIPPED"
            else:
                res["status"] = "PASS"
            res["tests_run"] = total
            res["tests_skipped"] = skipped
            res["tests_executed"] = max(total - skipped, 0)
        return res

    def cancel(self, run_id):
        run = self._runs.get(run_id)
        if run is None:
            raise ValueError("Unknown run")
        if self.terminal.poll(run_id, 0)["done"]:
            # Already finished: its real result must not be relabelled as cancelled.
            return {"id": run_id, "cancel_requested": False, "done": True}
        run["cancelled"] = True  # set first so a poll racing the kill cannot report FAIL
        try:
            r = self.terminal.cancel(run_id)
        except BaseException:
            run["cancelled"] = False
            raise
        if not r.get("cancel_requested"):
            run["cancelled"] = False
        return {"id": run_id, "cancel_requested": bool(r.get("cancel_requested")), "done": r["done"]}
