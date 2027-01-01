/* Standalone, conservative SVG text/opaque-rect probe. No fallback to CSS page bg.
 * This is a local paint proof under narrow constraints, not universal WCAG. */
export function auditSvgRectText(root=document,collectElements=false){
 const unknown={},pairs=[],verified=new Map();
 const color=s=>{const m=s.match(/^rgb\(\s*(\d+),\s*(\d+),\s*(\d+)\s*\)$/);return m?'#'+m.slice(1).map(v=>Number(v).toString(16).padStart(2,'0')).join(''):null};
 const bounds=e=>e.getBoundingClientRect(), inview=r=>r.width>0&&r.height>0&&r.left>=0&&r.top>=0&&r.right<=innerWidth&&r.bottom<=innerHeight;
 const overlap=(a,b,p=0)=>a.left<b.right+p&&a.right>b.left-p&&a.top<b.bottom+p&&a.bottom>b.top-p;
 const plain=e=>{for(let v=e;v;v=v.parentElement){const s=getComputedStyle(v);if(s.opacity!=='1'||s.filter!=='none'||s.mixBlendMode!=='normal'||s.maskImage!=='none'||s.clipPath!=='none'||s.visibility!=='visible'||s.display==='none')return false}return true};
 const reject=(text,reason)=>{const k=text.getAttribute('class')||text.tagName;unknown[k+':'+reason]=(unknown[k+':'+reason]||0)+1};
 const selectors='.domain > text.name,.domain > text.number,.wire-node > text.wn-title,.wire-node > text.wn-sub,.wire-node > text.wn-badge,.hub > text,.wn-del > text,.overview-caption > text.overview-caption-name,.wire-label > text,.cmp-label > text';
 for(const t of root.querySelectorAll(selectors)){
  const b=bounds(t);if(b.width<=0||b.height<=0)continue;
  if(!inview(b)){reject(t,'viewport_or_clip');continue}
  const r=t.parentElement.querySelector(':scope > rect, :scope > circle'),svg=t.ownerSVGElement;
  if(!r||!svg||!(r.compareDocumentPosition(t)&Node.DOCUMENT_POSITION_FOLLOWING)||!plain(t)||!plain(r)){reject(t,'paint_compositor_or_order');continue}
  const ts=getComputedStyle(t),rs=getComputedStyle(r),tm=t.getScreenCTM(),rm=r.getScreenCTM();
  const fg=color(ts.fill),bg=color(rs.fill);
  if(!fg||!bg||ts.fillOpacity!=='1'||rs.fillOpacity!=='1'||ts.stroke!=='none'||!tm||!rm||Math.abs(tm.b)>1e-6||Math.abs(tm.c)>1e-6||tm.a<=0||tm.d<=0||Math.abs(rm.b)>1e-6||Math.abs(rm.c)>1e-6||rm.a<=0||rm.d<=0){reject(t,'unsupported_fill_or_transform');continue}
  // A conservative central rectangle excludes all rounded corners and border.
  const rb=r.getBBox(),rx=r.rx?.baseVal?.value||0,ry=r.ry?.baseVal?.value||rx,pad=rs.stroke==='none'?0:parseFloat(rs.strokeWidth)||0;
  const effectiveRx=Math.max(rx,pad),effectiveRy=Math.max(ry,pad),inv=rm.inverse();
  const corners=[[b.left,b.top],[b.right,b.top],[b.left,b.bottom],[b.right,b.bottom]].map(([x,y])=>new DOMPoint(x,y).matrixTransform(inv));
  const covered=r.tagName==='circle'?corners.every(p=>Math.hypot(p.x-r.cx.baseVal.value,p.y-r.cy.baseVal.value)<=r.r.baseVal.value-pad):corners.every(p=>p.x>=rb.x+effectiveRx&&p.x<=rb.x+rb.width-effectiveRx&&p.y>=rb.y+effectiveRy&&p.y<=rb.y+rb.height-effectiveRy);
  if(!covered){reject(t,'unproven_shape_coverage');continue}
  const sb=bounds(svg);if(b.left<sb.left||b.right>sb.right||b.top<sb.top||b.bottom>sb.bottom){reject(t,'svg_clip');continue}
  // Reject visible later SVG paint (including non-interactive paint) crossing the glyph rectangle.
  const later=[...svg.querySelectorAll('rect,circle,ellipse,line,path,polygon,polyline,text,image,use,foreignObject')].filter(e=>e!==t&&e!==r&&(r.compareDocumentPosition(e)&Node.DOCUMENT_POSITION_FOLLOWING)&&!t.contains(e));
  if(later.some(e=>{const s=getComputedStyle(e);if(s.display==='none'||s.visibility!=='visible'||s.opacity==='0')return false;const q=bounds(e);const m=e.getScreenCTM?.();const sw=(parseFloat(s.strokeWidth)||0)*Math.max(Math.abs(m?.a||1),Math.abs(m?.d||1),1);return overlap(b,q,sw)})){reject(t,'intervening_svg_paint');continue}
  // Reject pointer-active overlays at sample positions; pointer-none HTML overlays
  // are outside this narrow local SVG proof and require independent screenshot audit.
  const testPts=[[b.left+.5,b.top+.5],[(b.left+b.right)/2,(b.top+b.bottom)/2],[b.right-.5,b.bottom-.5]];
  if(!testPts.every(([x,y])=>{const e=document.elementFromPoint(x,y);return e===r||e===t||e===t.parentElement})){reject(t,'unproven_hit_underlay');continue}
  const size=parseFloat(ts.fontSize)*Math.min(tm.a,tm.d),weight=parseFloat(ts.fontWeight);
  const pair={class:t.getAttribute('class'),foreground:fg,background:bg,textSize:size>=24||size>=18.667&&weight>=700?'large':'normal',screen_font_px:size,scope:'opaque_local_svg_shape_no_intervening_svg_paint'};
  pairs.push(pair);if(collectElements)verified.set(t,pair);
 }
 return {schema:'nol.svg-local-rect-contrast.v1',pairs,unknown,...(collectElements?{verified}:{}),limitations:'Only explicitly supported SVG direct text on opaque rect/circle; no universal contrast, arbitrary overlays, gradients, filters, masks, or other background shapes.'};
}
