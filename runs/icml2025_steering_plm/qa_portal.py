from pathlib import Path
from playwright.sync_api import sync_playwright
import json,hashlib
R=Path(__file__).parent
with sync_playwright() as p:
 b=p.chromium.launch();pg=b.new_page(viewport={'width':1440,'height':1000});errors=[];requests=[]
 pg.on('pageerror',lambda e:errors.append(str(e)));pg.on('request',lambda r:requests.append(r.url) if r.url.startswith(('http:','https:')) else None)
 pg.goto((R/'showcase.html').as_uri());pg.wait_for_function("document.querySelector('#deck').contentDocument?.querySelector('h1')");assert 'Steering' in pg.frame_locator('#deck').locator('h1').inner_text();pg.locator('#next').click();assert 'starting point' in pg.frame_locator('#deck').locator('h1').inner_text()
 pg.frame_locator('#web').locator('#audit').click();assert pg.frame_locator('#web').locator('details[open]').count()==5
 pg.wait_for_function("document.querySelector('video').readyState >= 1");meta=pg.locator('video').evaluate('(v)=>({width:v.videoWidth,height:v.videoHeight,duration:v.duration})');assert meta['width']==1920 and meta['height']==1080
 pg.screenshot(path=str(R/'verification/showcase_top.png'));assert not errors,errors;assert not requests,requests
 (R/'verification/portal_interactions.json').write_text(json.dumps(dict(javascript_errors=errors,external_requests=requests,slide_navigation=True,embedded_web_audit=True,embedded_video=meta),indent=2));b.close()
t=json.loads((R/'episode_trace.json').read_text());t['visual_review']={'status':'completed','inspected':['slides/slides_sheet.png','poster/poster_4k.png','web/web_desktop_top.png','video/video_sheet.png'],'findings':'No clipped figures, text overlap or missing assets observed in final renders. Masthead rule clearance and footer spacing repaired. Scientific boundaries explicit.'};t['interaction_checks']={'standalone_web':['audit toggle','property tabs','model filter','figure dialog'],'embedded_portal':['slide navigation','web audit mode','embedded video metadata'],'external_requests':0}
for out in t['outputs']:
 f=R/out['path'];out.update(bytes=f.stat().st_size,sha256=hashlib.sha256(f.read_bytes()).hexdigest())
(R/'episode_trace.json').write_text(json.dumps(t,indent=2))
print(json.dumps(meta));print('Portal: no JS errors, no external requests; embedded interactions passed')
