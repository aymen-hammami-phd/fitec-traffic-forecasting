import unittest
from src.validation_diagnostics import summarize

class ValidationDiagnosticsTests(unittest.TestCase):
    def test_paired_groups(self):
        r=summarize([('a','d1',1,3),('a','d2',3,1),('b','d1',1,2)])
        self.assertEqual(r['arc']['a']['n'],2)
        self.assertEqual(r['arc']['a']['gain_pp'],0)
        self.assertEqual(r['arc_summary']['hgb_better'],1)
        self.assertEqual(r['day_summary']['weekly_better'],1)
    def test_equal_weight_differs_from_pooled(self):
        r=summarize([('a','d',1,2)]*3+[('b','d',4,1)])
        self.assertEqual(r['arc_summary']['equal_group_mean_gain_pp'],-1)
        self.assertEqual(r['day']['d']['gain_pp'],0)
    def test_empty(self):
        with self.assertRaises(ValueError): summarize([])
    def test_nonfinite(self):
        with self.assertRaises(ValueError): summarize([('a','d',float('nan'),1)])
    def test_negative(self):
        with self.assertRaises(ValueError): summarize([('a','d',-1,1)])
