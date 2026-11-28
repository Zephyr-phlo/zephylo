"""Real local API, media and Chromium acceptance checks."""
import json
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from zephylo.web.server import make_server
from zephylo.web import registry

class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=make_server(port=0)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.base=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join()
    def get(self,path):
        with urlopen(self.base+path) as r: return r.read()
    def test_api_and_static(self):
        runs=json.loads(self.get('/api/runs'))
        self.assertTrue({'icml2025_steering_plm','cvpr2025_vggt'}<={r['id'] for r in runs})
        for rid in ('icml2025_steering_plm','cvpr2025_vggt'):
            n=json.loads(self.get('/api/runs/'+rid+'/nodes'))
            self.assertTrue(n['commitments']['content']);self.assertTrue(n['rst_normalized']['children'])
            self.assertEqual(len(n['deliverables']['slides']),12)
            for mode in ('poster','web','video','subtitles'):self.assertTrue(n['deliverables'][mode])
        self.assertGreaterEqual(len(json.loads(self.get('/api/rsi'))['episodes']),2)
        for p in ('/','/style.css','/app.js'):self.assertTrue(self.get(p))
        for p in ('/api/nope','/api/runs/none/nodes','/files/icml2025_steering_plm/run/../../pyproject.toml'):
            with self.assertRaises(HTTPError) as e:self.get(p)
            self.assertEqual(e.exception.code,404)
    def test_video_range(self):
        for rid in ('icml2025_steering_plm','cvpr2025_vggt'):
            n=json.loads(self.get('/api/runs/'+rid+'/nodes'));url=self.base+n['deliverables']['video']
            for spec,length in [('bytes=0-99',100),('bytes=-32',32)]:
                with urlopen(Request(url,headers={'Range':spec})) as r:
                    self.assertEqual(r.status,206);self.assertEqual(len(r.read()),length);self.assertIn('bytes ',r.headers['Content-Range'])
            with self.assertRaises(HTTPError) as e:urlopen(Request(url,headers={'Range':'bytes=999999999999-'}))
            self.assertEqual(e.exception.code,416)
    def test_upload_validation_and_discovery(self):
        with self.assertRaises(HTTPError) as e:urlopen(Request(self.base+'/api/runs/create',data=b'not pdf',method='POST'))
        self.assertEqual(e.exception.code,400)
        p=registry.ROOT/'runs'/'test_discovery';p.mkdir(exist_ok=True)
        try:self.assertIn('test_discovery',{r['id'] for r in json.loads(self.get('/api/runs'))})
        finally:p.rmdir()
    def test_pdf_starter_pipeline(self):
        import fitz
        import shutil
        doc=fitz.open();page=doc.new_page();page.insert_text((72,72),'A source grounded research paper. Measured results require review.')
        payload=doc.tobytes();doc.close()
        with urlopen(Request(self.base+'/api/runs/create',data=payload,headers={'Content-Type':'application/pdf'},method='POST')) as r:
            self.assertEqual(r.status,201);result=json.loads(r.read())
        try:
            n=json.loads(self.get('/api/runs/'+result['id']+'/nodes'))
            self.assertIn('Measured results',n['source']['paper']['content'])
            self.assertTrue(n['rst']['content']);self.assertTrue(n['deliverables']['web'])
            self.assertIn(b'Source preview',self.get(n['deliverables']['web']))
        finally:shutil.rmtree(registry.ROOT/'runs'/result['id'])

    def test_live_chromium_views(self):
        from playwright.sync_api import sync_playwright
        from tempfile import TemporaryDirectory
        previews = TemporaryDirectory()
        self.addCleanup(previews.cleanup)
        output = Path(previews.name)
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            page=browser.new_page(viewport={'width':1440,'height':1000},device_scale_factor=1)
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('console',lambda m:errors.append(m.text) if m.type=='error' else None)
            page.goto(self.base);page.locator('.composer').wait_for()
            page.screenshot(path=str(output/'studio_home.png'),full_page=True)
            def overflow():self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            overflow()
            page.locator('[data-run="icml2025_steering_plm"]').click()
            for node,name in [(2,'commitments'),(3,'rst'),(6,'deliverables')]:
                page.locator(f'[data-node="{node}"]').click();page.wait_for_timeout(350)
                overflow();page.screenshot(path=str(output/f'studio_node_{name}.png'),full_page=True)
            page.locator('[data-tab="poster"]').click();page.locator('#poster').wait_for();overflow()
            page.locator('[data-tab="web"]').click();page.wait_for_timeout(400)
            page.locator('[data-tab="video"]').click();page.wait_for_timeout(400)
            page.locator('[data-run="cvpr2025_vggt"]').click()
            for node in range(1,7):
                page.locator(f'[data-node="{node}"]').click();overflow()
            page.set_viewport_size({'width':390,'height':844});overflow()
            page.locator('[data-view="home"]').evaluate('(el)=>el.click()');overflow()
            self.assertEqual(errors,[])
            browser.close()
