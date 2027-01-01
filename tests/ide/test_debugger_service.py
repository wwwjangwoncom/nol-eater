"""Actual isolated subprocess debugger acceptance. Synthetic scripts only."""
import hashlib
import os
import pathlib
import sys
import tempfile
import time
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from src.ide.debugger import DebuggerService

SAMPLE='def add(a):\n    intermediate = a + 1\n    return intermediate\n\nx = 3\ny = add(x)\nz = y * 2\nassert z == 8\n'

class ActualDebugger(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='nol-debugger-test-')
        self.root=pathlib.Path(self.temp.name).resolve()
        self.service=DebuggerService(self.root)
        self.seq=0
    def tearDown(self):
        self.service.close()
        self.temp.cleanup()
    def write(self,name,source):
        (self.root/name).write_bytes(source.encode('utf-8'))
    def launch(self,name,source,lines):
        self.write(name,source)
        d=self.service.dispatch('describe',{'path':name})
        self.assertEqual(d['source_sha256'],hashlib.sha256(source.encode()).hexdigest(),d)
        r=self.service.dispatch('launch',{'path':name,'source_sha256':d['source_sha256'],'approved':True,'breakpoints':lines})
        self.assertTrue(r.get('session_id'),r)
        return r['session_id']
    def event(self,sid,types,seconds=8):
        deadline=time.monotonic()+seconds;seen=[]
        while time.monotonic()<deadline:
            p=self.service.dispatch('poll',{'session_id':sid})
            for e in p.get('events',[]):
                seen.append(e)
                if e.get('type') in types:return e
            time.sleep(0.02)
        self.fail(f'Expected {types}; observed {seen}')
    def command(self,sid,cmd):
        r=self.service.dispatch('command',{'session_id':sid,'command':cmd})
        self.assertNotIn(r.get('status'),{'REJECT','HOLD','ERROR'},r)
    def test_no_approval_and_stale_pin(self):
        self.write('fixture.py',SAMPLE)
        sha=self.service.dispatch('describe',{'path':'fixture.py'})['source_sha256']
        for payload in ({'path':'fixture.py','source_sha256':sha,'approved':False,'breakpoints':[6]},
                        {'path':'fixture.py','source_sha256':'0'*64,'approved':True,'breakpoints':[6]},
                        {'path':'../fixture.py','source_sha256':sha,'approved':True,'breakpoints':[6]}):
            res=self.service.dispatch('launch',payload)
            self.assertFalse(res.get('session_id'),res)
    def test_actual_breakpoint_step_and_locals(self):
        sid=self.launch('fixture.py',SAMPLE,[6])
        e=self.event(sid,{'paused','stopped'})
        self.assertEqual(e.get('line'),6,e)
        self.assertEqual(e['locals']['x'],3,e); events=[e]
        self.command(sid,'step_in')
        e=self.event(sid,{'paused','stopped'})
        self.assertEqual(e.get('line'),2,e)
        self.assertEqual(e['locals']['a'],3,e)
        self.assertGreaterEqual(len(e['stack']),2);events.append(e)
        self.command(sid,'step_over')
        e=self.event(sid,{'paused','stopped'})
        self.assertEqual(e.get('line'),3,e)
        self.assertEqual(e['locals']['intermediate'],4,e);events.append(e)
        self.command(sid,'step_over')
        e=self.event(sid,{'paused'});self.assertEqual(e['line'],7,e);events.append(e)
        self.assertEqual([x['seq'] for x in events],sorted({x['seq'] for x in events}))
        self.command(sid,'continue')
        e=self.event(sid,{'finished','exited','completed'})
        self.assertNotEqual(e.get('exit_code'),1,e)
        self.assertTrue(e['cleanup_confirmed']);print('ACTUAL_BREAKPOINT_STEP_LOCALS',events,e)
    def test_clean_exit_and_error_class(self):
        sid=self.launch('exit.py','import sys\nsys.exit(0)\n',[1])
        self.event(sid,{'paused'});self.command(sid,'continue')
        e=self.event(sid,{'finished'});self.assertTrue(e['cleanup_confirmed'])
        sid=self.launch('quit.py','import bdb\nraise bdb.BdbQuit()\n',[1])
        self.event(sid,{'paused'});self.command(sid,'continue')
        e=self.event(sid,{'error'});self.assertEqual(e['error'],'BdbQuit')
    def test_actual_error(self):
        sid=self.launch('error.py','x = 3\ny = x / 0\n',[1])
        self.event(sid,{'paused','stopped'})
        self.command(sid,'continue')
        e=self.event(sid,{'error','exception'})
        self.assertEqual(e.get('line'),2,e)
        self.assertIn('ZeroDivisionError',str(e),e)
        print('ACTUAL_ERROR',e)
    def test_real_descendant_cleanup(self):
        # This approved synthetic child only sleeps, and must die with its debug session.
        source='import subprocess, sys\np = subprocess.Popen([sys.executable,"-I","-S","-c","import time;time.sleep(60)"],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)\nchild_pid = p.pid\nx = 1\nwhile True:\n    x += 1\n'
        sid=self.launch('child.py',source,[4])
        e=self.event(sid,{'paused','stopped'})
        pid=e['locals']['child_pid'];self.assertIs(type(pid),int)
        self.command(sid,'stop')
        self.event(sid,{'terminated','stopped','finished','exited'})
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            if os.name=='nt':
                import ctypes
                from ctypes import wintypes
                k=ctypes.WinDLL('kernel32',use_last_error=True)
                k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];k.OpenProcess.restype=wintypes.HANDLE
                k.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];k.WaitForSingleObject.restype=wintypes.DWORD
                k.CloseHandle.argtypes=[wintypes.HANDLE];k.CloseHandle.restype=wintypes.BOOL
                h=k.OpenProcess(0x00100000,False,pid)
                if not h:break
                try:
                    if k.WaitForSingleObject(h,0)==0:break
                finally:k.CloseHandle(h)
            else:
                try:os.kill(pid,0)
                except ProcessLookupError:break
                stat=pathlib.Path('/proc')/str(pid)/'stat'
                if stat.exists() and stat.read_text().rsplit(')',1)[-1].strip().startswith('Z'):break
            time.sleep(0.05)
        else:self.fail('Synthetic descendant still running after debugger stop')
        print('ACTUAL_DESCENDANT_STOP',os.name,'terminated')
    def test_actual_timeout_and_non_executable_breakpoint(self):
        self.service.close()
        self.service=DebuggerService(self.root,timeout_seconds=.6)
        self.write('fixture.py',SAMPLE)
        sha=self.service.dispatch('describe',{'path':'fixture.py'})['source_sha256']
        res=self.service.dispatch('launch',{'path':'fixture.py','source_sha256':sha,'approved':True,'breakpoints':[4]})
        self.assertEqual(res.get('error'),'non_executable_breakpoint',res)
        sid=self.launch('forever.py','while True:\n    pass\n',[1])
        self.event(sid,{'paused'})
        self.command(sid,'continue')
        e=self.event(sid,{'timed_out'})
        self.assertTrue(e['cleanup_confirmed']);print('ACTUAL_TIMEOUT',e)
    def test_stop_running_process(self):
        sid=self.launch('loop.py','x=0\nwhile True:\n    x+=1\n',[1])
        self.event(sid,{'paused','stopped'})
        self.command(sid,'continue')
        self.command(sid,'stop')
        e=self.event(sid,{'terminated','stopped','finished','exited'})
        self.assertTrue(e['cleanup_confirmed']);print('ACTUAL_STOP',e)

if __name__=='__main__':unittest.main(verbosity=2)
