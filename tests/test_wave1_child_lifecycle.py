"""Real finite child lifecycle fault; no remote network or descendant processes."""
import contextlib, io, json, os, pathlib, subprocess, sys, tempfile, threading, time, unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
import wave1_capture_reuse as host
import psutil
FIXTURE="""import os,sys,pathlib,time,json
pathlib.Path('pid.txt').write_text(str(os.getpid()))
if sys.argv[1]=='timeout': time.sleep(30)
if sys.argv[1]=='failure': sys.exit(23)
print(json.dumps({'status':'OK'}))
"""
class ChildLifecycle(unittest.TestCase):
    def test_success_timeout_abnormal_exit_reap_and_release(self):
        with tempfile.TemporaryDirectory() as d:
            sd=pathlib.Path(d);(sd/'nol.py').write_text(FIXTURE,encoding='utf8')
            real=subprocess.Popen;children=[];threads_before=set(threading.enumerate())
            def observe(*a,**kw):
                proc=real(*a,**kw);children.append(proc);return proc
            with patch.object(host,'ROOT',sd),patch.object(host.subprocess,'Popen',observe):
                for mode,limit,expected in [('success',5,None),('timeout',1.5,'CHILD_TIMEOUT'),('failure',5,'CHILD_FAILED_EXIT')]:
                    before=time.monotonic()
                    if expected:
                        with self.assertRaisesRegex(host.Hold,expected),host.locked(sd):host.cli([mode],cwd=sd,_timeout=limit)
                    else:
                        with host.locked(sd):self.assertEqual(host.cli([mode],cwd=sd,_timeout=limit),{'status':'OK'})
                    elapsed=time.monotonic()-before;pid=int((sd/'pid.txt').read_text());child=children[-1]
                    self.assertEqual(pid,child.pid);self.assertIsNotNone(child.poll());self.assertFalse(psutil.pid_exists(pid),'direct child left running')
                    for stream in (child.stdin,child.stdout,child.stderr):
                        if stream is not None:self.assertTrue(stream.closed)
                    self.assertFalse((sd/'state.lock').exists());self.assertLess(elapsed,limit+3)
                    print(json.dumps({'case':mode,'child_reaped':True,'pipes_closed':True,'lock_released':True,'elapsed_ms':round(elapsed*1000,3),'result':'HOLD' if expected else 'OK'}))
            self.assertEqual(set(threading.enumerate())-threads_before,set(),'orphan helper thread')
    def test_hold_boundary_no_retry(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(host.CMDS,{'remote':lambda *_:(_ for _ in ()).throw(host.Hold('CHILD_TIMEOUT'))}),patch('sys.stdin',io.StringIO('{}')):
            out=io.StringIO()
            with contextlib.redirect_stdout(out):rc=host.main(['--state-dir',d,'remote'])
            self.assertNotEqual(rc,0);self.assertEqual(json.loads(out.getvalue()),{'status':'HOLD','error':'CHILD_TIMEOUT','retry_safe':False,'external_remote':'HOLD_EXTERNAL'})
if __name__=='__main__':unittest.main(verbosity=2)