import tempfile
import unittest
from pathlib import Path
from playwright.sync_api import sync_playwright
from helpers import sample
from zephylo.contracts.narrative import Mode
from zephylo.narrative.rst_pruner import prune
from zephylo.design.program_planner import plan_design
from zephylo.renderers import slide_html,poster_html,web_html
from zephylo.spatial.engine import SpatialEngine
from zephylo.spatial.repair_loop import AtomicEdit,RepairController

BROKEN = '<!doctype html><style>body{margin:0;width:1280px;height:720px;background:white;color:black}.a{position:absolute;left:20px;top:20px;width:400px;height:100px}.b{position:absolute;left:200px;top:40px;width:400px;height:100px}.c{position:absolute;left:1250px;top:400px;width:200px;height:100px}</style><section class="a">First</section><section class="b">Second</section><section class="c">Overflow</section>'

class SpatialTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'index.html';self.engine=SpatialEngine()
    def tearDown(self): self.temp.cleanup()
    def write(self,text): self.path.write_text(text);return self.path

    def test_clean_canvases(self):
        for mode,renderer in [(Mode.SLIDE,slide_html),(Mode.POSTER,poster_html),(Mode.WEB,web_html)]:
            plan=prune(sample(),mode);self.write(renderer.render(plan,plan_design(plan)))
            report=self.engine.check(self.path,mode)
            self.assertEqual(report.blockers,0,report.as_dict())
            if mode==Mode.POSTER:
                self.assertLessEqual(next(v for k,v in report.measurements.items() if 'bottom_delta' in k),40)
                self.assertGreaterEqual(next(v for k,v in report.measurements.items() if 'footer_gap' in k),16)
            if mode==Mode.WEB: self.assertEqual(report.observations,4)

    def test_broken_overlap_overflow(self):
        report=self.engine.check(self.write(BROKEN),Mode.SLIDE)
        self.assertGreater(report.blockers,0)
        self.assertTrue({'overlap','overflow'} <= {v.kind for v in report.violations})

    def test_fix_and_rollback(self):
        self.write(BROKEN);controller=RepairController(self.path,Mode.SLIDE)
        fixing=controller.step(AtomicEdit(old='left:200px;top:40px',new='left:600px;top:40px',description='Separate blocks'))
        self.assertTrue(fixing.accepted);self.assertLess(fixing.delta_viol,0)
        saved=self.path.read_bytes()
        regression=controller.step(AtomicEdit(old='left:600px;top:40px',new='left:200px;top:40px',description='Regress overlap'))
        self.assertFalse(regression.accepted);self.assertTrue(regression.rolled_back)
        self.assertEqual(self.path.read_bytes(),saved)
        self.assertFalse(controller.submission_gate())
        controller.step(AtomicEdit(old='left:1250px',new='left:20px',description='Move within canvas'))
        self.assertTrue(controller.submission_gate())

    def test_single_edit_enforced(self):
        with self.assertRaises(ValueError): AtomicEdit(old='x',new='y',description='bad').apply('xx')

    def test_poster_balance_and_footer_failure(self):
        plan=prune(sample(),Mode.POSTER);html=poster_html.render(plan,plan_design(plan))
        html=html.replace('</style>','.column:first-child{padding-bottom:100px}</style>')
        report=self.engine.check(self.write(html),Mode.POSTER)
        self.assertIn('column_balance',{v.kind for v in report.violations})

    def test_seven_slide_classes(self):
        html='<style>body{margin:0;width:1280px;height:720px;background:white;color:black}.clip{height:10px;overflow:hidden}.tiny{font-size:8px}.low{color:#eee}</style><div class="clip"><p>Clipped text</p></div><p class="tiny">Tiny</p><p class="low">Low contrast</p><img src="missing.png">'
        report=self.engine.check(self.write(html),Mode.SLIDE)
        self.assertTrue({'clipping','font','contrast','asset'} <= {v.kind for v in report.violations},report.as_dict())
        self.write(html.replace('width:1280px','width:1200px'))
        self.assertIn('canvas',{v.kind for v in self.engine.check(self.path,Mode.SLIDE).violations})

    def test_web_toggle_real_browser(self):
        plan=prune(sample(),Mode.WEB);self.write(web_html.render(plan,plan_design(plan)))
        with sync_playwright() as p:
            browser=p.chromium.launch();page=browser.new_page(viewport={'width':390,'height':844})
            page.goto(self.path.as_uri());self.assertEqual(page.locator('details[open]').count(),0)
            page.locator('#audit').click();self.assertEqual(page.locator('details[open]').count(),4)
            self.assertEqual(page.locator('#audit').inner_text(),'Reviewer Audit')
            page.locator('#audit').click();self.assertEqual(page.locator('details[open]').count(),0)
            browser.close()

    def test_observer_exception_restores_bytes(self):
        self.write(BROKEN);controller=RepairController(self.path,Mode.SLIDE)
        saved=self.path.read_bytes()
        from unittest.mock import patch
        with patch.object(controller.engine,'check',side_effect=RuntimeError('observer failed')):
            with self.assertRaises(RuntimeError):
                controller.step(AtomicEdit(old='left:1250px',new='left:20px',description='repair'))
        self.assertEqual(self.path.read_bytes(),saved)

    def test_web_mobile_overflow(self):
        self.write('<style>body{margin:0}section{width:800px;height:100px}</style><section>Wide block</section>')
        report=self.engine.check(self.path,Mode.WEB)
        self.assertTrue(any(v.kind=='overflow' and v.viewport.startswith('390') for v in report.violations))
        self.assertFalse(any(v.kind=='overflow' and v.viewport.startswith('1440') for v in report.violations))

    def test_stale_observation_rejected(self):
        self.write(BROKEN);controller=RepairController(self.path,Mode.SLIDE)
        self.path.write_text(BROKEN+'<p>External modification</p>')
        with self.assertRaises(ValueError):
            controller.step(AtomicEdit(old='left:1250px',new='left:20px',description='stale'))
