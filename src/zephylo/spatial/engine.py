"""Live Chromium geometry inspection. No screenshot or LLM guesses."""

from pathlib import Path
from playwright.sync_api import sync_playwright
from zephylo.contracts.narrative import Mode
from zephylo.contracts.telemetry import SpatialReport, Violation

# Inspect visible boxes and direct text ranges. Ancestor/descendant containment is
# intentional; only peer semantic blocks and text ranges are overlap candidates.
# === Browser-side geometry measurements ===
INSPECT = r"""({width,height,mode}) => {
 const violations=[], measurements={};
 const add=(kind,el,message)=>violations.push({kind,selector:label(el),message});
 const label=e=>{if(e.id)return '#'+CSS.escape(e.id);const path=[];while(e&&e!==document.body){let i=1,p=e.previousElementSibling;while(p){if(p.tagName===e.tagName)i++;p=p.previousElementSibling;}path.unshift(e.tagName.toLowerCase()+':nth-of-type('+i+')');e=e.parentElement;}return 'body'+(path.length?' > '+path.join(' > '):'');};
 const visible=e=>{const s=getComputedStyle(e),r=e.getBoundingClientRect();return s.display!=='none'&&s.visibility!=='hidden'&&Number(s.opacity)!==0&&r.width>0&&r.height>0&&(!e.closest('details:not([open])')||e.tagName==='DETAILS'||e.tagName==='SUMMARY');};
 const els=[...document.body.querySelectorAll('*')].filter(e=>!e.closest('svg,.arc-ornaments')&&visible(e));
 const canvas=document.querySelector('[data-canvas]')||document.body;
 const box=canvas.getBoundingClientRect();
 if(mode!=='web' && (Math.abs(box.width-width)>1||Math.abs(box.height-height)>1))add('canvas',canvas,`Expected ${width}x${height}, got ${box.width}x${box.height}`);
 if(document.documentElement.scrollWidth>width+1)add('overflow',document.documentElement,'Document exceeds viewport width');
 const semantic=els.filter(e=>e.matches('[data-spatial="block"],section,article,header,footer,details')||['absolute','fixed'].includes(getComputedStyle(e).position));
 const texts=[];
 const images=els.filter(e=>e.tagName==='IMG');
 const graphics=els.filter(e=>e.matches('table,.ve-box,[data-layout-node]'));
 const charts=[...document.querySelectorAll('[data-result-chart] svg[role=img]')]
   .filter(e=>!e.closest('.arc-ornaments,[aria-hidden=true]')&&visible(e));
 measurements.visible_images=images.filter(e=>e.complete&&e.naturalWidth>0).length;
 measurements.visible_graphics=graphics.length+charts.length+measurements.visible_images;
 measurements.decoded_image_ratio=images.length?measurements.visible_images/images.length:1;
 measurements.source_locators=els.filter(e=>e.matches('footer,.cite')&&e.innerText.trim()).length;
 const main=document.querySelector('main')||canvas;
 measurements.content_height_ratio=main.getBoundingClientRect().height/height;
 const area=[...els.filter(e=>e.matches('img,table,.ve-box,[data-layout-node],h1,p,li')),...charts].reduce((sum,e)=>{
   const r=e.getBoundingClientRect();return sum+Math.max(0,Math.min(width,r.right)-Math.max(0,r.left))*Math.max(0,Math.min(height,r.bottom)-Math.max(0,r.top));
 },0);
 measurements.occupied_area_ratio=Math.min(1,area/(width*height));
 const visualCards=[...document.querySelectorAll('.ve-stat,.ve-card,.ve-step,.ve-pane,.ve-banner')].filter(visible);
 const cardCoverage=visualCards.map(e=>{
   const items=[...e.querySelectorAll('strong,small,span')];
   const textRects=items.flatMap(n=>{const range=document.createRange();range.selectNodeContents(n);return [...range.getClientRects()];});
   const r=e.getBoundingClientRect();
   return textRects.reduce((n,t)=>n+t.width*t.height,0)/Math.max(1,r.width*r.height);
 });
 if(cardCoverage.length)measurements.visual_card_ink_ratio=Math.min(...cardCoverage);
 function rgb(s){const m=s.match(/[\d.]+/g);return m?m.slice(0,3).map(Number):[0,0,0]}
 function lum(c){return c.map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4}).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0)}
 for(const e of els){
  const r=e.getBoundingClientRect(),s=getComputedStyle(e);
  if(r.left < -1 || r.right>width+1 || (mode!=='web'&&(r.top < -1||r.bottom>height+1))) add('overflow',e,'Box crosses canvas boundary');
  if(['hidden','clip','auto','scroll'].includes(s.overflowY)&&e.scrollHeight>e.clientHeight+2)add('clipping',e,'Content exceeds vertical box');
  if(['hidden','clip','auto','scroll'].includes(s.overflowX)&&e.scrollWidth>e.clientWidth+2)add('clipping',e,'Content exceeds horizontal box');
  if(e.tagName==='IMG'&&(!e.complete||e.naturalWidth===0))add('asset',e,'Image did not load');
  for(const n of e.childNodes){if(n.nodeType!==Node.TEXT_NODE||!n.textContent.trim())continue;
   if(parseFloat(s.fontSize)<12)add('font',e,'Text is smaller than 12 CSS px');
   let bg=e;while(bg&&getComputedStyle(bg).backgroundColor==='rgba(0, 0, 0, 0)')bg=bg.parentElement;
   const background=bg?rgb(getComputedStyle(bg).backgroundColor):[255,255,255],fg=rgb(s.color);
   const a=lum(background),b=lum(fg),ratio=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
   if(ratio<3)add('contrast',e,'Text contrast below 3:1');
   const range=document.createRange();range.selectNodeContents(n);
   for(const t of range.getClientRects()){
    if(t.width<1||t.height<1)continue;
    texts.push({el:e,r:t});
    if(t.left < -1||t.right>width+1||(mode!=='web'&&(t.top< -1||t.bottom>height+1)))add('overflow',e,'Text crosses canvas boundary');
    let parent=e;while(parent&&parent!==document.body){const ps=getComputedStyle(parent),pr=parent.getBoundingClientRect();if((['hidden','clip'].includes(ps.overflowY)&&(t.bottom>pr.bottom+2||t.top<pr.top-2))||(['hidden','clip'].includes(ps.overflowX)&&(t.right>pr.right+2||t.left<pr.left-2))){add('clipping',e,'Text clipped by ancestor');break;}parent=parent.parentElement;}
   }
  }
 }
 const intersects=(a,b)=>Math.min(a.right,b.right)-Math.max(a.left,b.left)>2&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>2;
 const overlaps=new Set();
 function overlap(a,b,ra,rb){if(a===b||a.contains(b)||b.contains(a)||!intersects(ra,rb))return;const key=[label(a),label(b)].sort().join('|');if(!overlaps.has(key)){overlaps.add(key);add('overlap',a,'Intersects '+label(b));}}
 for(const ornament of document.querySelectorAll('.arc-ornament')){
  const r=ornament.getBoundingClientRect();
  if(r.left<0||r.top<0||r.right>width||r.bottom>height)add('overflow',ornament,'ArcDeck ornament outside canvas');
  if(texts.some(t=>intersects(t.r,r))||els.some(e=>e.matches('img,table')&&intersects(e.getBoundingClientRect(),r)))
    add('overlap',ornament,'ArcDeck ornament intersects protected content');
 }
 for(let i=0;i<semantic.length;i++)for(let j=i+1;j<semantic.length;j++)overlap(semantic[i],semantic[j],semantic[i].getBoundingClientRect(),semantic[j].getBoundingClientRect());
 for(let i=0;i<texts.length;i++)for(let j=i+1;j<texts.length;j++)overlap(texts[i].el,texts[j].el,texts[i].r,texts[j].r);
 if(mode==='poster'){
  const columns=[...document.querySelectorAll('[data-column],.col,.column')].filter(visible);
  if(columns.length!==3)add('column_balance',canvas,`Expected 3 columns, found ${columns.length}`);
  else{
   const bottoms=columns.map(c=>{const children=[...c.children].filter(visible);return children.length?Math.max(...children.map(e=>e.getBoundingClientRect().bottom)):c.getBoundingClientRect().top;});
   const delta=Math.max(...bottoms)-Math.min(...bottoms);measurements.column_bottom_delta=delta;
   if(delta>40)add('column_balance',canvas,`Column bottom delta ${delta.toFixed(1)} exceeds 40px`);
   const footer=document.querySelector('footer');if(footer){const gap=footer.getBoundingClientRect().top-Math.max(...bottoms);measurements.footer_gap=gap;if(gap<16)add('footer_gap',footer,`Footer gap ${gap.toFixed(1)} is below 16px`);}else add('footer_gap',canvas,'Missing poster footer');
  }
 }
 return {violations,measurements};
}"""


