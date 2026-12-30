"""Unit tests for tools/v32_release_gate.py. Local temp git repos only: no network, no repo data.

Real subprocesses are executed for every gate; nothing here is release evidence.
"""
import json, os, pathlib, shutil, subprocess, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import v32_release_gate as v

RAW = b"a\r\nb\x00\xff\r"
OK = v.Gate("ok", ("-c", "print('ok')"), None, None)


def git(root, *a):
    p = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], cwd=root,
                       capture_output=True, check=True)
    return p.stdout.decode().strip()


class GateCase(unittest.TestCase):
    rights = "Original source. **PUBLIC RELEASE HOLD** until owner confirms.\n"

    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM")}
        os.environ["GIT_CONFIG_GLOBAL"], os.environ["GIT_CONFIG_NOSYSTEM"] = os.devnull, "1"
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = pathlib.Path(self.tmp.name).resolve()
        git(self.root, "init", "-q")
        git(self.root, "config", "core.autocrlf", "false")
        (self.root / "NOL_TASK").mkdir()
        (self.root / "NOL_TASK/raw.bin").write_bytes(RAW)
        (self.root / "src/engine").mkdir(parents=True)
        (self.root / v.RIGHTS_FILE).write_text(self.rights, encoding="utf-8", newline="\n")
        self.base = self.commit("base")
        (self.root / "code.py").write_text("x = 1\n")
        self.baseline = self.commit("baseline")
        (self.root / "code.py").write_text("x = 2\n")
        self.head = self.commit("candidate")
        self.policy = self.make_policy()

    def tearDown(self):
        for k, val in self._env.items():
            os.environ.pop(k, None) if val is None else os.environ.__setitem__(k, val)
        self.tmp.cleanup()

    def commit(self, msg, *paths):
        git(self.root, "add", *(paths or ["-A"]))
        git(self.root, "commit", "-q", "-m", msg)
        return git(self.root, "rev-parse", "HEAD")

    def make_policy(self, gates=(OK,), refs=("0123456",)):
        return v.Policy(self.baseline, self.base, ("NOL_TASK",), refs, v.RIGHTS_FILE, tuple(gates))

    def gen(self, policy=None, ev="ev"):
        return v.generate(self.root, ev, policy or self.policy)

    def receipt(self, res):
        return self.root / res["receipt"]

    def rewrite(self, res, fn):
        p = self.receipt(res)
        r = json.loads(p.read_bytes())
        fn(r)
        p.write_bytes(v.canonical(r))
        return v.sha(p.read_bytes())


