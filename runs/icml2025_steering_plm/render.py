from pathlib import Path
from playwright.sync_api import sync_playwright
from PIL import Image,ImageOps,ImageDraw
R=Path(__file__).parent
with sync_playwright() as p:
 b=p.chromium.launch()
 for i in range(1,13):
  pg=b.new_page(viewport={'width':1280,'height':720});pg.goto((R/f'slides/slide_{i:02}.html').as_uri());pg.screenshot(path=str(R/f'slides/png/slide_{i:02}.png'));pg.close()
 pg=b.new_page(viewport={'width':2000,'height':1415},device_scale_factor=2);pg.goto((R/'poster/poster.html').as_uri());pg.screenshot(path=str(R/'poster/poster_4k.png'));pg.pdf(path=str(R/'poster/poster_A0.pdf'),width='1189mm',height='841mm',print_background=True,scale=1,margin={'top':'0','bottom':'0','left':'0','right':'0'});pg.close()
 pg=b.new_page(viewport={'width':1440,'height':1000});pg.goto((R/'web/index.html').as_uri());pg.screenshot(path=str(R/'web/web_desktop_top.png'));pg.locator('#generation').scroll_into_view_if_needed();pg.screenshot(path=str(R/'web/web_desktop_mid.png'))
 # Explicit interaction checks in addition to official spatial's drawer observations.
 pg.locator('#audit').click();assert pg.locator('details[open]').count()==5
 pg.locator('[data-prop=sol]').click();assert '0.582' in pg.locator('#chart').inner_text()
 pg.locator('#filter').fill('ESM3');assert pg.locator('#generation tbody tr:visible').count()==3
 pg.locator('figure img').first.click();assert pg.locator('dialog').evaluate('(e)=>e.open');pg.locator('#closeDialog').click()
 pg.close()
 pg=b.new_page(viewport={'width':390,'height':844});pg.goto((R/'web/index.html').as_uri());pg.screenshot(path=str(R/'web/web_mobile_top.png'));pg.close();b.close()
canvas=Image.new('RGB',(1536,4*312),'#F7FAF9');d=ImageDraw.Draw(canvas)
for i in range(12):
 im=Image.open(R/f'slides/png/slide_{i+1:02}.png').resize((496,279));x=(i%3)*512+8;y=(i//3)*312+8;canvas.paste(im,(x,y));d.text((x,y+283),f'{i+1:02} / 12',fill='#111827')
canvas.save(R/'slides/slides_sheet.png')
