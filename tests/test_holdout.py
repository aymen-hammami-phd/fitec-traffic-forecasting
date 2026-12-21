import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
from src import holdout as h
from src.acquire_pilot import FIELDS, iso
from src.baselines import HOUR, WEEK, available_at
from src.select_arcs import sha256_file

class Constant:
    def predict(self,X): return np.full(len(X),10.)

class HoldoutTests(unittest.TestCase):
    def test_freeze_is_exact(self):
        path=h.ROOT/'evidence/november_freeze_v1.json'
        self.assertEqual(h.verify_freeze(path,sha256_file(path)),h.freeze())
    def test_wrong_digest(self):
        with self.assertRaises(ValueError): h.verify_freeze(h.ROOT/'evidence/november_freeze_v1.json','0'*64)
    def test_plan_bounds(self):
        p=h.freeze()['plan'];self.assertEqual(p['expected_arc_hours'],30240)
        self.assertEqual(p['start_utc'],'2026-10-31T23:00:00Z');self.assertEqual(p['end_utc_exclusive'],'2026-11-30T23:00:00Z')
    def test_causal_features(self):
        t=h.VAL_END+3*24*HOUR
        late=t-HOUR; last=t-72*HOUR; weekly=t-WEEK
        self.assertGreater(available_at(late),t-HOUR)
        rows=list(h.examples({weekly:5.,last:7.,late:99.,t:10.},t,t+HOUR))
        self.assertEqual(rows[0][1][:2],(7.,5.))
    def test_metrics_same_support(self):
        t=h.VAL_END; history={'1':{t-WEEK:4.,t-72*HOUR:8.}}; test={'1':{t:12.,t+HOUR:90.}}
        r=h.evaluate_holdout(history,test,Constant()); self.assertEqual(r['expected_arc_hours'],720)
        self.assertEqual(r['valid_labels'],2);self.assertEqual(r['common_support_n'],1)
        self.assertEqual([r['metrics'][m]['mae_pp'] for m in h.MODELS],[4.,8.,2.]);self.assertTrue(r['strict_mae_improvement_over_both_baselines'])
    def test_empty_common_support(self):
        r=h.evaluate_holdout({'1':{}},{'1':{h.VAL_END:5.}},Constant());self.assertIsNone(r['metrics']['weekly_168h']['mae_pp']);self.assertFalse(r['strict_mae_improvement_over_both_baselines'])
    def test_reject_outside_split(self):
        with self.assertRaises(ValueError): h.evaluate_holdout({'1':{h.VAL_END:1.}},{'1':{}},Constant())
        with self.assertRaises(ValueError): h.evaluate_holdout({'1':{}},{'1':{h.TEST_END:1.}},Constant())
    def test_audit_duplicate_and_missing(self):
        f=h.freeze(); p=f['plan']; a=f['arcs'][0];t=h.VAL_END
        with TemporaryDirectory() as tmp:
            d=Path(tmp)
            with (d/p['csv']).open('w',newline='') as fp:
                w=csv.writer(fp,delimiter=';');w.writerow(FIELDS)
                w.writerows([[a,iso(t),'3','5','Fluide','Ouvert'],[a,iso(t),'3','5','Fluide','Ouvert'],[a,iso(t+HOUR),'','6','Fluide','Ouvert']])
            (d/p['count']).write_text(json.dumps({'total_count':3}))
            m={'freeze_sha256':'test-only','license':'ODbL','plan':p,'files':{name:{'http':200,'url':url,'sha256':sha256_file(d/name),'bytes':(d/name).stat().st_size} for name,url in ((p['csv'],p['export_url']),(p['count'],p['count_url']))}}
            (d/'manifest.json').write_text(json.dumps(m));v,r=h.audit_test(d,f,'test-only')
            self.assertEqual(r['duplicate_extra_rows'],1);self.assertEqual(r['usable_labels'],1);self.assertEqual(v[a],{t+HOUR:6.});self.assertEqual(len(r['absent_arcs']),41)
            with self.assertRaises(ValueError):h.audit_test(d,f,'bad')
            (d/p['count']).write_text('{"total_count":2}')
            with self.assertRaises(ValueError):h.audit_test(d,f,'test-only')

if __name__=='__main__': unittest.main()
