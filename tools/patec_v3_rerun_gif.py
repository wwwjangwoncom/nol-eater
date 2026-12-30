"""Render a 12s terminal-receipt GIF from a real subprocess. Not a screen recording."""
import json,pathlib,subprocess,sys,textwrap
from PIL import Image, ImageDraw, ImageFont
ROOT=pathlib.Path(__file__).resolve().parents[1]
command="python -B tools/patec_v3_rerun_demo.py"
p=subprocess.run([sys.executable,"-B",str(ROOT/"tools/patec_v3_rerun_demo.py")],cwd=ROOT,capture_output=True,encoding="utf8",text=True,check=True)
lines=p.stdout.splitlines(); raw=json.loads(lines[0]); assert raw["result"]["value"]==42 and raw["extra_llm_calls"]==0
OUT=ROOT/"reports"/"v3-master-upgrade";OUT.mkdir(parents=True,exist_ok=True)
(OUT/"benchmark_demo_stdout.txt").write_text(p.stdout,encoding="utf8")
fontpath=pathlib.Path("C:/Windows/Fonts/consola.ttf")
font=ImageFont.truetype(str(fontpath),26);small=ImageFont.truetype(str(fontpath),19)
def frame(stage):
    im=Image.new("RGB",(1280,720),"#08111f");d=ImageDraw.Draw(im)
    d.rounded_rectangle((43,48,1237,670),radius=24,fill="#111c2e",outline="#273849",width=3)
    for i,c in enumerate(["#fb7185","#fbbf24","#34d399"]):d.ellipse((70+i*30,72,88+i*30,90),fill=c)
    d.text((188,65),"NOL-EATER / actual CLI receipt",font=small,fill="#adc3d9")
    d.text((70,122),"$ "+command,font=font,fill="#b3f5e5")
    if stage>=1:
        ys=200
        for line in json.dumps(raw,indent=2,ensure_ascii=True).splitlines():
            d.text((70,ys),line,font=font,fill="#e4eef9");ys+=30
    if stage>=2:
        d.text((70,580),lines[1],font=small,fill="#9dd9ff")
        d.text((70,615),"0 runtime LLM calls  |  Recorded stdout, rendered for legibility",font=small,fill="#64e6b6")
    d.text((48,687),"Local checkout only. GIF hold durations are presentation timing, not execution latency.",font=small,fill="#a2b3c5")
    return im
path=ROOT/"docs"/"social"/"nol-eater-v3-fixed-n-cli.gif"
frames=[frame(i) for i in (0,1,2)]
frames[0].save(path,save_all=True,append_images=frames[1:],duration=[2200,4600,5200],loop=0,optimize=True)
im=Image.open(path);dur=sum((im.seek(i),im.info["duration"])[1] for i in range(im.n_frames));assert dur==12000
print(path.name,im.size,im.n_frames,dur)

