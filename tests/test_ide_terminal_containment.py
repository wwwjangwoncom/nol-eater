import pathlib,sys,tempfile,time,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src/ide"))
from server import Terminal
class TerminalContainment(unittest.TestCase):
    def run_case(self,timeout,cancel):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);marker=root/"child-survived"
            (root/"fixture.py").write_text('import subprocess,sys\nsubprocess.Popen([sys.executable,"-c","import time,pathlib;time.sleep(4);pathlib.Path(\'child-survived\').write_text(\'bad\')"])\n',encoding="utf8")
            t=Terminal(root,True,timeout_s=timeout)
            try:
                j=t.start(f'"{sys.executable}" fixture.py')["id"];p=t.jobs[j]["process"]
                p.wait(timeout=3);self.assertIsNotNone(p.poll());self.assertFalse(t.poll(j,0)["done"])
                if cancel:t.cancel(j)
                deadline=time.monotonic()+2
                while not t.poll(j,0)["done"] and time.monotonic()<deadline:time.sleep(.02)
                self.assertTrue(t.poll(j,0)["done"],"descendant still has stdout")
                self.assertFalse(marker.exists())
                # Wait beyond the original synthetic child's write deadline.
                time.sleep(4.1);self.assertFalse(marker.exists(),"descendant escaped containment")
            finally:t.close()
    def test_parent_exits_cancel(self):self.run_case(120,True)
    def test_parent_exits_timeout(self):self.run_case(1,False)
if __name__=="__main__":unittest.main()
