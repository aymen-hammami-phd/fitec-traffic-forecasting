import unittest
from src.validation_influence import pool, influence, summarize, FREEZE_SHA


def group(n,h,w): return {'n':n,'hgb_mae_pp':h,'weekly_mae_pp':w,'gain_pp':w-h}


def fixture():
    return {'status':'descriptive_paired_validation_only','november_used':False,'freeze_sha256':FREEZE_SHA,
            'day':{'2026-09-02':group(3,1,2),'2026-10-01':group(1,3,1)},
            'arc':{'1':group(3,1,2),'2':group(1,3,1)},'n':4,'hgb_mae_pp':1.5,'weekly_mae_pp':1.75}


class InfluenceTests(unittest.TestCase):
    def test_weighted(self): self.assertEqual(pool([group(3,1,2),group(1,3,1)])['gain_pp'],.25)
    def test_deletion(self):
        r=influence({'a':group(3,1,2),'b':group(1,3,1)})
        self.assertEqual(r['min_remaining_gain_pp'],-2)
        self.assertEqual(r['max_remaining_gain_pp'],1)
    def test_month_week(self):
        r=summarize(fixture()); self.assertEqual(len(r['month_metrics']),2)
        self.assertEqual(r['iso_week_days'],{'2026-W36':1,'2026-W40':1})
    def test_test_forbidden(self):
        r=fixture(); r['november_used']=True
        with self.assertRaises(ValueError): summarize(r)
    def test_invalid_date(self):
        r=fixture(); r['day']['2026-11-01']=r['day'].pop('2026-10-01')
        with self.assertRaises(ValueError): summarize(r)
    def test_bad_parity(self):
        r=fixture(); r['n']=5
        with self.assertRaises(ValueError): summarize(r)
    def test_invalid_count(self):
        with self.assertRaises(ValueError): influence({'a':group(0,1,2),'b':group(1,1,2)})
    def test_invalid_gain(self):
        g=group(1,1,2); g['gain_pp']=5
        with self.assertRaises(ValueError): influence({'a':g,'b':group(1,1,2)})
