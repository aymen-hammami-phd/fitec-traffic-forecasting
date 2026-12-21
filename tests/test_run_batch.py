import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.acquire_pilot import FIELDS, iso
from src.select_arcs import START, END, sha256_file
from src.baselines import VAL_END, hourly, HOUR
from src.compare_models import FIRST_TARGET
from src.run_batch import run_batch, project, verify_projection, check_stage


def row(arc,t,k='25'):
    return dict(iu_ac=arc,t_1h=iso(t),q='10',k=k,etat_trafic='Fluide',etat_barre='Ouvert')


def write(p,rows):
    with p.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(rows)


class BatchTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.t,self.v,self.o=[self.root/x for x in ('train.csv','val.csv','out')]
        # Two eligible arcs; one ineligible arc appearing in validation.
        tr=[row(a,t) for a in ('10','2') for t in hourly(START,END)]
        tr += [row('3',START),row('10',START,'40')]
        va=[row(a,t) for a in ('10','2','3') for t in hourly(END,VAL_END)]
        va += [row('2',FIRST_TARGET,'40')]
        write(self.t,reversed(tr));write(self.v,reversed(va))
    def run_it(self): return run_batch(self.t,self.v,self.o,'synthetic')
    def test_end_to_end_and_manifest(self):
        before=[sha256_file(x) for x in (self.t,self.v)]
        m=self.run_it()
        self.assertEqual(m['selected_arcs'],['2','10']) # rank by coverage
        self.assertEqual(m['selection_shortfall'],98)
        self.assertEqual(m['selected_projection_rows'],{'train':11663,'validation':2931})
        self.assertFalse(m['november_evaluated']);self.assertFalse(m['source_authenticity_verified'])
        self.assertEqual(before,[sha256_file(x) for x in (self.t,self.v)])
        for name,metadata in m['files'].items():
            self.assertEqual(sha256_file(self.o/name),metadata['sha256'])
        report=json.loads((self.o/'validation_report.json').read_text())
        self.assertEqual(report['input_origin'],'synthetic')
        self.assertEqual(report['expected_arc_hours'],2880)
        # One duplicate target and its unavailable weekly reference 168 h later.
        self.assertEqual(report['common_support_n'],2878)
        self.assertFalse(report['real_performance_certified'])
        for metric in report['common_support_metrics'].values():self.assertAlmostEqual(metric['mae_pp'],0)
        with self.assertRaises(FileExistsError):self.run_it()
    def test_november_rejected_and_no_partial_output(self):
        write(self.v,[row('10',VAL_END)])
        with self.assertRaisesRegex(ValueError,'November'):self.run_it()
        self.assertFalse(self.o.exists());self.assertEqual(list(self.root.glob('.fitec-batch-*')),[])
    def test_wrong_origin_rejected(self):
        with self.assertRaisesRegex(ValueError,'origin'):run_batch(self.t,self.v,self.o,'real_verified')
    def test_same_source_rejected(self):
        with self.assertRaisesRegex(ValueError,'Separate'):run_batch(self.t,self.t,self.o,'synthetic')
    def test_no_eligible_arc_fails_closed(self):
        write(self.t,[row('10',START)])
        with self.assertRaisesRegex(ValueError,'No eligible'):self.run_it()
        self.assertFalse(self.o.exists())
    def test_projection_preserves_duplicate_and_both_arcs(self):
        write(self.t,[row('10',START),row('10',START,'40'),row('2',START)])
        write(self.v,[row('10',END),row('2',END)])
        p=self.root/'merged.csv';project(self.t,self.v,p,{'10','2'})
        with p.open() as f: r=list(csv.DictReader(f))
        self.assertEqual([x['iu_ac'] for x in r],['10','10','10','2','2'])
        self.assertEqual(verify_projection(self.t,p,{'10','2'},START,END),3)
        self.assertEqual(verify_projection(self.v,p,{'10','2'},END,VAL_END),2)
        write(p,r[:-1])
        with self.assertRaisesRegex(ValueError,'projection'):verify_projection(self.v,p,{'10','2'},END,VAL_END)
    def test_stage_manifest_tamper(self):
        m={'files':{'train.csv':{'bytes':self.t.stat().st_size,'sha256':'0'*64}}}
        with self.assertRaisesRegex(ValueError,'manifest mismatch'):check_stage(self.root,m)
    def test_frozen_selection_mismatch_blocks_fit(self):
        frozen=self.root/'frozen.json'; frozen.write_text('{}')
        with patch('src.run_batch.compare') as model:
            with self.assertRaisesRegex(ValueError,'frozen selection'):
                run_batch(self.t,self.v,self.o,'synthetic',frozen)
            model.assert_not_called()
        self.assertFalse(self.o.exists())

    def test_failed_comparison_no_partial_output(self):
        with patch('src.run_batch.compare',side_effect=RuntimeError('test failure')):
            with self.assertRaisesRegex(RuntimeError,'test failure'):self.run_it()
        self.assertFalse(self.o.exists())

if __name__=='__main__': unittest.main()
