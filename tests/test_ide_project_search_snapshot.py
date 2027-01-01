import hashlib,json,math,os,pathlib,random,statistics,sys,tempfile,threading,time,unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'src/ide'))
from workspace import Workspace
from project_search import ProjectSearch
from project_search_snapshot import ProjectSearchSnapshot
import project_search_snapshot as mod
Q='NOL_MATCH_2027'

class SnapshotTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=pathlib.Path(t.name).resolve();self.ws=Workspace(self.root)
    def put(self,path,text):
        p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(text.encode('utf-8'));return p
    def snapshot(self):
        s=ProjectSearchSnapshot(self.ws,trusted_workspace=True);s.rebuild();return s
    def test_explicit_approval_and_immutable_file_map(self):
        with self.assertRaises(PermissionError):ProjectSearchSnapshot(self.ws)
        self.put('a',Q);s=self.snapshot()
        with self.assertRaises(TypeError):s.files['evil']=s.files['a']
        self.assertEqual(s.search(Q)['freshness'],'unknown')
        self.assertFalse(s.search(Q)['live_complete'])
    def test_stale_version_and_selective_refresh(self):
        a=self.put('a',Q);self.put('b',Q);s=self.snapshot();old=s.search(Q);hit=old['matches'][0];b=s.files['b'];aid=s.snapshot_id
        self.assertEqual(s.verify(hit,Q,snapshot_id=aid)['status'],'OK');a.write_bytes(b'changed')
        self.assertEqual(s.search(Q)['matches'],old['matches']);self.assertEqual(s.verify(hit,Q,snapshot_id=aid)['reason'],'source_changed')
        with patch.object(self.ws,'read',wraps=self.ws.read)as rd:
            s.refresh(['a']);self.assertEqual([x.args[0]for x in rd.call_args_list],['a'])
        self.assertIs(s.files['b'],b);self.assertNotEqual(s.snapshot_id,aid);self.assertEqual(s.verify(hit,Q,snapshot_id=aid)['reason'],'stale_snapshot');self.assertGreaterEqual(s.search(Q)['oldest_file_age_ms'],s.search(Q)['age_ms'])
        a.unlink();s.refresh(['a']);self.assertNotIn('a',s.files);self.put('new.txt','\ud55c\uae00 '+Q);self.assertNotIn('new.txt',s.files);s.refresh(['new.txt']);self.assertEqual(s.search(Q)['matches'][-1]['column'],4)
    def test_nested_deletion(self):
        p=self.put('sub/a',Q);s=self.snapshot();p.unlink();p.parent.rmdir();s.refresh(['sub/a']);self.assertNotIn('sub/a',s.files)
    def test_exclusion_and_partial_receipt(self):
        self.put('public.txt',Q);self.put('private/x',Q);self.put('build/y',Q);self.put('.env',Q);self.put('node_modules/z',Q);(self.root/'bad').write_bytes(b'\xff');(self.root/'zero-byte').write_bytes(b'\0')
        outside=self.root/'public.txt';os.link(outside,self.root/'alias');s=self.snapshot();self.assertNotIn('alias',s.files);self.assertNotIn('public.txt',s.files) # both links rejected
        self.assertEqual({x['reason']for x in s.search(Q)['skipped']},{'non_utf8','nul'})
        ident=s.snapshot_id
        for p in ('private/x','.env','../outside','build/y','node_modules/z','alias'):
            with self.assertRaises((PermissionError,ValueError)):s.refresh([p])
        self.assertEqual(s.snapshot_id,ident)
    def test_bound_and_no_write(self):
        p=self.put('a','abc');s=self.snapshot();old=s.snapshot_id;p.write_bytes(b'abcdefghijk')
        with patch.object(mod,'MAX_BYTES',5),patch.object(self.ws,'write',side_effect=AssertionError('write')):
            with self.assertRaises(ValueError):s.refresh(['a'])
            self.assertEqual(s.snapshot_id,old);self.assertEqual(s.search('abc')['matches'],[dict(path='a',line=1,column=1)])
    def test_unicode_multiline_location_and_verify(self):
        self.put('u','\ud55c\uae00\nabc\nxyz');s=self.snapshot();q='bc\nx';r=s.search(q);self.assertEqual(r['matches'],ProjectSearch(self.ws).dispatch('search',{'query':q})['matches']);self.assertEqual(s.verify(r['matches'][0],q,snapshot_id=r['snapshot_id'])['status'],'OK')
        self.assertEqual(s.verify(dict(path='u',line=1,column=1),q,snapshot_id=r['snapshot_id'])['status'],'HOLD')
    def test_atomic_query_identity_under_refresh(self):
        p=self.put('a',Q);s=self.snapshot();a=s.search(Q);p.write_bytes(b'changed');s.refresh(['a']);b=s.search(Q);known={a['snapshot_id']:a['matches'],b['snapshot_id']:b['matches']};out=[]
        def read():
            for _ in range(100):r=s.search(Q);out.append((r['snapshot_id'],r['matches']))
        t=threading.Thread(target=read);t.start();p.write_bytes(Q.encode());s.refresh(['a']);t.join();self.assertTrue(all(known[i]==m for i,m in out))
    def test_exact_fixture_and_benchmark(self):
        expected=[];manifest=[]
        for i in range(240):
            rel=f'group{i//24:02d}/file{i:03d}.txt';data='fixture UTF8 \ud55c\uae00\n'+'ordinary filler text 1234567890\n'*35+f'{Q} {Q}\n';self.put(rel,data);manifest.append((rel,hashlib.sha256(data.encode()).hexdigest()));expected.extend([(rel,37,1),(rel,37,len(Q)+2)])
        for x in ('build','private','node_modules'):self.put(x+'/skip.txt',Q)
        expected.sort();s=self.snapshot();strict=ProjectSearch(self.ws);samples={k:[]for k in ('strict','snapshot_cold_build','snapshot_warm_query')}
        def check(r):self.assertEqual(sorted((x['path'],x['line'],x['column'])for x in r['matches']),expected)
        f={'strict':lambda:check(strict.dispatch('search',{'query':Q})),'snapshot_cold_build':s.rebuild,'snapshot_warm_query':lambda:check(s.search(Q))};rng=random.Random(2027)
        for _ in range(12):
            keys=list(f);rng.shuffle(keys)
            for k in keys:t=time.perf_counter();f[k]();samples[k].append(round((time.perf_counter()-t)*1000,3))
        sha=hashlib.sha256(json.dumps(expected,separators=(',',':')).encode()).hexdigest();self.assertEqual(sha,'44b541741421c521a03b688ce9b891c0f4d10742219ecef49e6502243bec48a5');self.assertEqual(hashlib.sha256(json.dumps(manifest,separators=(',',':')).encode()).hexdigest(),'cf8ea75e411f523cf63c596e570ea8f50e50f6c8a6d697b0141b09bf1a5af867')
        print(json.dumps({'status':'PASS_SCOPED_SNAPSHOT_NOT_LIVE','matches':len(expected),'result_sha256':sha,'stats':{k:{'n':len(v),'p50':statistics.median(v),'p95':sorted(v)[math.ceil(.95*len(v))-1]}for k,v in samples.items()},'samples':samples}))
if __name__=='__main__':unittest.main()
