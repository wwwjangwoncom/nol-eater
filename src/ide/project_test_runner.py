"""Trusted fixed runner for the project test explorer.

Invoked only as ``python -I -B project_test_runner.py <relative/test_file.py>`` with the
workspace root as the current directory. Under ``-I`` neither the script directory nor the
working directory is on ``sys.path``, so ``import unittest`` cannot resolve to a workspace
``unittest.py``. The workspace root is added only afterwards, for the test's own imports.
The selected file is loaded by exact path (never by a module name derived from the path).
"""
import importlib.util
import os
import pathlib
import re
import sys
import sysconfig

MODULE_NAME = "nol_selected_test_module"
_SAFE_PATH = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:/[A-Za-z_][A-Za-z0-9_]*)*\.py")


def _fail(msg):
    print(f"NOL-RUNNER-ERROR {msg}", flush=True)
    return 2


def main(argv):
    if len(argv) != 2 or not _SAFE_PATH.fullmatch(argv[1]):
        return _fail("usage: project_test_runner.py <relative/test_file.py>")
    import unittest  # stdlib only: -I keeps cwd and script dir off sys.path
    stdlib = pathlib.Path(sysconfig.get_paths()["stdlib"]).resolve()
    ufile = pathlib.Path(getattr(unittest, "__file__", "") or "").resolve()
    if not ufile.is_relative_to(stdlib) or ufile.name != "__init__.py":
        return _fail("unittest did not resolve to the standard library")
    root = pathlib.Path(os.getcwd()).resolve()
    target = (root / argv[1]).resolve()
    if not target.is_file() or not target.is_relative_to(root):
        return _fail("selected test file is not inside the workspace")
    sys.path.insert(0, str(root))
    spec = importlib.util.spec_from_file_location(MODULE_NAME, str(target))
    if spec is None or spec.loader is None or pathlib.Path(spec.origin).resolve() != target:
        return _fail("cannot build an import spec for the selected file")
    module = importlib.util.module_from_spec(spec)
    sys.modules[MODULE_NAME] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        import traceback
        traceback.print_exc()
        print("NOL-RESULT run=0 skipped=0 failures=0 errors=1 loaderror=1", flush=True)
        return 1
    if pathlib.Path(getattr(module, "__file__", "") or "").resolve() != target:
        return _fail("loaded module __file__ does not match the selected file")
    suite = unittest.TestLoader().loadTestsFromModule(module)
    result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
    skipped = len(result.skipped)
    print(f"NOL-RESULT run={result.testsRun} skipped={skipped} failures={len(result.failures)} "
          f"errors={len(result.errors)}", flush=True)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
