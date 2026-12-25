import json
import tempfile
import unittest
from pathlib import Path
import fitz
from zephylo.narrative.pdf_extractor import extract_source_pack
from zephylo.pipeline.runner import run_paper_pipeline
from zephylo.pipeline.llm_client import LLMClient

ROOT=Path(__file__).resolve().parents[1]
REAL=ROOT.parent/'paper2x/eval/top_venue_5papers/pdfs/04_icml2025_steering_plm.pdf'

class PipelineE2ETests(unittest.TestCase):
    def fixture(self,path):
        doc=fitz.open();page=doc.new_page()
        page.insert_text((60,65),'Grounded Biology Study',fontsize=24)
        page.insert_text((60,95),'A. Scientist',fontsize=12)
        page.insert_text((60,140),'Abstract',fontsize=14)
        page.insert_textbox(fitz.Rect(60,170,530,420),'Our method improves protein accuracy by 12% against the baseline. The mechanism uses activation steering. Ablation increases cost. Limitations include synthetic data only.',fontsize=14)
        page.insert_text((60,500),'References',fontsize=16)
        page.insert_text((60,530),'Excluded bibliography.')
        doc.save(path);doc.close()

    def test_real_pdf_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            pack=extract_source_pack(REAL,Path(temp))
            self.assertIn('Steering Protein',pack.title)
            self.assertGreater(len(pack.sources),3)
            meta=json.loads((Path(temp)/'narrative/metadata.json').read_text())
            self.assertTrue(meta['figures'])
            for f in meta['figures']:
                pix=fitz.Pixmap(str(Path(temp)/f['path']))
                self.assertEqual((pix.width,pix.height),(f['width'],f['height']))
                self.assertAlmostEqual(f['aspect_ratio'],pix.width/pix.height)
            self.assertNotIn('\nReferences\n',(Path(temp)/'narrative/paper_full.md').read_text())

    def test_all_modalities_offline(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);pdf=root/'source.pdf';self.fixture(pdf)
            progress=[]
            result=run_paper_pipeline(pdf,root/'run',offline=True,rsi_store_dir=root/'rsi',progress_cb=progress.append)
            self.assertEqual(set(result['outputs']),{'slide','poster','web','video'})
            self.assertEqual(result['status'],'complete')
            self.assertEqual(len(result['episodes']),4)
            for p in result['outputs'].values(): self.assertGreater(Path(p).stat().st_size,100)
            self.assertTrue((root/'run/video/presentation.srt').read_text())
            self.assertEqual(json.loads((root/'run/spatial_metrics.json').read_text())['blockers'],0)
            self.assertEqual(len(list((root/'rsi/traces').glob('*.json'))),4)
            image=fitz.Pixmap(str(root/'run/poster/poster_4k.png'));self.assertEqual(image.width,4000)
            pdfdoc=fitz.open(root/'run/poster/poster_A0.pdf');self.assertAlmostEqual(pdfdoc[0].rect.width/72*25.4,1189,delta=1);pdfdoc.close()
            self.assertEqual(progress[-1]['status'],'complete')
            self.assertNotIn('Excluded bibliography',(root/'run/narrative/paper_full.md').read_text())

    def test_results_focus_without_slide_outline(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as temp, patch.dict(
            "os.environ", {"ZEPHYLO_POSTER_TEMPLATE": "results_focus"}
        ):
            root = Path(temp)
            self.fixture(root / "source.pdf")
            run = root / "run"
            run_paper_pipeline(
                root / "source.pdf", run, modalities=("poster",),
                offline=True, rsi_store_dir=root / "rsi",
            )
            self.assertFalse((run / "narrative/deck_outline.json").exists())
            html = (run / "poster/poster.html").read_text(encoding="utf-8")
            self.assertIn('data-template="results_focus"', html)

    def test_missing_pdf_failure_status(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(Exception):run_paper_pipeline(Path(temp)/'missing.pdf',temp,offline=True)
            self.assertEqual(json.loads((Path(temp)/'status.json').read_text())['status'],'failed')

    def test_offline_client_never_transports(self):
        from unittest.mock import patch
        with patch('zephylo.pipeline.llm_client.urlopen',side_effect=AssertionError('network')):
            self.assertEqual(LLMClient(offline=True).complete_json('ignored',lambda:{'grounded':True}),{'grounded':True})

    def test_studio_upload_completes_four_modalities(self):
        import threading
        import time
        import shutil
        from urllib.request import Request, urlopen
        from zephylo.web.server import make_server
        from zephylo.web import registry
        server=make_server(port=0);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        base=f'http://127.0.0.1:{server.server_port}'
        run_dir=None
        try:
            with tempfile.TemporaryDirectory() as temp:
                pdf=Path(temp)/'upload.pdf';self.fixture(pdf)
                with urlopen(Request(base+'/api/runs/create',data=pdf.read_bytes(),headers={'X-Modality':'all','X-Palette':'bio-teal','X-Brain-Mode':'offline'},method='POST')) as response:
                    result=json.load(response)
                self.assertEqual(result['status'],'queued')
                run_dir=registry.ROOT/'runs'/result['id']
                deadline=time.monotonic()+90
                while time.monotonic()<deadline:
                    with urlopen(base+'/api/runs/'+result['id']+'/nodes') as response: nodes=json.load(response)
                    if nodes['status']['status'] not in ('queued','running'): break
                    time.sleep(.2)
                self.assertEqual(nodes['status']['status'],'complete',nodes['status'])
                for key in ('slides','poster','web','video','subtitles'):self.assertTrue(nodes['deliverables'][key],key)
                traces=json.loads((run_dir/'episode_trace.json').read_text());self.assertEqual(len(traces),4)
                # Remove only the traces produced by this test upload.
                for trace in traces:(registry.ROOT/'data/rsi/traces'/f"{trace['episode_id']}.json").unlink()
        finally:
            server.shutdown();server.server_close();thread.join()
            if run_dir:shutil.rmtree(run_dir,ignore_errors=True)
