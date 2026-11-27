import tempfile
import unittest
from pydantic import ValidationError
from zephylo.contracts.narrative import Mode
from zephylo.contracts.telemetry import EpisodeTrace
from zephylo.rsi.trace_store import TraceStore
from zephylo.rsi.pareto_evolver import ParetoArchive,attribute_failure,summarize

def episode(id='a',**kwargs):
    return EpisodeTrace(episode_id=id,paper_id='paper-'+id,mode=Mode.SLIDE,**{'spatial_blockers':0,'quiz_score':0.9,'fidelity':0.9,'cost':10.,**kwargs})

class RSITests(unittest.TestCase):
    def test_persistence_and_immutability(self):
        with tempfile.TemporaryDirectory() as directory:
            store=TraceStore(directory);trace=episode();store.append(trace)
            self.assertEqual(store.read_all(),[trace])
            with self.assertRaises(FileExistsError): store.append(trace)
            self.assertEqual(store.read_all(),[trace])

    def test_attribution(self):
        self.assertEqual(attribute_failure(spatial_blockers=2,quiz_score=.9),'render')
        self.assertEqual(attribute_failure(spatial_blockers=0,quiz_score=.3),'plan')
        self.assertEqual(attribute_failure(spatial_blockers=2,quiz_score=.3,extraction_error=True),'extract')
        self.assertIsNone(attribute_failure(spatial_blockers=0,quiz_score=1.))
        with self.assertRaises(ValidationError): episode(failure_stage='render')

    def test_pareto_frontier(self):
        archive=ParetoArchive()
        self.assertTrue(archive.add(episode('a')))
        self.assertFalse(archive.add(episode('b',spatial_blockers=1,cost=20.)))
        self.assertTrue(archive.add(episode('c',cost=5.,quiz_score=.8)))
        self.assertEqual(len(archive.frontier),2)
        self.assertTrue(archive.add(episode('d',cost=4.,quiz_score=1.,fidelity=1.)))
        self.assertEqual([e.episode_id for e in archive.frontier],['d'])

    def test_cross_paper_feedback(self):
        result=summarize([episode('a',failure_stage='render',evidence=['overlap']),episode('b',failure_stage='plan',failure_relation='background',evidence=['quiz missed result'])])
        self.assertEqual(result['papers'],2);self.assertEqual(result['design_priors']['render'],.5)
        self.assertEqual(result['pruning_priors']['background'],.5)

    def test_invalid_paths_and_scores(self):
        with self.assertRaises(ValidationError): episode('../escape')
        with self.assertRaises(ValidationError): episode(quiz_score=1.1)

    def test_feedback_is_consumed_by_cli(self):
        import io
        import json
        from pathlib import Path
        from contextlib import redirect_stdout
        from zephylo.cli import main
        with tempfile.TemporaryDirectory() as directory:
            traces=Path(directory)/'traces'
            TraceStore(traces).append(episode(failure_stage='render',evidence=['overlap']))
            source=Path(__file__).resolve().parents[1]/'examples/imaging_study.json'
            output=Path(directory)/'plan.json'
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(['plan',str(source),'--mode','slide','--traces',str(traces),'-o',str(output)]),0)
            result=json.loads(output.read_text())
            self.assertLess(result['design']['density']['max_words'],170)
            self.assertLessEqual(result['narrative']['used_words'],result['design']['density']['max_words'])