class Generate(GateCase):
    def test_hold_when_legacy_refs_and_rights_missing(self):
        res = self.gen()
        self.assertEqual(res["verdict"], "HOLD")
        self.assertEqual(res["hold_reasons"], ["LEGACY_REF_MISSING:0123456", "REDISTRIBUTION_RIGHTS_NOT_ESTABLISHED"])
        r = json.loads(self.receipt(res).read_bytes())
        g = r["gates"][0]
        out = (self.root / g["artifacts"][0]["path"]).read_bytes()
        self.assertEqual((g["status"], g["returncode"], g["stdout_sha256"]), ("PASS", 0, v.sha(out)))
        self.assertIn(b"ok", out)
        self.assertGreater(g["duration_ns"], 0)
        self.assertEqual(g["argv"], [sys.executable, "-c", "print('ok')"])
        self.assertEqual((r["candidate_commit"], r["candidate_tree"]),
                         (self.head, git(self.root, "rev-parse", "HEAD^{tree}")))
        self.assertEqual(r["protected"], [dict(path="NOL_TASK/raw.bin", sha256=v.sha(RAW), size=len(RAW))])

    def test_pass_only_when_everything_established(self):
        (self.root / v.RIGHTS_FILE).unlink()
        self.commit("withhold private source", v.RIGHTS_FILE)
        public_policy = self.make_policy(refs=())
        res = self.gen(public_policy)
        self.assertEqual((res["verdict"], res["hold_reasons"]), ("PASS", []))
        self.assertEqual(v.verify(self.root, self.receipt(res), res["receipt_sha256"], public_policy)["verdict"], "PASS")
        # Same bytes must never certify the broader strict historical policy.
        with self.assertRaisesRegex(v.GateError, "LEGACY_REF_SET_MISMATCH"):
            v.verify(self.root, self.receipt(res), res["receipt_sha256"], self.make_policy(refs=(self.base[:7],)))
        shutil.rmtree(self.root / "ev")
        self.assertEqual(self.gen(self.make_policy(refs=(self.base[:7],)), ev="ev")["verdict"], "PASS")

    def test_claim_marker_cannot_grant_redistribution(self):
        (self.root / v.RIGHTS_FILE).write_text("Redistribution-Rights: CONFIRMED by owner")
        self.commit("untrusted text claim",v.RIGHTS_FILE)
        self.assertFalse(v.rights_status(self.root,self.policy)["cleared"])

    def test_omitting_note_does_not_clear_included_source(self):
        (self.root / v.RIGHTS_FILE).unlink()
        (self.root / v.GEOMETRY_SOURCE).write_text("// synthetic test")
        self.commit("include synthetic source")
        self.assertFalse(v.rights_status(self.root,self.policy)["cleared"])

    def test_failing_gate_is_fail(self):
        bad = v.Gate("bad", ("-c", "raise SystemExit(3)"), None, None)
        res = self.gen(self.make_policy(gates=(OK, bad)))
        self.assertEqual(res["verdict"], "FAIL")
        r = json.loads(self.receipt(res).read_bytes())
        self.assertEqual((r["gates"][1]["status"], r["gates"][1]["returncode"]), ("FAIL", 3))

    def test_os_limit_is_hold_not_pass(self):
        res = self.gen(self.make_policy(gates=(v.Gate("w", ("-c", "pass"), ("no-such-os",), None),)))
        self.assertIn("OS_LIMIT:w", res["hold_reasons"])
        self.assertEqual(res["verdict"], "HOLD")

    def test_legacy_gate_not_run_without_ref(self):
        res = self.gen(self.make_policy(gates=(v.Gate("l", ("-c", "pass"), None, "0123456"),)))
        self.assertIn("LEGACY_PROOF_NOT_RUN:l", res["hold_reasons"])

    def test_rejects_uncommitted_tracked_change(self):
        (self.root / "code.py").write_text("x = 3\n")
        with self.assertRaisesRegex(v.GateError, "DIRTY_TREE:code.py"):
            self.gen()

    def test_rejects_untracked_outside_evidence_but_allows_inside(self):
        (self.root / "ev").mkdir()
        (self.root / "ev/note.txt").write_text("evidence")
        self.assertEqual(self.gen()["verdict"], "HOLD")
        shutil.rmtree(self.root / "ev")
        (self.root / "stray.py").write_text("print(1)")
        with self.assertRaisesRegex(v.GateError, "DIRTY_TREE:stray.py"):
            self.gen(ev="ev2")

    def test_rejects_changed_protected_bytes(self):
        (self.root / "NOL_TASK/raw.bin").write_bytes(RAW.replace(b"\r\n", b"\n"))
        self.commit("normalise newlines")
        with self.assertRaisesRegex(v.GateError, "PROTECTED_RAW_BYTES_CHANGED"):
            self.gen()

    def test_rejects_added_protected_file(self):
        (self.root / "NOL_TASK/new.txt").write_text("x")
        self.commit("add")
        with self.assertRaisesRegex(v.GateError, "PROTECTED_FILESET_CHANGED"):
            self.gen()

    def test_rejects_wrong_ancestry(self):
        pol = self.make_policy()._replace(baseline=self.head, base=self.baseline)
        git(self.root, "checkout", "-q", self.base)
        with self.assertRaisesRegex(v.GateError, "NOT_DESCENDANT"):
            self.gen(pol)

    def test_pinned_new_file_sha_is_independent_of_git_cleanliness(self):
        f=self.root/"synthetic.json"
        f.write_bytes(b"original")
        self.commit("new fixture")
        policy=self.make_policy()._replace(pins=(("synthetic.json",v.sha(f.read_bytes())),))
        self.assertEqual(self.gen(policy)["verdict"],"HOLD")
        shutil.rmtree(self.root / "ev")
        f.write_bytes(b"tampered")
        self.commit("change fixture")
        with self.assertRaisesRegex(v.GateError,"PINNED_FILE_CHANGED"):
            self.gen(policy)

    def test_ignored_untracked_code_is_not_clean(self):
        (self.root/".gitignore").write_text("untracked.py\n")
        self.commit("ignore")
        (self.root/"untracked.py").write_text("raise RuntimeError()")
        with self.assertRaisesRegex(v.GateError,"DIRTY_TREE:untracked.py"):
            self.gen()

    def test_tree_mutating_gate_rejected(self):
        mut = v.Gate("mut", ("-c", "open('code.py','w').write('x = 9')"), None, None)
        with self.assertRaisesRegex(v.GateError, "DIRTY_TREE"):
            self.gen(self.make_policy(gates=(mut,)))

    def test_bad_evidence_dirs(self):
        for ev in ("../x", "/abs", ".git/x", "a\\b", ".", "", "NOL_TASK/ev", "NOL_TASK", "C:x", "code.py"):
            with self.subTest(ev=ev), self.assertRaises(v.GateError):
                self.gen(ev=ev)


