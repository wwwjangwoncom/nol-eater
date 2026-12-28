import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"src/cli"))
import notion_secure_windows as sec

S="4aafff38-2a24-4ee8-aaaa-0a00ddd10100"
X="abbbff38-2a24-4ee8-aaaa-0a00ddd10100"
SYNTHETIC=b"ntn_fake_never_live"
POLL={"op":"poll","speakers":["tester"],"cursor":None}
POST={"op":"post","speakers":["tester"],"entry":{"speaker":"tester","type":"보고","status":"대기",
       "timestamp":"2026-12-28T00:00:00Z","message":"sample","detail":"","link":None}}

class SyntheticDPAPI:
    """Synthetic test only: never calls Windows or stores any credential."""
    def __init__(self):
        self.protect_inputs=[];self.unprotect_outputs=[];self.ciphertexts=[]
    def protect(self, plaintext, source):
        assert bytes(plaintext)==SYNTHETIC
        self.protect_inputs.append(plaintext)
        output=bytearray(("MOCK_ENCRYPTED/"+source).encode())
        self.ciphertexts.append(output)
        return output
    def unprotect(self, ciphertext, source):
        assert bytes(ciphertext)==("MOCK_ENCRYPTED/"+source).encode()
        output=bytearray(SYNTHETIC)
        self.unprotect_outputs.append(output)
        self.ciphertexts.append(ciphertext)
        return output

