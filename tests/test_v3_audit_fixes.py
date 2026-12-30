import pathlib
import shutil
import subprocess
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import patec_bench
from v3 import bench as v3_bench
from v3 import core as v3_core
from v3 import engine as v3_engine


class TestGraphCacheAndPoll(unittest.TestCase):
    def test_execute_cache_key_binds_source_bytes(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            src = d / "input.txt"
            cache_path = d / "cache.json"
            doc = {"nodes": [{"id": "a", "op": "sha", "file": "input.txt", "deps": []}]}

            src.write_text("v1", encoding="utf-8")
            d1 = v3_bench.execute(doc, cache_path)
            d1_repeat = v3_bench.execute(doc, cache_path)
            self.assertEqual(d1, d1_repeat)

            src.write_text("v2", encoding="utf-8")
            d2 = v3_bench.execute(doc, cache_path)
            self.assertNotEqual(d1, d2)

    def test_poll_missing_file_raises_without_partial_mutation(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            f1 = d / "f1.txt"
            f2 = d / "f2.txt"
            f1.write_text("orig1", encoding="utf-8")
            f2.write_text("orig2", encoding="utf-8")
            doc = {
                "nodes": [
                    {"id": "n1", "op": "sha", "file": "f1.txt", "deps": []},
                    {"id": "n2", "op": "sha", "file": "f2.txt", "deps": []},
                ]
            }
            g = v3_engine.Graph(doc, d)
            g.execute()

            f1.write_text("updated1", encoding="utf-8")
            f2.unlink()

            with self.assertRaises(FileNotFoundError):
                g.poll()

            # Must not have partially mutated n1 before n2 failed.
            self.assertEqual(g.nodes["n1"]["value"], "orig1")
            self.assertEqual(g.sources["n1"], b"orig1")

    def test_invalid_utf8_is_typed_hold_without_partial_mutation(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            f1, f2 = d / "f1.txt", d / "f2.txt"
            f1.write_bytes(b"first")
            f2.write_bytes(b"second")
            doc = {"nodes": [{"id": "n1", "op": "sha", "file": "f1.txt", "deps": []},
                             {"id": "n2", "op": "sha", "file": "f2.txt", "deps": []}]}
            g = v3_engine.Graph(doc, d)
            g.execute()
            before = dict(g.values)
            f1.write_bytes(b"new")
            f2.write_bytes(bytes([255]))
            with self.assertRaisesRegex(ValueError, "HOLD:SOURCE_INVALID_UTF8"):
                g.poll()
            self.assertEqual(g.nodes["n1"]["value"], "first")
            self.assertEqual(g.values, before)
            with self.assertRaisesRegex(ValueError, "HOLD:SOURCE_INVALID_UTF8"):
                v3_engine.Graph(doc, d)

    def test_poll_permission_error_raises_without_partial_mutation(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            f1 = d / "f1.txt"
            f2 = d / "f2.txt"
            f1.write_text("orig1", encoding="utf-8")
            f2.write_text("orig2", encoding="utf-8")
            doc = {
                "nodes": [
                    {"id": "n1", "op": "sha", "file": "f1.txt", "deps": []},
                    {"id": "n2", "op": "sha", "file": "f2.txt", "deps": []},
                ]
            }
            g = v3_engine.Graph(doc, d)
            g.execute()

            def fake_source_bytes(p):
                if pathlib.Path(p).name == "f2.txt":
                    raise PermissionError("denied")
                return b"updated1"

            with mock.patch.object(v3_engine, "source_bytes", side_effect=fake_source_bytes):
                with self.assertRaises(PermissionError):
                    g.poll()

            self.assertEqual(g.nodes["n1"]["value"], "orig1")
            self.assertEqual(g.sources["n1"], b"orig1")


class TestPatecBenchAuditFixes(unittest.TestCase):
    def test_score_rejects_empty_and_unequal(self):
        with self.assertRaises(ValueError):
            patec_bench.score([], [])
        with self.assertRaises(ValueError):
            patec_bench.score(["other"], ["other", "HOLD"])

    def test_run_arm_rejects_empty_and_unequal(self):
        with self.assertRaises(ValueError):
            patec_bench.run_arm(lambda _: "HOLD", [], [])
        case = {"id": "c1", "task": "lead", "text": "x", "variant": "normal"}
        with self.assertRaises(ValueError):
            patec_bench.run_arm(lambda _: "HOLD", [case], ["HOLD", "HOLD"])

    def test_validate_fixture_gold_explicit_errors(self):
        c1 = {"id": "1", "task": "lead", "text": "a", "variant": "normal"}
        c2 = {"id": "2", "task": "lead", "text": "b", "variant": "normal"}
        g1 = {"id": "1", "label": "other"}
        g2 = {"id": "2", "label": "other"}

        patec_bench.validate_fixture_gold([c1, c2], [g1, g2])

        with self.assertRaises(ValueError):
            patec_bench.validate_fixture_gold([], [])
        with self.assertRaises(ValueError):
            patec_bench.validate_fixture_gold([c1], [g1, g2])
        with self.assertRaises(ValueError):
            patec_bench.validate_fixture_gold([c1, c2], [g2, g1])
        with self.assertRaises(ValueError):
            patec_bench.validate_fixture_gold([c1, c1], [g1, g1])

    def test_resolve_out_dir_fresh_and_rejects_overwrite_or_archived(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            reports = pathlib.Path(tmp) / "reports"
            archived = reports / "patec-3way-proof"
            archived.mkdir(parents=True)

            fresh = patec_bench.resolve_out_dir(None, reports_root=reports)
            self.assertTrue(fresh.is_dir())
            self.assertEqual(fresh.parent, reports.resolve())
            self.assertNotEqual(fresh, archived.resolve())

            with self.assertRaises(ValueError):
                patec_bench.resolve_out_dir(archived, reports_root=reports)
            with self.assertRaises(ValueError):
                patec_bench.resolve_out_dir(archived / "sub", reports_root=reports)

            existing = pathlib.Path(tmp) / "existing"
            existing.mkdir()
            with self.assertRaises(FileExistsError):
                patec_bench.resolve_out_dir(existing, reports_root=reports)

            custom = pathlib.Path(tmp) / "custom_new"
            created = patec_bench.resolve_out_dir(custom, reports_root=reports)
            self.assertEqual(created, custom.resolve())
            self.assertTrue(created.is_dir())

    def test_manifest_relpath_portable_outside_root(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = pathlib.Path(tmp) / "ext_out"
            out_dir.mkdir()
            f = out_dir / "bench_summary.json"
            f.write_text("{}", encoding="utf-8")
            rel = patec_bench.manifest_relpath(f, ROOT, out_dir)
            self.assertEqual(rel, "bench_summary.json")

    def test_evaluate_arm_a_rejects_duplicates_and_malformed_rows(self):
        cases = [
            {"id": "c1", "task": "lead", "text": "x", "variant": "normal"},
            {"id": "c2", "task": "lead", "text": "y", "variant": "drift"},
        ]
        gold = [{"id": "c1", "label": "qualified"}, {"id": "c2", "label": "other"}]

        valid = [
            {"id": "c1", "label": "qualified", "elapsed_ms": 10.0, "usage": {"input_tokens": 10, "output_tokens": 2}},
            {"id": "c2", "label": "other", "elapsed_ms": 12.0, "usage": {"input_tokens": 10, "output_tokens": 2}},
        ]
        accepted, metrics = patec_bench.evaluate_arm_a(valid, cases, gold)
        self.assertEqual(len(accepted), 2)
        self.assertEqual(metrics["n"], 2)
        self.assertEqual(metrics["accuracy"], 1.0)

        # Duplicate accepted ID
        with self.assertRaises(ValueError):
            patec_bench.evaluate_arm_a([valid[0], valid[0]], cases, gold)

        # Malformed non-dict row
        with self.assertRaises(ValueError):
            patec_bench.evaluate_arm_a(["not-a-dict"], cases, gold)

        # Unknown ID
        with self.assertRaises(ValueError):
            patec_bench.evaluate_arm_a([{"id": "unknown", "label": "other"}], cases, gold)

        # Missing / invalid label
        with self.assertRaises(ValueError):
            patec_bench.evaluate_arm_a([{"id": "c1", "label": None}], cases, gold)

        # Malformed usage
        with self.assertRaises(ValueError):
            patec_bench.evaluate_arm_a([{"id": "c1", "label": "qualified", "usage": "bad"}], cases, gold)


class TestJsExtractorAndCoreMigrate(unittest.TestCase):
    def test_js_extractor_rejects_extra_tab_fields(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        tsv = (
            "lead\tintent=buy;machine=rolling_mill;verified=1\n"
            "lead\tintent=buy;machine=rolling_mill;verified=1\textra\n"
            "lead\n"
        )
        proc = subprocess.run(
            [node, str(ROOT / "tools/patec_extract.mjs")],
            input=tsv.encode("utf-8"),
            capture_output=True,
            check=True,
            timeout=30,
        )
        lines = proc.stdout.decode("utf-8").splitlines()
        self.assertEqual(lines, ["qualified", "HOLD", "HOLD"])

    def test_core_migrate_preserves_semantics(self):
        self.assertEqual(
            v3_core.core({"op": "migrate", "a": {"text": "hi"}, "b": [1, 3]}),
            [{"value": "hi"}, {"payload": "hi"}],
        )
        self.assertEqual(
            v3_core.core({"op": "migrate", "a": {"payload": "hi"}, "b": [3, 1]}),
            [{"value": "hi"}, {"text": "hi"}],
        )


if __name__ == "__main__":
    unittest.main()
