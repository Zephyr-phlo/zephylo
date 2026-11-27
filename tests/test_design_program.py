import unittest
from pydantic import ValidationError
from helpers import sample
from zephylo.contracts.design import Palette
from zephylo.contracts.narrative import Mode
from zephylo.narrative.rst_pruner import prune
from zephylo.design.program_planner import plan_design,check_compatibility

class DesignTests(unittest.TestCase):
    def test_dimensions_and_family(self):
        for mode,size in [(Mode.SLIDE,(1280,720)),(Mode.POSTER,(2000,1415)),(Mode.WEB,(1440,None))]:
            p=plan_design(prune(sample(),mode))
            self.assertEqual((p.width,p.height),size)
            self.assertEqual(p.family.name,'Swiss Editorial')

    def test_palette_orthogonality_and_variables(self):
        plan=prune(sample(),Mode.SLIDE)
        first=plan_design(plan);second=plan_design(plan,Palette(accent='#aa2233'))
        self.assertEqual(first.family,second.family);self.assertEqual(first.density,second.density)
        self.assertIn('--accent:#aa2233',second.palette.css_variables())
        self.assertEqual(second.palette.css_variables().count('--'),5)
        with self.assertRaises(ValidationError): Palette(ink='red; background:url(http://bad)')

    def test_density_and_compatibility(self):
        plan=prune(sample(),Mode.WEB);program=plan_design(plan)
        program.density.max_words=1
        with self.assertRaises(ValueError): check_compatibility(plan,program)
        with self.assertRaises(ValueError): check_compatibility(plan,plan_design(prune(sample(),Mode.SLIDE)))
        program=plan_design(plan);program.width=100
        with self.assertRaises(ValueError): check_compatibility(plan,program)

    def test_feedback_lowers_density(self):
        plan=prune(sample(),Mode.WEB)
        self.assertLess(plan_design(plan,failure_priors={'render':0.2}).density.max_words,plan_design(plan).density.max_words)
