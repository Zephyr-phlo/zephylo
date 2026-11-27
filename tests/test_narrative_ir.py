import unittest
from pydantic import ValidationError
from helpers import sample
from zephylo.contracts.narrative import Mode, UnifiedNarrativeIR
from zephylo.narrative.rst_pruner import prune
from zephylo.narrative.commitment import CommitmentError, check_commitments

class NarrativeTests(unittest.TestCase):
    def test_roundtrip_and_tree(self):
        ir=sample()
        self.assertEqual(UnifiedNarrativeIR.model_validate_json(ir.model_dump_json()),ir)
        self.assertEqual(len(list(ir.root.walk())),5)

    def test_strict_contracts(self):
        data=sample().model_dump(mode="json")
        data['extra']=1
        with self.assertRaises(ValidationError): UnifiedNarrativeIR.model_validate_json(__import__('json').dumps(data))
        data.pop('extra');data['root']['priority']='99'
        with self.assertRaises(ValidationError): UnifiedNarrativeIR.model_validate_json(__import__('json').dumps(data))

    def test_bad_tree_variants(self):
        for field,value in [('id','finding'),('source_ids',['unknown']),('relation','root')]:
            data=sample().model_dump(mode="json");data['root']['children'][0][field]=value
            with self.subTest(field=field),self.assertRaises(ValidationError):
                UnifiedNarrativeIR.model_validate_json(__import__('json').dumps(data))
        data=sample().model_dump(mode="json");data['root']['role']='satellite'
        with self.assertRaises(ValidationError): UnifiedNarrativeIR.model_validate_json(__import__('json').dumps(data))

    def test_multimodal_budgets(self):
        ir=sample()
        sizes=[]
        for mode,budget in [(Mode.SLIDE,75),(Mode.POSTER,110),(Mode.WEB,500),(Mode.VIDEO,95)]:
            plan=prune(ir,mode,budget)
            self.assertLessEqual(plan.used_words,budget)
            self.assertTrue({'finding','detail2'} <= {n.id for n in plan.nodes})
            self.assertTrue(all(not n.children for n in plan.nodes))
            sizes.append(len(plan.nodes))
        self.assertLess(sizes[0],sizes[2])

    def test_impossible_commitment(self):
        with self.assertRaises(CommitmentError): prune(sample(),Mode.SLIDE,1)
        with self.assertRaises(CommitmentError): check_commitments([],sample().commitments)

    def test_forbidden_content(self):
        ir=sample();ir.commitments.must_avoid=['Study design']
        plan=prune(ir,Mode.WEB)
        self.assertNotIn('detail0',{n.id for n in plan.nodes})
        ir.commitments.must_avoid=['Confidence intervals']
        with self.assertRaises(CommitmentError): prune(ir,Mode.WEB)

    def test_ancestor_closure(self):
        ir=sample();parent=ir.root.children[0];child=ir.root.children.pop()
        parent.children.append(child);ir.commitments.must_include.append(child.id)
        plan=prune(ir,Mode.WEB)
        self.assertTrue({parent.id,child.id} <= {n.id for n in plan.nodes})

    def test_feedback_pruning(self):
        ir=sample();ir.commitments.must_include=['finding']
        baseline=prune(ir,Mode.SLIDE,75)
        adapted=prune(ir,Mode.SLIDE,75,{'background':1.0})
        self.assertNotEqual([n.id for n in baseline.nodes],[n.id for n in adapted.nodes])

    def test_forbidden_fixed_attribution(self):
        ir=sample();ir.commitments.must_avoid=['synthetic fixture']
        with self.assertRaises(CommitmentError): prune(ir,Mode.WEB)