class Secure(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store=sec.Store(self.tmp.name,S)
        self.dpapi=SyntheticDPAPI()
        self.prompts=0
    def prompt(self):
        self.prompts+=1
        return bytearray(SYNTHETIC)
    def enroll(self):
        sec.enroll(self.store,self.dpapi,prompt=self.prompt)
    def test_masked_single_enroll_ciphertext_only_and_scope(self):
        self.enroll()
        self.assertEqual(self.prompts,1)
        self.assertEqual(self.store.path.read_bytes(),("MOCK_ENCRYPTED/"+S).encode())
        self.assertEqual(bytes(self.dpapi.protect_inputs[0]),b"\0"*len(SYNTHETIC))
        self.assertTrue(all(not any(b) for b in self.dpapi.ciphertexts))
        self.assertTrue(sec.status(self.store)["credential_encrypted_file_present"])
        self.assertFalse(sec.status(self.store)["credential_decrypted"])
        self.assertFalse(sec.Store(self.tmp.name,X).present())
        with self.assertRaisesRegex(sec.SecureError,"already enrolled"): self.enroll()
        self.assertEqual(self.prompts,1)
    def test_status_and_preflight_never_decrypt_or_launch(self):
        self.enroll()
        with patch.object(self.dpapi,"unprotect",side_effect=AssertionError("unexpected decrypt")):
            with patch.object(sec.transport,"HTTPS",side_effect=AssertionError("unexpected HTTP")):
                result=sec.invoke(self.store,self.dpapi,{"op":"preflight"},
                                  runner=lambda *a,**k: self.fail("unexpected process"))
        self.assertEqual(result[0],0)
        self.assertTrue(json.loads(result[1])["credentials_present"])
        self.assertFalse(json.loads(result[1])["live_permissions_verified"])
        self.assertNotIn(SYNTHETIC,result[1])
    def test_preview_subprocess_actual_offline_without_any_decrypt(self):
        with patch.object(self.dpapi,"unprotect",side_effect=AssertionError("unexpected decrypt")):
            code,out,err=sec.invoke(self.store,self.dpapi,POST,environ={})
        self.assertEqual(code,0,err)
        self.assertEqual(json.loads(out)["state"],"preview")
        self.assertFalse(self.store.present())
    def test_injected_token_only_to_fixed_process_and_wiped(self):
        self.enroll(); observed=[]
        def runner(argv,**kw):
            self.assertFalse(any(SYNTHETIC.decode() in a for a in argv))
            self.assertEqual(kw["env"]["NOL_NOTION_TOKEN"],SYNTHETIC.decode())
            self.assertEqual(kw["env"]["NOL_NOTION_ALLOWED_SOURCES"],S)
            self.assertNotIn("OTHER_SECRET",kw["env"])
            self.assertNotIn("PYTHONPATH",kw["env"])
            self.assertNotIn("HTTPS_PROXY",kw["env"])
            self.assertIn(str(sec.CLI),argv)
            observed.append(kw["env"])
            return subprocess.CompletedProcess(argv,0,b'{"ok":true}',b"")
        code,out,err=sec.invoke(self.store,self.dpapi,POLL,runner=runner,
                                 environ={"OTHER_SECRET":"fake-unused","PYTHONPATH":"evil","HTTPS_PROXY":"proxy"})
        self.assertEqual(code,0)
        self.assertNotIn("NOL_NOTION_TOKEN",observed[0])
        self.assertTrue(all(not any(b) for b in self.dpapi.unprotect_outputs))
        self.assertTrue(all(not any(b) for b in self.dpapi.ciphertexts))
    def test_missing_and_wrong_approval_fail_before_decrypt(self):
        self.enroll()
        with patch.object(self.dpapi,"unprotect",side_effect=AssertionError("unexpected decrypt")):
            with self.assertRaisesRegex(sec.SecureError,"preview"):
                sec.invoke(self.store,self.dpapi,POST,"a"*64)
            with self.assertRaises(sec.SecureError): sec.invoke(self.store,self.dpapi,POLL,"a"*64)
        missing=sec.Store(self.tmp.name,X)
        with self.assertRaisesRegex(sec.SecureError,"No credential enrolled"):
            sec.invoke(missing,self.dpapi,POLL,runner=lambda *a,**k:self.fail("unexpected process"))
    def test_post_exact_approval_pinned_private_journal(self):
        self.enroll()
        hash=sec.transport.Adapter(S,[S],None).run(POST)["dedup_sha256"]
        def runner(argv,**kw):
            self.assertEqual(argv[argv.index("--approve-sha256")+1],hash)
            self.assertEqual(Path(argv[argv.index("--journal")+1]),self.store.journal)
            return subprocess.CompletedProcess(argv,0,b'{"ok":true}',b"")
        self.assertEqual(sec.invoke(self.store,self.dpapi,POST,hash,runner=runner)[0],0)
    def test_local_quarantine_flags_bound_to_private_source_path(self):
        self.enroll()
        seen=[]
        def runner(argv,**kw):
            seen.extend(argv)
            self.assertEqual(Path(argv[argv.index("--quarantine-ledger")+1]),self.store.quarantine)
            return subprocess.CompletedProcess(argv,4,b'{"monitor_ready":true}',b"")
        self.assertEqual(sec.invoke(self.store,self.dpapi,POLL,acknowledge=["a"*64],runner=runner)[0],4)
        self.assertEqual(seen[seen.index("--ack-quarantine-sha256")+1],"a"*64)
        with self.assertRaises(sec.SecureError):
            sec.invoke(self.store,self.dpapi,POST,acknowledge=["a"*64])
    def test_output_leak_and_process_error_both_wipe_decrypted_bytes(self):
        self.enroll()
        def leak(argv,**kw):
            return subprocess.CompletedProcess(argv,0,SYNTHETIC,b"")
        with self.assertRaisesRegex(sec.SecureError,"withheld") as e:
            sec.invoke(self.store,self.dpapi,POLL,runner=leak)
        self.assertNotIn(SYNTHETIC.decode(),str(e.exception))
        self.assertTrue(all(not any(b) for b in self.dpapi.unprotect_outputs))
        with self.assertRaises(RuntimeError):
            sec.invoke(self.store,self.dpapi,POLL,runner=lambda *a,**k: (_ for _ in ()).throw(RuntimeError()))
        self.assertTrue(all(not any(b) for b in self.dpapi.unprotect_outputs))
    def test_link_store_rejected(self):
        self.store.check_dirs(create=True)
        external=Path(self.tmp.name)/"other-file"
        external.write_bytes(b"unrelated")
        try: self.store.path.symlink_to(external)
        except (OSError,NotImplementedError): self.skipTest("symlink unsupported in this test account")
        with self.assertRaisesRegex(sec.SecureError,"link or reparse"):
            self.store.present()
    @unittest.skipUnless(sys.platform=="win32","real DPAPI requires Windows")
    def test_real_dpapi_synthetic_round_trip_and_exact_scope(self):
        dpapi=sec.WindowsDPAPI()
        plaintext=bytearray(SYNTHETIC)
        ciphertext=dpapi.protect(plaintext,S)
        try:
            self.assertNotEqual(bytes(ciphertext),SYNTHETIC)
            out=dpapi.unprotect(ciphertext,S)
            try: self.assertEqual(out,plaintext)
            finally: sec.zero(out)
            with self.assertRaisesRegex(sec.SecureError,"DPAPI failed"):
                dpapi.unprotect(ciphertext,X)
        finally:
            sec.zero(plaintext);sec.zero(ciphertext)
    @unittest.skipIf(sys.platform=="win32","unsupported-platform test")
    def test_platform_rejects_before_any_secret_access(self):
        with self.assertRaisesRegex(sec.SecureError,"Windows"):
            sec.WindowsDPAPI()

if __name__=="__main__":
    unittest.main()