class Verify(GateCase):
    def setUp(self):
        super().setUp()
        self.res = self.gen()
        self.path, self.trusted = self.receipt(self.res), self.res["receipt_sha256"]
        self._orig=self.path.read_bytes()
        self.orig = self.path.read_bytes()

    def check(self, trusted=None):
        return v.verify(self.root, self.path, trusted or self.trusted, self.policy)

    def test_roundtrip(self):
        out = self.check()
        self.assertEqual((out["verdict"], out["candidate_commit"]), ("HOLD", self.head))

    def test_trusted_sha_required_and_checked(self):
        for bad in (None, "", "zz", "0" * 64):
            with self.subTest(bad=bad), self.assertRaisesRegex(v.GateError, "TRUSTED_SHA256"):
                v.verify(self.root, self.path, bad, self.policy)

    def test_forged_pass_with_matching_sha_still_rejected(self):
        t = self.rewrite(self.res, lambda r: r.update(verdict="PASS", hold_reasons=[]))
        with self.assertRaisesRegex(v.GateError, "VERDICT_MISMATCH"):
            self.check(t)

    def test_forged_legacy_claim_rejected(self):
        t = self.rewrite(self.res, lambda r: r["legacy_refs"][0].update(available=True,returncode=0))
        with self.assertRaisesRegex(v.GateError, "LEGACY_CLAIM_MISMATCH"):
            self.check(t)

    def test_forged_rights_rejected(self):
        t = self.rewrite(self.res, lambda r: r["rights"].update(cleared=True))
        with self.assertRaisesRegex(v.GateError, "RIGHTS_MISMATCH"):
            self.check(t)

    def test_forged_argv_rejected(self):
        t = self.rewrite(self.res, lambda r: r["gates"][0]["argv"].__setitem__(2, "print('forged')"))
        with self.assertRaisesRegex(v.GateError, "GATE_ARGV_MISMATCH"):
            self.check(t)

    def test_tampered_log_rejected_and_fabricated_log_needs_new_trusted_sha(self):
        art = self.root / json.loads(self.path.read_bytes())["gates"][0]["artifacts"][0]["path"]
        art.write_bytes(b"fabricated\n")
        with self.assertRaisesRegex(v.GateError, "ARTIFACT_HASH_MISMATCH"):
            self.check()
        t = self.rewrite(self.res, lambda r: r["gates"][0].update(stdout_sha256=v.sha(b"fabricated\n")))
        with self.assertRaisesRegex(v.GateError, "ARTIFACT_HASH_MISMATCH"):  # artifact record still disagrees
            self.check(t)
        with self.assertRaisesRegex(v.GateError, "TRUSTED_SHA256_MISMATCH"):  # original trusted digest
            self.check(self.trusted)

    def test_candidate_binding(self):
        (self.root / "code.py").write_text("x = 3\n")
        self.commit("later", "code.py")
        with self.assertRaisesRegex(v.GateError, "CANDIDATE_MISMATCH"):
            self.check()

    def test_dirty_tree_rejected_at_verify(self):
        (self.root / "code.py").write_text("dirty\n")
        with self.assertRaisesRegex(v.GateError, "DIRTY_TREE"):
            self.check()

    def test_schema_rejections(self):
        for name, fn in {"extra key": lambda r: r.update(extra=1), "bad schema": lambda r: r.update(schema="x"),
                         "short commit": lambda r: r.update(candidate_commit="abc"),
                         "bool ns": lambda r: r.update(started_ns=True),
                         "gate missing status": lambda r: r["gates"][0].pop("status"),
                         "pass with rc 1": lambda r: r["gates"][0].update(returncode=1)}.items():
            with self.subTest(name):
                t = self.rewrite(self.res, fn)
                with self.assertRaises(v.GateError):
                    self.check(t)
                self.path.write_bytes(self.orig)

    def test_duplicate_key_rejected(self):
        raw = self.path.read_bytes().replace(b'{"', b'{"schema":"dup","', 1)
        self.path.write_bytes(raw)
        with self.assertRaisesRegex(v.GateError, "DUPLICATE_JSON_KEY"):
            self.check(v.sha(raw))


