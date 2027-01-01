"""Independent browser negative/positive synthetic paint probe; no network."""
import json, os, pathlib
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
source=(ROOT/'tools/design_svg_contrast_probe.mjs').read_text(encoding='utf8').replace('export function','function',1)
js='() => {'+source+';return auditSvgRectText(document)}'
base='''<svg width="420" height="220" xmlns="http://www.w3.org/2000/svg">
<style>text{pointer-events:none;fill:#ffffff;font-size:12px}rect,circle{fill:#161616}</style>
{content}</svg>'''
rect='<g class="domain"><rect x="10" y="10" width="180" height="60" rx="0"/><text class="name" x="30" y="38">Opaque</text></g>'
circle='<g class="hub"><circle cx="260" cy="50" r="45"/><text x="242" y="54">Hub</text></g>'
fixtures=[('solid',rect+circle,2),('transparent',rect.replace('<rect','<rect opacity=".6"'),0),('ancestor_filter',rect.replace('<g class','<g style="filter:blur(1px)" class'),0),('gradient','<defs><linearGradient id="a"><stop stop-color="white"/><stop offset="1" stop-color="black"/></linearGradient></defs>'+rect.replace('<rect','<rect style="fill:url(#a)"'),0),('overlap',rect+'<rect x="28" y="25" width="65" height="20" style="fill:white;pointer-events:none"/>',0),('outside',rect.replace('x="30"','x="180"'),0),('stroke',rect.replace('<text','<text stroke="red"'),0)]
with sync_playwright() as pw:
 chrome=os.environ.get('NOL_CHROMIUM',r'C:\Program Files\Google\Chrome\Application\chrome.exe')
 opts={'headless':True,'args':['--disable-background-networking']}
 if pathlib.Path(chrome).is_file():opts['executable_path']=chrome
 browser=pw.chromium.launch(**opts);page=browser.new_page(viewport={'width':500,'height':300});page.route('**/*',lambda r:r.abort());results=[]
 for label,content,n in fixtures:
  page.set_content(base.replace('{content}',content));d=page.evaluate(js);assert len(d['pairs'])==n,(label,d)
  if n:assert all(x['foreground']=='#ffffff' and x['background']=='#161616' for x in d['pairs']),d
  else:assert sum(d['unknown'].values())==1,(label,d)
  results.append({'name':label,'pairs':len(d['pairs']),'unknown':sum(d['unknown'].values())})
 browser.close()
print(json.dumps({'status':'PASS_SCOPED','cases':results},sort_keys=True))
