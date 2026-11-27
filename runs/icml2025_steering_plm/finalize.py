from pathlib import Path
import json,subprocess,base64,re,hashlib
from playwright.sync_api import sync_playwright
from PIL import Image,ImageDraw,ImageFont
import fitz
R=Path(__file__).parent;cli=str((R/'../../.venv/bin/zephylo').resolve())
# Final reports must come from the public CLI, never substituted measurements.
reports={}
for mode,paths in [('slide',sorted((R/'slides').glob('slide_*.html'))),('poster',[R/'poster/poster.html']),('web',[R/'web/index.html'])]:
 for f in paths:
  res=subprocess.run([cli,'spatial','--mode',mode,str(f)],capture_output=True,text=True,check=True);j=json.loads(res.stdout);reports[str(f.relative_to(R))]=j;(R/'verification'/f'{mode}_{f.stem}_final.json').write_text(res.stdout)
  assert j['blockers']==0
poster=reports['poster/poster.html']['measurements'];assert next(v for k,v in poster.items() if k.endswith('footer_gap'))>=18
assert next(v for k,v in poster.items() if k.endswith('column_bottom_delta'))<=35
# Main-body punctuation/linebreak cleanup without changing quantitative content.
p=R/'narrative/paper_full.md';s=p.read_text();s=re.sub(r'(?<=[a-z])-\n(?=[a-z])','',s);p.write_text(s)
# Native true-size PDF, A0 landscape, preserving the entire design canvas.
with sync_playwright() as pw:
 b=pw.chromium.launch();pg=b.new_page(viewport={'width':2000,'height':1415},device_scale_factor=2);pg.goto((R/'poster/poster.html').as_uri());pg.screenshot(path=str(R/'poster/poster_4k.png'));pg.pdf(path=str(R/'poster/canvas.pdf'),width='2000px',height='1415px',print_background=True,margin=dict(top='0',bottom='0',left='0',right='0'));b.close()
src=fitz.open(R/'poster/canvas.pdf');dst=fitz.open();page=dst.new_page(width=1189/25.4*72,height=841/25.4*72);page.show_pdf_page(page.rect,src,0);dst.save(R/'poster/poster_A0.pdf');dst.close();src.close()
# Use Zephylo's per-canvas density contract for pagination, rather than forcing the whole narrative onto one frame.
ir=json.loads((R/'narrative/rst_tree.json').read_text());board=json.loads((R/'video/storyboard.json').read_text())
(R/'narrative/paginated').mkdir(exist_ok=True)
for row in board:
 seg=json.loads(json.dumps(ir));seg['commitments']['must_include']=['root'];seg['root']['children']=[];seg['root']['text']=row['narration'];seg['root']['title']=row['title'];path=R/f'narrative/paginated/segment_{row["slide"]:02}.json';path.write_text(json.dumps(seg,indent=2))
 for mode in ['slide','video']:
  subprocess.run([cli,'plan',str(path),'--mode',mode,'-o',str(R/f'narrative/paginated/{mode}_{row["slide"]:02}_plan.json')],check=True,capture_output=True)
# Keep the actual poster nucleus copy, including protocol/default/interpretation prose, separately countable.
with sync_playwright() as pw:
 b=pw.chromium.launch();pg=b.new_page();pg.goto((R/'poster/poster.html').as_uri());prose=pg.locator('[data-column] p').all_text_contents();b.close()
