import csv
import json
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import numpy as np
from src.acquire_pilot import iso
from src.select_arcs import START, END, rank_arcs, sha256_file
from src.baselines import HOUR, WEEK, VAL_END, available_at, hourly
from src.verify_lineage import verify_lineage
from src.compare_models import FIRST_TARGET, examples, training_arrays, compare, main


def row(t, arc='10', k=25):
    return {'iu_ac':arc,'t_1h':iso(t),'k':str(k),'etat_barre':'Ouvert','q':'11'}


def write(path, rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['iu_ac','t_1h','k','etat_barre','q']); w.writeheader();w.writerows(rows)


class LineageTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.train=self.root/'train.csv'; self.inp=self.root/'eval.csv';self.sel=self.root/'selection.json'
        self.rows=[row(t) for t in hourly(START,END)]
        self.rows.insert(1,row(START,k=33))  # deliberately duplicated hour
        self.source=self.rows+[row(START,arc='11')]
        write(self.train,self.source)
        self.report=rank_arcs(self.source)
        self.report.update(input_sha256=sha256_file(self.train),policy='train_only_open_finite_k_exclude_all_duplicates_v1')
        self.sel.write_text(json.dumps(self.report));self.evalrows=self.rows+[row(END),row(FIRST_TARGET)]
        write(self.inp,self.evalrows)
    def verify(self): return verify_lineage(self.train,self.inp,self.sel)
    def test_exact_projection(self):
        arcs,proof=self.verify(); self.assertEqual(arcs,['10']);self.assertEqual(proof['training_projection_rows'],len(self.rows))
        self.assertEqual(proof['training_projection_groups'],5831)
    def test_duplicate_order_irrelevant(self):
        r=self.evalrows[:];r[:2]=r[:2][::-1];write(self.inp,r);self.verify()
    def test_missing_duplicate_rejected(self):
        write(self.inp,self.evalrows[1:]);self.assertRaisesRegex(ValueError,'projection',self.verify)
    def test_changed_non_model_field_rejected(self):
        r=self.evalrows[:];r[2]=dict(r[2],q='42');write(self.inp,r);self.assertRaisesRegex(ValueError,'projection',self.verify)
    def test_selection_report_forged(self):
        self.sel.write_text(json.dumps(dict(self.report,selected_arcs=['11'])));self.assertRaisesRegex(ValueError,'ranking',self.verify)
    def test_selection_parameters_rejected(self):
        self.sel.write_text(json.dumps(dict(self.report,requested_arcs=1)));self.assertRaisesRegex(ValueError,'parameters',self.verify)
    def test_training_hash_mismatch(self):
        with self.train.open('a') as f:f.write('\n')
        self.assertRaisesRegex(ValueError,'hash',self.verify)
    def test_november_rejected(self):
        write(self.inp,self.evalrows+[row(VAL_END)]);self.assertRaisesRegex(ValueError,'November',self.verify)
    def test_unknown_arc_rejected(self):
        write(self.inp,self.evalrows+[row(END,arc='11')]);self.assertRaisesRegex(ValueError,'Unselected',self.verify)
    def test_timezone_equivalent(self):
        r=self.evalrows[:];r[2]=dict(r[2],t_1h=(START+HOUR).astimezone(__import__('zoneinfo').ZoneInfo('Europe/Paris')).isoformat());write(self.inp,r);self.verify()
    def test_cli_pipeline(self):
        out=self.root/'report.json'
        args=['compare_models','--input',str(self.inp),'--training-source',str(self.train),'--selection',str(self.sel),'--output',str(out)]
        with patch('sys.argv',args): main()
        report=json.loads(out.read_text());self.assertEqual(report['common_support_n'],1)
        self.assertEqual(report['input_sha256'],sha256_file(self.inp))
        self.assertEqual(report['training_projection_rows'],len(self.rows))
        self.assertEqual(len(report['common_support_metrics']),4)
        with patch('sys.argv',args),self.assertRaises(FileExistsError):main()


class ModelTests(unittest.TestCase):
    def test_selection_availability_guard(self):
        self.assertEqual(FIRST_TARGET-END,25*HOUR)
        self.assertEqual(FIRST_TARGET-HOUR,available_at(END-HOUR))
    def test_feature_invariant_to_unavailable_values(self):
        t=FIRST_TARGET; known=t-timedelta(days=3)
        s={known:4,t-WEEK:9,t-HOUR:100,t:90}
        a=list(examples(s,t,t+HOUR))[0];b=list(examples(dict(s,**{})|{t-HOUR:0,t:0,t+HOUR:100},t,t+HOUR))[0]
        self.assertEqual(a[1],b[1]);self.assertNotEqual(a[2],b[2]);self.assertEqual(a[1][:2],(4,9))
    def test_training_arrays_ignore_validation(self):
        s={t:float(i%90) for i,t in enumerate(hourly(END-3*WEEK,END))}
        a,b=training_arrays({'10':s});c,d=training_arrays({'10':s|{END:100,FIRST_TARGET:100}})
        np.testing.assert_array_equal(a,c);np.testing.assert_array_equal(b,d)
    def test_training_cutoff(self):
        s={t:float(i%90) for i,t in enumerate(hourly(END-3*WEEK,END))}
        _,full=training_arrays({'10':s});_,earlier=training_arrays({'10':s},fit_issue=END-3*HOUR)
        self.assertLess(len(earlier),len(full))
    def test_no_training_support(self):
        with self.assertRaisesRegex(ValueError,'No eligible'):training_arrays({'10':{}})
    def test_compare_constant_synthetic(self):
        s={t:30. for t in hourly(END-3*WEEK,VAL_END)}
        r=compare({'10':s});self.assertEqual(r['expected_arc_hours'],1440)
        self.assertEqual(r['common_support_n'],1440)
        for metric in r['common_support_metrics'].values():
            self.assertEqual(metric['n'],1440);self.assertAlmostEqual(metric['mae_pp'],0)
    def test_compare_no_validation_labels(self):
        s={t:30. for t in hourly(END-3*WEEK,END)}
        r=compare({'10':s});self.assertEqual(r['common_support_n'],0)
        self.assertIsNone(r['common_support_metrics']['ridge']['mae_pp'])
    def test_compare_rejects_november(self):
        with self.assertRaisesRegex(ValueError,'validation'):compare({'10':{VAL_END:1}})

if __name__=='__main__':unittest.main()
