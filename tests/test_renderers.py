import re
import unittest
import xml.etree.ElementTree as ET
from helpers import sample
from zephylo.contracts.narrative import Mode
from zephylo.narrative.rst_pruner import prune
from zephylo.design.program_planner import plan_design
from zephylo.renderers import slide_html,poster_html,web_html
from zephylo.renderers.video_synth import timestamp,synthesize

class RendererTests(unittest.TestCase):
    def test_html_svg_offline(self):
        for mode,renderer in [(Mode.SLIDE,slide_html),(Mode.POSTER,poster_html),(Mode.WEB,web_html)]:
            plan=prune(sample(),mode);html=renderer.render(plan,plan_design(plan))
            self.assertTrue(html.startswith('<!doctype html>'))
            self.assertNotRegex(html,r'(?:src|href)=[\'"]https?://')
            self.assertIn('--accent:',html)
            self.assertIn('var(--paper)',html)
            self.assertIn('Confidence intervals crossed zero',html)
            for svg in re.findall(r'<svg.*?</svg>',html,re.S): ET.fromstring(svg)
            self.assertIn('data-canvas="'+mode.value+'"',html)

    def test_progressive_disclosure(self):
        plan=prune(sample(),Mode.WEB);html=web_html.render(plan,plan_design(plan))
        self.assertEqual(html.count('<details'),4)
        self.assertEqual(html.count('<summary>'),4)
        self.assertIn('Executive Read',html);self.assertIn('Reviewer Audit',html)
        self.assertIn('aria-pressed="false"',html)

    def test_escaping(self):
        ir=sample();ir.root.text='<script>alert("x")</script>'
        plan=prune(ir,Mode.SLIDE);html=slide_html.render(plan,plan_design(plan))
        self.assertNotIn('<script>',html);self.assertIn('&lt;script&gt;',html)

    def test_video_time_and_validation(self):
        self.assertEqual(timestamp(3661.234),'01:01:01,234')
        with self.assertRaises(ValueError): synthesize(prune(sample(),Mode.SLIDE),'unused.mp4')

    def test_video_orchestration(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch, MagicMock
        plan=prune(sample(),Mode.VIDEO,50)
        browser=MagicMock();page=browser.new_page.return_value
        def capture(**kwargs): Path(kwargs['path']).write_bytes(b'frame')
        page.screenshot.side_effect=capture
        context=MagicMock();context.__enter__.return_value.chromium.launch.return_value=browser
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/'movie.mp4'
            def run(command,**kwargs):
                if command[0]=='say': Path(command[command.index('-o')+1]).write_bytes(b'audio')
                if command[0]=='ffmpeg': Path(command[-1]).write_bytes(b'encoded')
            with patch('zephylo.renderers.video_synth.shutil.which',side_effect=lambda c:'/bin/'+c),patch('zephylo.renderers.video_synth.subprocess.run',side_effect=run) as runner,patch('zephylo.renderers.video_synth.subprocess.check_output',return_value=json.dumps({'format':{'duration':'2.500'}}).encode()),patch('zephylo.renderers.video_synth.sync_playwright',return_value=context),patch('zephylo.renderers.video_synth._active_tts_engine',return_value='say'),patch('zephylo.renderers.video_synth._detect_english_voice',return_value='Samantha'):
                # Frame geometry is still checked in real Chromium by SpatialEngine.
                result=synthesize(plan,output)
            self.assertEqual(result,output.resolve())
            self.assertEqual(output.read_bytes(),b'encoded')
            srt=output.with_suffix('.srt').read_text()
            self.assertIn('00:00:00,000 --> 00:00:02,500',srt)
            self.assertIn('00:00:02,500 --> 00:00:05,000',srt)
            self.assertIn('-f',runner.call_args_list[-1].args[0])

    def test_cli_plan_build_and_summary(self):
        import io
        import json
        import tempfile
        from pathlib import Path
        from contextlib import redirect_stdout,redirect_stderr
        from zephylo.cli import main
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory);source=Path(__file__).resolve().parents[1]/'examples/imaging_study.json'
            with redirect_stdout(io.StringIO()),redirect_stderr(io.StringIO()):
                self.assertEqual(main(['plan',str(source),'--mode','slide','-o',str(out/'plan.json')]),0)
                self.assertEqual(main(['build',str(source),'--mode','poster','-o',str(out/'poster.html')]),0)
                self.assertEqual(main(['spatial','--mode','poster',str(out/'poster.html')]),0)
                self.assertEqual(main(['rsi-summary',str(out)]),2)  # non-episode JSON fails closed
                self.assertEqual(main(['build',str(source),'--mode','slide','--budget','1','-o',str(out/'bad.html')]),2)
            self.assertIn('design',json.loads((out/'plan.json').read_text()))
