"""Render source-bound comparison metrics from verified NOL node result."""
import argparse,json,hashlib
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
def render(receipt,output,fontdir='/usr/share/fonts/truetype/dejavu'):
 r=json.loads(Path(receipt).read_text());v=r['result']['value'];assert r['node_id']=='media.comparison_card.v1' and v['status']=='PASS' and not v['lod_performance_claim']
 assert hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()==r['result_sha256']
 f=v['facts'];a=f['ab'];w=f['warm_change'];q=f['warm_change_independent'];e=f['dependency_example'];u=f['design_review'];m=a['median_llm_us']/1e6;n=a['median_nol_us']/1e6
 im=Image.new('RGB',(1920,1080),'#081522');dr=ImageDraw.Draw(im)
 for x in range(0,1920,80):dr.line((x,0,x,1080),fill='#101f33')
 for y in range(0,1080,80):dr.line((0,y,1920,y),fill='#101f33')
 def font(n,b=False):return ImageFont.truetype(str(Path(fontdir)/('DejaVuSans-Bold.ttf' if b else 'DejaVuSans.ttf')),n)
 def t(x,y,s,z=32,col='#edf8ff',b=False):dr.text((x,y),s,font=font(z,b),fill=col)
 def card(x,y,W,H):dr.rounded_rectangle((x,y,x+W,y+H),radius=26,fill='#10273b',outline='#36556a',width=2)
 def bar(x,y,W,q,col):dr.rounded_rectangle((x,y,x+W,y+28),radius=14,fill='#273c50');z=max(8,round(W*q));dr.rounded_rectangle((x,y,x+z,y+28),radius=min(z//2,14),fill=col)
 t(90,50,'NOL–EATER',38,'#64f4c8',True);t(1340,55,'VERIFIED BENCHMARKS',27,'#a8c3d3',True);dr.line((90,121,1830,121),fill='#36556a',width=2)
 t(90,154,'Reuse the work. Verify the result.',68,'#f3fbff',True)
 card(90,265,840,500);card(970,265,860,500)
 t(125,300,'01  SAME BRIEFING TASK',34,'#bdadff',True)
 t(125,366,a['model'],30);t(620,356,f'{m:.3f} s',44,'#bdadff',True);bar(125,420,765,1,'#bdadff')
 t(125,479,'NOL deterministic chain',30);t(620,469,f'{n:.3f} s',44,'#64f4c8',True);bar(125,533,765,n/m,'#64f4c8')
 t(125,602,f'{v["ab_ratio_x100"]/100:.1f}×',70,'#64f4c8',True);t(445,623,'elapsed-time ratio',28,'#d4e8f1',True)
 t(125,704,f'{a["provider_reported_total_tokens"]:,} provider tokens  /  0 runtime LLM calls',26,'#cfe7ef',True);t(125,738,'Both 3/3 correct; same semantic SHA',21,'#a9c6d4')
 t(1005,300,'02  WARM 520-FILE CHANGE',34,'#64f4c8',True)
 for y,label,x,ratio in [(365,'MEASUREMENT A',w,v['warm_ratio_x100']),(530,'INDEPENDENT QA',q,v['independent_warm_ratio_x100'])]:
  t(1005,y,label,25,'#a9c6d4',True);t(1005,y+42,f'{x["median_full_us"]/1000:.2f} → {x["median_delta_us"]/1000:.2f} ms',34,'#dceff4',True);t(1490,y+20,f'{ratio/100:.2f}×',55,'#64f4c8',True)
  bar(1005,y+94,790,x['median_delta_us']/x['median_full_us'],'#64f4c8')
 t(1005,704,'Both 4/4 SHA matches  •  0 runtime LLM calls',26,'#cfe7ef',True);t(1005,738,'Separate warm runs; cold initial setup excluded',21,'#a9c6d4')
 t(90,800,'Separate dependency example:',27,'#a9c6d4',True);t(640,794,f'{e["edited_source_files"]} edited source  →  {e["executed_nodes"]} executed  +  {e["reused_nodes"]} reused',35,'#e9f9fc',True)
 t(90,867,f'{u["provider_reported_total_tokens"]:,} provider tokens',36,'#bdadff',True);t(650,875,'T13 build/design review only  •  4 model turns',28,'#d4e8f1',True)
 t(90,922,'Includes cached input; 2 archived + 2 agent-attested receipts. Not billing or runtime usage.',25,'#a9c6d4')
 t(90,975,'Separate synthetic fixtures; no universal speed claim or LOD performance verdict.',24,'#a9c6d4');t(90,1027,'NOL–EATER  /  SOURCE-BOUND EVIDENCE',19,'#64f4c8',True)
 p=Path(output);assert not p.exists();im.save(p);return {'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'size':p.stat().st_size,'node_result_sha256':r['result_sha256'],'width':1920,'height':1080}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--receipt',required=True);p.add_argument('--output',required=True);p.add_argument('--fontdir',default='/usr/share/fonts/truetype/dejavu');a=p.parse_args();print(json.dumps(render(a.receipt,a.output,a.fontdir)))
