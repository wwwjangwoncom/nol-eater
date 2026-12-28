"""Fixed local frame export, encode and verify; one NOL node per role."""
import argparse,hashlib,json,subprocess,shutil
from decimal import Decimal,ROUND_HALF_UP
from pathlib import Path
from lod_capture_live import run_node,canon
def command(exe,args,timeout=180):
 path=shutil.which(exe);assert path
 return subprocess.run([path,*args],capture_output=True,timeout=timeout,check=True).stdout
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def probe(p):
 d=json.loads(command('ffprobe',['-v','error','-show_entries','format=duration:stream=codec_type,codec_name,width,height','-of','json',str(p)]));vs=[x for x in d['streams'] if x['codec_type']=='video'];v=vs[0]
 return {'sha256':h(p),'size':p.stat().st_size,'width':v['width'],'height':v['height'],'duration_ms':int((Decimal(d['format']['duration'])*1000).to_integral_value(rounding=ROUND_HALF_UP)),'audio_streams':sum(x['codec_type']=='audio' for x in d['streams']),'video_streams':len(vs),'codec':v['codec_name']}
def check_frames(root,c):
 for f in c['timeline']['frames']:
  p=root/'frames'/f'frame-{f["index"]:03d}.png';assert p.stat().st_size==f['size'] and h(p)==f['sha256']
def frame(repo,root,index,out):
 from PIL import Image
 c=json.loads((root/'capture-receipt.json').read_text());assert c['status']=='PASS' and not out.exists() and 0<=index<len(c['timeline']['frames'])
 p=root/'frames'/f'frame-{index:03d}.png';f=c['timeline']['frames'][index];assert h(p)==f['sha256'] and p.stat().st_size==f['size']
 with Image.open(p) as im:w,hh=im.size
 out.write_bytes(p.read_bytes());r=run_node(repo,'media.frame_extract_receipt.v1',{'capture':c,'frame_index':index,'receipt':{'timeline_sha256':c['timeline_sha256'],'index':index,'sha256':h(out),'size':out.stat().st_size,'width':w,'height':hh}});print(canon(r))
def encode(repo,root,out):
 c=json.loads((root/'capture-receipt.json').read_text());assert c['status']=='PASS' and not out.exists();check_frames(root,c)
 out.mkdir();fps=str(c['timeline']['fps']);seq=str(root/'frames'/'frame-%03d.png');m=out/'LOD-real-preview.mp4';g=out/'LOD-real-preview.gif'
 command('ffmpeg',['-nostdin','-v','error','-n','-framerate',fps,'-i',seq,'-t','10','-vf','fps=30,format=yuv420p','-an','-c:v','libx264','-preset','veryfast','-crf','17','-movflags','+faststart',str(m)])
 command('ffmpeg',['-nostdin','-v','error','-n','-framerate',fps,'-i',seq,'-t','10','-filter_complex','[0:v]split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=sierra2_4a','-loop','0','-an',str(g)])
 r={'timeline_sha256':c['timeline_sha256'],'frame_manifest_sha256':c['frame_manifest_sha256'],'encoder_source_sha256':h(Path(__file__)),'mp4':probe(m),'gif':probe(g)};z=run_node(repo,'media.encode_clip_receipt.v1',{'capture':c,'receipt':r});(out/'encode-receipt.json').write_text(canon(z));print(canon(z))
def verify(repo,root,out,visual):
 c=json.loads((root/'capture-receipt.json').read_text());e=json.loads((out/'encode-receipt.json').read_text());assert c['status']==e['status']=='PASS';m=out/'LOD-real-preview.mp4';g=out/'LOD-real-preview.gif';mp=probe(m);gi=probe(g);assert mp==e['receipt']['mp4'] and gi==e['receipt']['gif']
 for p in (m,g):command('ffmpeg',['-nostdin','-v','error','-i',str(p),'-f','null','-'])
 check_frames(root,c);r={'timeline_sha256':c['timeline_sha256'],'mp4_sha256':mp['sha256'],'gif_sha256':gi['sha256'],'mp4_full_decode':True,'gif_full_decode':True,'source_frames_verified':True,'visual_review_passed':visual};print(canon(run_node(repo,'media.verify_clip.v1',{'capture':c,'encode':e,'receipt':r})))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('op',choices=('frame','encode','verify'));p.add_argument('--repo',type=Path,required=True);p.add_argument('--capture',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--index',type=int,default=0);p.add_argument('--visual-review-passed',action='store_true');a=p.parse_args();r=a.repo.resolve();c=a.capture.resolve();o=a.out.resolve()
 if a.op=='frame':frame(r,c,a.index,o)
 elif a.op=='encode':encode(r,c,o)
 else:verify(r,c,o,a.visual_review_passed)
