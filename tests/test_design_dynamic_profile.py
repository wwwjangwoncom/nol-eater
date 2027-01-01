import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import design_dynamic_replay as dyn

class ReviewedDynamicProfileTests(unittest.TestCase):
    def test_current_reviewed_profile_and_route(self):
        profile,snapshot=dyn.load_snapshot(ROOT)
        self.assertEqual(len(snapshot),20)
        self.assertEqual(dyn.sha(dyn.PROFILE.read_bytes()),dyn.PROFILE_SHA)
        self.assertIn("/docs/demo/index.html",snapshot)
        self.assertIsNotNone(dyn.routed_asset(snapshot,"GET",dyn.ORIGIN+"/docs/demo/index.html"))
        for method,url in (
            ("POST",dyn.ORIGIN+"/docs/demo/index.html"),("GET","https://nol-dynamic.invalid/docs/demo/index.html"),
            ("GET","http://example.invalid/docs/demo/index.html"),("GET",dyn.ORIGIN+"/docs/demo/index.html?x=1"),
            ("GET",dyn.ORIGIN+"/docs/demo/index.html#x"),("GET",dyn.ORIGIN+"/docs/demo/%69ndex.html"),
            ("GET",dyn.ORIGIN+"/docs/demo/../index.html"),("GET",dyn.ORIGIN+"/docs/demo/missing.js"),
            ("GET","http://nol-dynamic.invalid:80/docs/demo/index.html")):
            self.assertIsNone(dyn.routed_asset(snapshot,method,url))

    def test_changed_reviewed_source_and_missing_asset_fail_before_browser(self):
        profile=json.loads(dyn.PROFILE.read_bytes())
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for rel in profile["files"]:
                dest=root/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,dest)
            self.assertEqual(len(dyn.load_snapshot(root)[1]),20)
            p=root/"docs/demo/live_runner.mjs";good=p.read_bytes();p.write_bytes(good+b" ")
            with self.assertRaisesRegex(dyn.ReplayHold,"reviewed_asset_SHA_mismatch"):
                dyn.load_snapshot(root)
            p.write_bytes(good)
            p.unlink()
            with self.assertRaisesRegex(dyn.ReplayHold,"profile_asset_missing"):
                dyn.load_snapshot(root)

    def test_svg_helper_requires_exact_reviewed_bytes(self):
        from unittest.mock import patch
        self.assertIn("function auditSvgRectText",dyn.measurement_script())
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"probe.mjs";p.write_bytes(dyn.SVG_PROBE.read_bytes()+b" ")
            with patch.object(dyn,"SVG_PROBE",p):
                with self.assertRaisesRegex(dyn.ReplayHold,"svg_probe_pin_mismatch"):dyn.measurement_script()

    def test_no_unpinned_file_is_served(self):
        profile=json.loads(dyn.PROFILE.read_bytes())
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for rel in profile["files"]:
                dest=root/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,dest)
            (root/"docs/demo/unreviewed.mjs").write_bytes(b"throw new Error('unreviewed')")
            _,snapshot=dyn.load_snapshot(root)
            self.assertIsNone(dyn.routed_asset(snapshot,"GET",dyn.ORIGIN+"/docs/demo/unreviewed.mjs"))

if __name__=="__main__":
    unittest.main()
