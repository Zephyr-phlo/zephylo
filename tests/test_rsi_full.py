import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request,urlopen
from unittest.mock import patch
from zephylo.contracts.telemetry import SpatialReport, EpisodeTrace
from zephylo.contracts.narrative import Mode
from zephylo.rsi.quiz_judge import build_paper_quiz,evaluate_deliverable
from zephylo.rsi.gepa_evolver import ZephyloRSI,dominates
from zephylo.web.server import make_server
from zephylo.web import registry

class RSIFullTests(unittest.TestCase):
    def test_quiz_credit_and_attribution(self):
        text='Our abstract thesis improves accuracy by 12% against baseline. Method uses steering. Ablation increases cost. Limitations apply to synthetic data.'
        quiz=build_paper_quiz(text);self.assertEqual(len(quiz),5)
        report=SpatialReport(mode=Mode.WEB)
        good=evaluate_deliverable(text,quiz,report,0)
        bad=evaluate_deliverable('Invented accuracy 99%',quiz,{'blockers':2},5)
        self.assertGreater(good.quiz_retention,bad.quiz_retention)
        self.assertGreater(good.scientific_rigor,bad.scientific_rigor)
        self.assertGreater(good.efficiency_score,bad.efficiency_score)
        self.assertEqual(set(bad.stage_gradients),{'extract','plan','render'})
        self.assertTrue(all(bad.stage_gradients.values()))
        self.assertEqual(good.spatial_clean_rate,1)

    def test_evolution_persistence_and_runtime_feedback(self):
        from zephylo.pipeline.runner import run_paper_pipeline
        import fitz
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);engine=ZephyloRSI(root/'rsi')
            # Isolate test from production runs; the inputs below are real renderer replays.
            doc=fitz.open();p=doc.new_page();p.insert_text((60,60),'A grounded protein model improves accuracy. Limitations apply.',fontsize=14);doc.save(root/'source.pdf');doc.close()
            run_paper_pipeline(root/'source.pdf',root/'runs/paper',modalities=('web',),offline=True,rsi_store_dir=root/'rsi')
            run={'id':'paper','title':'protein study','roots':{'run':root/'runs/paper'}}
            with patch.object(registry,'runs',return_value={'paper':run}):
                record=engine.evolve_once()
                self.assertGreater(record.traces_analyzed,0)
                self.assertEqual(len(record.proposed_mutations),4)
                self.assertTrue((root/'rsi/pareto_archive.json').is_file())
                self.assertEqual(len(json.loads((root/'rsi/evolution_history.json').read_text())),1)
                policy=engine.resolve_policy('ai4science_bio')
                result=run_paper_pipeline(root/'source.pdf',root/'rerun',modalities=('web',),offline=True,rsi_store_dir=root/'rsi')
                self.assertEqual(result['policy_id'],policy.policy_id)
                active=json.loads((root/'rerun/active_policy.json').read_text())
                self.assertEqual(active['layer1_pruning_rules'],policy.layer1_pruning_rules)
                saved_plan=json.loads((root/'rerun/narrative/web_plan.json').read_text())
                self.assertEqual(saved_plan['word_budget'],min(2400,policy.layer1_pruning_rules['word_budgets']['web']))
                design=json.loads((root/'rerun/design/web_program.json').read_text())
                self.assertEqual(design['palette']['accent'],'#0F766E')

    def test_pareto_dominance_four_objectives(self):
        a=dict(scientific_rigor=1.,quiz_retention=.9,spatial_clean_rate=1.,efficiency_score=.8)
        b=a|{'quiz_retention':.8}
        self.assertTrue(dominates(a,b));self.assertFalse(dominates(b,a));self.assertFalse(dominates(a,a))

    def test_live_evolve_and_dashboard_screenshot(self):
        from playwright.sync_api import sync_playwright
        server=make_server(port=0);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        base=f'http://127.0.0.1:{server.server_port}'
        try:
            with urlopen(Request(base+'/api/rsi/evolve',data=b'',method='POST'),timeout=120) as response:
                record=json.load(response)
            self.assertGreaterEqual(record['traces_analyzed'],2)
            with sync_playwright() as p:
                browser=p.chromium.launch();page=browser.new_page(viewport={'width':1440,'height':1000})
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('console',lambda m:errors.append(m.text) if m.type=='error' else None)
                page.goto(base);page.locator('[data-view="rsi"]').click();page.locator('#evolve').wait_for()
                self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                output=registry.ROOT/'verification/studio_previews';output.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(output/'studio_rsi.png'),full_page=True)
                # Exercise the actual button and refresh, not only HTTP transport.
                previous=record['generation'];page.locator('#evolve').click()
                page.wait_for_function("g=>[...document.querySelectorAll('.rsi-kpis article')].at(-1)?.textContent.includes(String(g+1))",arg=previous,timeout=120000)
                page.set_viewport_size({'width':390,'height':844})
                self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
                self.assertEqual(errors,[]);browser.close()
        finally:server.shutdown();server.server_close();thread.join()
