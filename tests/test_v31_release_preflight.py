"""Preflight unit gates with synthetic receipts only (not release evidence)."""
import pathlib,sys, tempfile, json, time, unittest, hashlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tools import v31_release_preflight as v

class PreflightUnit(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.p=pathlib.Path(self.temp.name)
        self.proof=self.p/'verification/v3'; self.proof.mkdir(parents=True)
        self.logs=self.p/'logs';self.logs.mkdir()
        start=time.time_ns()
        rows=[]
        for i in range(1,20):
            evidence={'languages':{k:{'exit_code':0,'output_sha256':'a'*64} for k in v.LANGS},'gate':{'verified':4,'status':'PASS','output_sha256':'a'*64}}
            p=self.proof/f'p{i}.json';p.write_text(json.dumps({'phase':i,'status':'PASS','evidence':evidence}))
            log=self.logs/f'p{i}.log';log.write_text(f'PASS {i}\n')
            rows.append({'phase':i,'exit_code':0,'receipt_sha256':v.sha(p.read_bytes()),'log_path':f'logs/p{i}.log','log_sha256':v.sha(log.read_bytes())})
        end=time.time_ns()
        # NTFS/Python timer precision can differ slightly; actual fresh temp file
        # modification times are included as evidence, not fabricated phase output.
        start=min(start,min(x.stat().st_mtime_ns for x in self.proof.iterdir()),min(x.stat().st_mtime_ns for x in self.logs.iterdir()))
        end=max(end,max(x.stat().st_mtime_ns for x in self.proof.iterdir()),max(x.stat().st_mtime_ns for x in self.logs.iterdir()))
        self.manifest=dict(base_commit=v.BASE,branch=v.BRANCH,candidate_commit='b'*40,approved_changed_docs=['README.md'],verification_started_ns=start,verification_completed_ns=end,receipts=rows)
    def tearDown(self):self.temp.cleanup()
    def verify(self):return v.verify_fresh(self.p,self.manifest,'b'*40,['README.md'])
    def test_19_synthetic_positive(self):self.assertEqual(self.verify(),{str(i):1 for i in range(1,20)})
    def test_document_allowlist(self):
        self.manifest['approved_changed_docs']=[]
        with self.assertRaisesRegex(ValueError,'DOC_ALLOWLIST_MISMATCH'):self.verify()
    def test_stale_receipt(self):
        self.manifest['verification_started_ns']=self.manifest['verification_completed_ns']-1
        with self.assertRaisesRegex(ValueError,'STALE_RECEIPT_OR_LOG'):self.verify()
    def test_missing_phase_and_failed_exit(self):
        self.manifest['receipts'][0]['phase']=2
        with self.assertRaisesRegex(ValueError,'PHASE_SET_MISMATCH'):self.verify()
        self.manifest['receipts'][0]['phase']=1;self.manifest['receipts'][0]['exit_code']=1
        with self.assertRaisesRegex(ValueError,'FAILED_PHASE'):self.verify()
    def test_tampered_hash(self):
        self.manifest['receipts'][0]['receipt_sha256']='f'*64
        with self.assertRaisesRegex(ValueError,'RECEIPT_OR_LOG_HASH_MISMATCH'):self.verify()
    def test_bad_candidate(self):
        self.manifest['candidate_commit']='c'*40
        with self.assertRaisesRegex(ValueError,'MANIFEST_IDENTITY_MISMATCH'):self.verify()
    def test_parity_mismatch(self):
        data={'languages':{k:{'exit_code':0,'output_sha256':'a'*64} for k in v.LANGS},'gate':{'verified':4,'status':'PASS','output_sha256':'a'*64}}
        data['languages']['cpp']['output_sha256']='b'*64
        with self.assertRaisesRegex(ValueError,'PARITY_MISMATCH'):v.receipt_count(data)
    def test_path_traversal(self):
        self.manifest['receipts'][0]['log_path']='../outside'
        with self.assertRaisesRegex(ValueError,'BAD_RECEIPT_PATH'):self.verify()

if __name__=='__main__':unittest.main(verbosity=2)