(R/'poster/nucleus_copy.md').write_text('\n\n'.join(prose));wordcount=len(' '.join(prose).split());assert 400<=wordcount<=520,wordcount
# Retain all top-level nuclei and their ancestors in a dedicated source used by official planner.
pir=json.loads(json.dumps(ir));pir['root']['children']=[{**n,'children':[]} for n in pir['root']['children']]
(R/'narrative/poster_nuclei.json').write_text(json.dumps(pir,indent=2))
subprocess.run([cli,'plan',str(R/'narrative/poster_nuclei.json'),'--mode','poster','--budget','520','-o',str(R/'narrative/poster_plan.json')],check=True,capture_output=True)
# Video verification: full decode, independently inspect metadata from actual file.
ff='../paper2x/.venv/lib/python3.12/site-packages/imageio_ffmpeg/binaries/ffmpeg-macos-aarch64-v9.0'
r=subprocess.run([ff,'-i',str(R/'video/presentation.mp4'),'-f','null','-'],capture_output=True,text=True,check=True);(R/'verification/video_decode.log').write_text(r.stderr)
assert '1920x1080' in r.stderr and '30 fps' in r.stderr and 'Audio: aac' in r.stderr
sheet=Image.new('RGB',(1536,4*320),'#F7FAF9');draw=ImageDraw.Draw(sheet); sheetfont=ImageFont.truetype('/System/Library/Fonts/Menlo.ttc',15)
for i,row in enumerate(board):
 out=R/f'video/video_frame_{i+1:02}.png';t=(row['start']+row['end'])/2
 subprocess.run([ff,'-y','-ss',str(t),'-i',str(R/'video/presentation.mp4'),'-frames:v','1',str(out)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
 im=Image.open(out).resize((496,279));x=i%3*512+8;y=i//3*320+8;sheet.paste(im,(x,y));draw.text((x,y+284),f'{i+1:02}   {row["start"]:6.1f} - {row["end"]:6.1f} sec',fill='#111827',font=sheetfont)
sheet.save(R/'video/video_sheet.png')
# Self-contained portal: includes all raster assets, HTML pages and video as inline payloads.
def uri(path):
 path=R/path;mime={'.png':'image/png','.mp4':'video/mp4','.srt':'text/plain'}.get(path.suffix,'application/octet-stream');return 'data:'+mime+';base64,'+base64.b64encode(path.read_bytes()).decode()
def inlinehtml(path):
 s=(R/path).read_text();return re.sub(r'src="../figures/(fig_\d.png)"',lambda m:'src="'+uri('figures/'+m[1])+'"',s)
slidepayload=[inlinehtml(f'slides/slide_{i:02}.html') for i in range(1,13)]
web=inlinehtml('web/index.html');posteruri=uri('poster/poster_4k.png');viduri=uri('video/presentation.mp4')
style='''*{box-sizing:border-box}body{margin:0;background:#fff;color:#111827;font-family:Arial,Helvetica,sans-serif}main{max-width:1360px;margin:auto;padding:45px 32px}h1{font-size:56px;letter-spacing:-2px;margin:15px 0}p{font-size:19px;line-height:1.5}nav{display:flex;gap:25px;border-bottom:1px solid #DCE5E2;padding:20px 0;flex-wrap:wrap}a{color:#0F766E}section{padding:40px 0;border-bottom:1px solid #DCE5E2}h2{font-size:32px}button{background:#fff;border:1px solid #DCE5E2;padding:10px 16px;color:#0F766E;cursor:pointer;font-size:16px}.framebox{width:100%;overflow:auto}#deck{width:1280px;height:720px;border:0}#web{width:100%;height:850px;border:1px solid #DCE5E2}img,video{width:100%;height:auto}small{color:#4B5563;font-size:14px}.metrics{display:flex;gap:45px;margin:30px 0}.metrics b{font-size:34px;color:#0F766E;display:block}@media(max-width:650px){h1{font-size:39px}.metrics{display:block}.metrics div{margin-bottom:20px}main{padding:24px 18px}}'''
body=f'''<main><small>ZEPHYLO / BIO-SCIENCE EDITORIAL EDITION</small><h1>Steering Protein Language Models</h1><p>One evidence-grounded narrative. Four offline research formats.</p><nav><a href="#slides">12-slide deck</a><a href="#poster">4K poster</a><a href="#research">Interactive web</a><a href="#video">Narrated video</a><a href="#verification">Verification</a></nav><div class="metrics"><div><b>12 / 12</b>slides with zero blockers</div><div><b>4 / 4</b>web viewport/state checks passed</div><div><b>25 px</b>poster footer gap</div></div><p>Source: supplied arXiv v2 manuscript, September 2025. The task's ICML label is not confirmed by the PDF. All properties are predictor-based; missing outcomes are explicitly unreported.</p><section id="slides"><h2>01 / Swiss-Editorial deck</h2><button id="prev">← Previous</button> <span id="count">1 / 12</span> <button id="next">Next →</button><div class="framebox"><iframe id="deck" title="Slide viewer"></iframe></div></section><section id="poster"><h2>02 / 4K A0 landscape poster</h2><small>4000 × 2830 pixels. A physical A0 vector PDF is also retained in the package.</small><img src="{posteruri}" alt="Research poster"></section><section id="research"><h2>03 / Interactive research explorer</h2><p>Switch review mode, filter benchmarks, explore target charts, and open paper figures.</p><iframe id="web" title="Interactive research website"></iframe></section><section id="video"><h2>04 / Narrated presentation</h2><video controls preload="metadata" src="{viduri}" poster="{uri('slides/png/slide_01.png')}"></video><p>4 minutes 18 seconds · 1920 × 1080 · 30 fps · Samantha at 182 words/minute</p><a download="presentation.srt" href="{uri('video/presentation.srt')}">Download subtitles</a><p><small>Subtitle sentence timing is proportional within measured slide narration; it is not forced word alignment.</small></p></section><section id="verification"><h2>Verified with Zephylo spatial</h2><p>Slides: 12 independent CLI observations, zero blockers. Poster: zero blockers, column bottom delta 0 px, footer gap 25 px. Web: 1440 × 1000 and 390 × 844, closed and open drawers, zero blockers across four observations.</p><p>Generation: ESM2 thermostability 82.20°C; ESM3 solubility 0.582. Hard optimization: ESM3 thermostability 86.43°C; ESM2 GFP brightness 3.907. Hard solubility exception: AdaLead 0.530 &gt; ESM3+ASPO 0.397.</p><small>Spatial checks verify geometry, not scientific validity or publication acceptance. All assets in this portal are embedded; no network requests are needed.</small></section></main>'''
script='const slides='+json.dumps(slidepayload)+';const web='+json.dumps(web)+''';let i=0;const frame=document.querySelector('#deck');function show(){frame.srcdoc=slides[i];document.querySelector('#count').textContent=(i+1)+' / 12'}document.querySelector('#prev').onclick=()=>{i=Math.max(0,i-1);show()};document.querySelector('#next').onclick=()=>{i=Math.min(11,i+1);show()};show();document.querySelector('#web').srcdoc=web;'''
(R/'showcase.html').write_text('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Zephylo · Steering PLMs</title><style>'+style+'</style></head><body>'+body+'<script>'+script.replace('</script','<\\/script')+'</script></body></html>')
outputs=['slides/index.html','slides/slides_sheet.png','poster/poster.html','poster/poster_4k.png','poster/poster_A0.pdf','web/index.html','video/presentation.mp4','video/presentation.srt','video/storyboard.json','video/video_sheet.png','showcase.html']
trace=dict(episode_id='icml2025_steering_plm_20261127',paper_id='arxiv_2509_07983v2',task_label='ICML 2025 — Steering Protein Language Models',source_pdf='../paper2x/eval/top_venue_5papers/pdfs/04_icml2025_steering_plm.pdf',pipeline='PyMuPDF → UnifiedNarrativeIR → Zephylo plan/pagination → bespoke offline realizations → official Zephylo spatial → measured narration/FFmpeg → visual QA',spatial_reports=reports,repairs=json.loads((R/'verification/poster_repairs.json').read_text()),poster_nucleus_prose_words=wordcount,video=json.loads((R/'video/encoding.json').read_text()),outputs=[dict(path=p,bytes=(R/p).stat().st_size,sha256=hashlib.sha256((R/p).read_bytes()).hexdigest()) for p in outputs],scientific_boundaries=['Conference acceptance unverified in PDF','Predictor-based outcomes; no generated-protein wet-lab validation established','Secondary structure/perplexity/success rate unreported','AdaLead wins hard-solubility fitness','GFP fitness/diversity trade-off'],quality_scores=None,trace_note='Extended evidence trace; no invented quiz/fidelity scores. Native EpisodeTrace requires externally supplied scores, so no unsupported native RSI ranking is claimed.',visual_review='Pending final artifact inspection')
(R/'episode_trace.json').write_text(json.dumps(trace,indent=2));print('FINAL',wordcount,poster,'video duration',trace['video']['duration'],'portal MB',(R/'showcase.html').stat().st_size/1e6)