class RealPolicy(unittest.TestCase):
    def test_pins_and_legacy_refs_are_not_invented(self):
        p = v.POLICY
        self.assertEqual(p.baseline,p.base)
        self.assertTrue(p.base.startswith("c0539dbf"))
        self.assertEqual(len(p.pins),4)
        self.assertEqual(p.legacy_refs, ("b705c2e", "468f69d"))
        self.assertEqual({g.ref for g in p.gates if g.ref}, {"b705c2e", "468f69d"})
        self.assertTrue(all(g.os == ("windows",) for g in p.gates if g.id in ("v3-p15", "v2-p15", "v3-p20")))

    def _assert_workflow_scope(self, doc):
        # YAML 1.1 maps the unquoted key on to True. Push is restricted to
        # the designated public-candidate branch and main; no wildcards or tags.
        self.assertEqual(doc[True], {
            "workflow_dispatch": None,
            "pull_request": None,
            "push": {"branches": ["feat/v3.2-ci-repair", "feat/v3.3-hardening", "main"]},
        })
        self.assertEqual(doc["permissions"], {"contents": "read"})
        for job in doc["jobs"].values():
            self.assertEqual(job.get("permissions", doc["permissions"]), {"contents": "read"})
            for step in job.get("steps", ()):
                if str(step.get("uses", "")).startswith("actions/checkout@"):
                    self.assertIs(step["with"]["persist-credentials"], False)

    def _workflow(self):
        text = (ROOT / ".github/workflows/nol-v3.yml").read_text(encoding="utf-8")
        for banned in ("continue-on-error", "secrets.", "pull_request_target"):
            self.assertNotIn(banned, text)
        try:
            import yaml
        except ImportError:
            self.skipTest("pyyaml missing (listed in v3/requirements.txt)")
        return yaml.safe_load(text)

    def test_workflow_static_properties(self):
        doc = self._workflow()
        self._assert_workflow_scope(doc)
        self.assertEqual(doc["jobs"]["verify"]["runs-on"], "windows-2022")
        self.assertTrue(doc["jobs"]["verify-linux"]["runs-on"].startswith("ubuntu-"))
        self.assertEqual(set(doc["jobs"]), {"verify", "verify-linux", "verify-macos"})
        mac = doc["jobs"]["verify-macos"]
        self.assertEqual(mac["runs-on"], "macos-latest")
        mac_commands = "\n".join(step.get("run", "") for step in mac["steps"])
        self.assertNotIn("docker", mac_commands)
        self.assertNotIn("sha256sum", mac_commands)
        self.assertIn("shasum -a 256", mac_commands)
        self.assertIn("brew install nlohmann-json", mac_commands)
        self.assertIn("cargo build --locked", mac_commands)
        self.assertIn("v3/core.cpp", mac_commands)

        # The audited CLI requires an existing audit root. Keep its default
        # strict validation intact and create the explicitly used root in the image.
        docker = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("RUN mkdir -p /tmp/nol-v3-smoke", docker)
        self.assertLess(docker.index("RUN mkdir -p /tmp/nol-v3-smoke"), docker.index('ENTRYPOINT ["python","nol_v2.py"]'))
        linux = doc["jobs"]["verify-linux"]["steps"]
        smoke = next(step["run"] for step in linux if step.get("name","").startswith("Build and smoke-test"))
        self.assertIn("-e NOL_AUDIT_ROOT=/tmp/nol-v3-smoke", smoke)
        for job in doc["jobs"].values():
            gate = next(step for step in job["steps"] if step.get("name","").startswith("Public current-candidate receipt"))
            self.assertEqual(gate["run"],"python -B tools/v32_public_ci.py --evidence-dir verification/v32-public-ci")
            self.assertNotIn("continue-on-error", gate)
            by_name = {step.get("name"): step for step in job["steps"]}
            self.assertEqual(by_name["V3.3 local I/O repeat regression"]["run"], "python -B tests/test_v33_io_probe.py")
            self.assertEqual(by_name["V3.3 local I/O fault receipt"]["run"], "python -B tools/v33_io_probe.py --json verification/v33-io/receipt.json --md verification/v33-io/receipt.md")
        from tools import v32_public_ci as public
        for os_name, expected_count in (("windows", 7), ("linux", 5), ("darwin", 5)):
            policy = public.public_policy(os_name)
            self.assertEqual(policy.legacy_refs, ())
            self.assertEqual(len(policy.gates), expected_count)
            self.assertEqual(policy.gates, tuple(g for g in v.POLICY.gates
                if not g.ref and (not g.os or os_name in g.os)))
            self.assertIn("v32-unit", [g.id for g in policy.gates])
            self.assertEqual(policy.pins, v.POLICY.pins)
            self.assertEqual(policy.protected, v.POLICY.protected)
        self.assertEqual(public.public_policy("darwin").gates, public.public_policy("linux").gates)
        with self.assertRaisesRegex(v.GateError, "UNSUPPORTED_PUBLIC_RUNNER"):
            public.public_policy("unsupported")
        for bad_status in ("FAIL", "ERROR", "SKIPPED_OS", "SKIPPED_LEGACY_REF"):
            with self.assertRaisesRegex(v.GateError, "PUBLIC_GATE_NOT_PASS"):
                public.assert_public_pass({"gates": [{"status": bad_status}]}, {"verdict": "PASS"})
        with self.assertRaisesRegex(v.GateError, "PUBLIC_GATE_NOT_PASS"):
            public.assert_public_pass({"gates": [{"status": "PASS"}]}, {"verdict": "HOLD"})
        public.assert_public_pass({"gates": [{"status": "PASS"}]}, {"verdict": "PASS"})
        import yaml
        historical = (ROOT / ".github/workflows/historical-audit.yml").read_text(encoding="utf-8")
        for banned in ("continue-on-error", "secrets.", "pull_request_target"):
            self.assertNotIn(banned, historical)
        audit = yaml.safe_load(historical)
        self.assertEqual(audit[True], {"workflow_dispatch": None})
        self.assertEqual(audit["permissions"], {"contents": "read"})
        self.assertEqual(list(audit["jobs"]), ["verify"])
        audit_steps = audit["jobs"]["verify"]["steps"]
        self.assertEqual(audit_steps[0]["with"]["persist-credentials"], False)
        audit_gate = next(step for step in audit_steps if step.get("name","").startswith("Exact candidate receipt"))
        self.assertEqual(audit_gate["run"], "python tools/v32_release_gate.py generate --evidence-dir verification/v32-ci")
        self.assertNotIn("continue-on-error", audit_gate)


    def test_workflow_scope_rejects_unapproved_triggers_and_write(self):
        from copy import deepcopy
        original = self._workflow()
        changes = {
            "wildcard": lambda d: d[True]["push"].update(branches=["*"]),
            "tag": lambda d: d[True]["push"].update(tags=["v*"]),
            "main only": lambda d: d[True]["push"].update(branches=["main"]),
            "extra branch": lambda d: d[True]["push"].update(branches=["feat/v3.2-ci-repair", "feat/other"]),
            "extra trigger": lambda d: d[True].update(schedule=[{"cron": "* * * * *"}]),
            "global write": lambda d: d.update(permissions={"contents": "write"}),
            "job write": lambda d: d["jobs"]["verify"].update(permissions={"contents": "write"}),
            "checkout credentials": lambda d: d["jobs"]["verify"]["steps"][0]["with"].update({"persist-credentials": True}),
        }
        for name, mutate in changes.items():
            changed = deepcopy(original)
            mutate(changed)
            with self.subTest(name=name), self.assertRaises(AssertionError):
                self._assert_workflow_scope(changed)


if __name__ == "__main__":
    unittest.main(verbosity=2)
