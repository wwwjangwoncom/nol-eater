"""Actual concurrent loopback requests retain the IDE session authorization boundary."""
import concurrent.futures
import http.client
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]

class LoopbackBurst(unittest.TestCase):
    def test_bounded_listen_queue_and_unauthenticated_browser_burst(self):
        # The old inherited queue of five lost connections under real Windows bursts.
        with tempfile.TemporaryDirectory(prefix="nol-loopback-burst-") as temp:
            ws=pathlib.Path(temp).resolve()/"fixture"
            shutil.copytree(ROOT/"examples/ide-v1-sample",ws)
            proc=subprocess.Popen([sys.executable,"-B",str(ROOT/"nol.py"),"ide","--workspace",str(ws),"--port","0","--no-browser"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding="utf8")
            try:
                ready=json.loads(proc.stdout.readline())
                port=int(ready["url"].rsplit(":",1)[1]);self.assertTrue(ready["url"].startswith("http://127.0.0.1:"))
                for _ in range(2):
                    count=64;barrier=threading.Barrier(count)
                    def check(i):
                        conn=http.client.HTTPConnection("127.0.0.1",port,timeout=15)
                        try:
                            barrier.wait(timeout=15)
                            conn.request("GET","/api/session")
                            response=conn.getresponse();response.read();return response.status
                        finally:conn.close()
                    with concurrent.futures.ThreadPoolExecutor(count) as pool:
                        self.assertEqual(list(pool.map(check,range(count))),[403]*count)
                conn=http.client.HTTPConnection("127.0.0.1",port,timeout=15)
                try:
                    conn.request("GET","/api/session",headers={"X-NOL-Session":ready["token"]})
                    response=conn.getresponse();response.read();self.assertEqual(response.status,200)
                finally:conn.close()
            finally:
                proc.terminate()
                try:proc.wait(timeout=10)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=10)
                proc.stdout.close();proc.stderr.close()

if __name__=="__main__":unittest.main()
