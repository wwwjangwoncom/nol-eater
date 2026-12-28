import copy,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'cli'))
import lod_media_nodes as m
def cap():
 s='a'*64;c='b'*40;g={'status':'PASS','receipt_sha256':'c'*64,'ui_commit':c,'ui_source_sha256':s}
 frames=[{'index':i,'scheduled_ms':i*500,'observed_ms':i*500+10,'sha256':format(i+1,'064x'),'size':123} for i in range(20)]
 return {'performance_gate':g,'ui_commit':c,'ui_source_sha256':s,'timeline':{'source_sha256':s,'fixture_sha256':'d'*64,'renderer_source_sha256':'e'*64,'actual_ui':True,'width':1920,'height':1080,'fps':2,'duration_ms':10000,'frames':frames}}
def enc(c):
 def item(codec,h):return {'sha256':h*64,'size':1000,'width':1920,'height':1080,'duration_ms':10000,'audio_streams':0,'video_streams':1,'codec':codec}
 return {'capture':c,'receipt':{'timeline_sha256':c['timeline_sha256'],'frame_manifest_sha256':c['frame_manifest_sha256'],'encoder_source_sha256':'f'*64,'mp4':item('h264','1'),'gif':item('gif','2')}}
class Media(unittest.TestCase):
 def test_performance_hold(self):
  v=cap();v['performance_gate']['status']='HOLD';self.assertEqual(m.run(m.CAPTURE,v)['status'],'HOLD')
  v=cap();v['performance_gate']['ui_source_sha256']='9'*64;self.assertEqual(m.run(m.CAPTURE,v)['status'],'HOLD')
  v=cap();v['timeline']=None;self.assertTrue(m.run(m.CAPTURE,v)['capture_allowed'])
 def test_actual_timing(self):
  v=cap();c=m.run(m.CAPTURE,v);self.assertEqual(c['status'],'PASS');self.assertEqual(c,m.run(m.CAPTURE,v))
  for mutate in (lambda v:v['timeline'].update(actual_ui=False),lambda v:v['timeline']['frames'][1].update(observed_ms=9000),lambda v:v['timeline']['frames'].pop(),lambda v:v['timeline'].update(width=720)):
   v=cap();mutate(v);self.assertEqual(m.run(m.CAPTURE,v)['status'],'HOLD')
 def test_frame(self):
  c=m.run(m.CAPTURE,cap());f=c['timeline']['frames'][0];r={'capture':c,'frame_index':0,'receipt':{'timeline_sha256':c['timeline_sha256'],'index':0,'sha256':f['sha256'],'size':123,'width':1920,'height':1080}}
  self.assertEqual(m.run(m.FRAME,r)['status'],'PASS');r['receipt']['sha256']='9'*64;self.assertEqual(m.run(m.FRAME,r)['status'],'HOLD')
  c['timeline_sha256']='9'*64
  with self.assertRaises(ValueError):m.run(m.FRAME,r)
 def test_encode_verify(self):
  c=m.run(m.CAPTURE,cap());v=enc(c);e=m.run(m.ENCODE,v);self.assertEqual(e['status'],'PASS')
  v=enc(c);v['receipt']['mp4']['audio_streams']=1;self.assertEqual(m.run(m.ENCODE,v)['status'],'HOLD')
  v=enc(c);v['receipt']['gif']['duration_ms']=5000;self.assertEqual(m.run(m.ENCODE,v)['status'],'HOLD')
  r={'timeline_sha256':c['timeline_sha256'],'mp4_sha256':'1'*64,'gif_sha256':'2'*64,'mp4_full_decode':True,'gif_full_decode':True,'source_frames_verified':True,'visual_review_passed':False};v={'capture':c,'encode':e,'receipt':r};self.assertEqual(m.run(m.VERIFY,v)['status'],'HOLD')
  r['visual_review_passed']=True;self.assertEqual(m.run(m.VERIFY,v)['status'],'PASS');r['gif_sha256']='3'*64;self.assertEqual(m.run(m.VERIFY,v)['status'],'HOLD')
if __name__=='__main__':unittest.main()