# === Viewport and disclosure-state orchestration ===
class SpatialEngine:
    """Inspect rendered artifacts with live Chromium geometry."""

    def check(self, path: str | Path, mode: Mode | str) -> SpatialReport:
        """Measure visible geometry across the modality viewport and disclosure states."""
        mode = Mode(mode)
        path = Path(path).resolve(strict=True)
        sizes = (
            [(1440, 1000), (390, 844)]
            if mode == Mode.WEB
            else [(2000, 1415)] if mode == Mode.POSTER else [(1280, 720)]
        )
        violations, measurements = [], {}
        observations = 0
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                for width, height in sizes:
                    page = browser.new_page(
                        viewport={"width": width, "height": height}, reduced_motion="reduce"
                    )
                    # Deterministic offline publishing: external resources are blocked.
                    page.route(
                        "**/*",
                        lambda route: (
                            route.abort()
                            if route.request.url.startswith(("http:", "https:"))
                            else route.continue_()
                        ),
                    )
                    page.goto(path.as_uri(), wait_until="load")
                    page.evaluate("document.fonts.ready")
                    states = ["executive", "audit"] if mode == Mode.WEB else ["canvas"]
                    for state in states:
                        if state == "audit":
                            page.evaluate(
                                "document.querySelectorAll('details').forEach(d=>d.open=true)"
                            )
                        result = page.evaluate(
                            INSPECT, {"width": width, "height": height, "mode": mode.value}
                        )
                        observations += 1
                        label = f"{width}x{height}:{state}"
                        violations.extend(
                            Violation(**violation, viewport=label)
                            for violation in result["violations"]
                        )
                        measurements.update(
                            {
                                label + ":" + measurement_name: float(violation)
                                for measurement_name, violation in result["measurements"].items()
                            }
                        )
                    page.close()
            finally:
                browser.close()
        return SpatialReport(
            mode=mode, violations=violations, measurements=measurements, observations=observations
        )
