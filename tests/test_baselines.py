from datetime import datetime, timedelta, timezone
import unittest
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from src.baselines import main
from src.select_arcs import sha256_file
from src.acquire_pilot import iso
from src.select_arcs import START, END
from src.baselines import available_at, predictions, load_values, evaluate, selection_ids, VAL_END, HOUR, WEEK


def row(t, k=1, arc='10', state='Ouvert'):
    return {'iu_ac':arc,'t_1h':iso(t),'k':k,'etat_barre':state}

class BaselineTests(unittest.TestCase):
    def test_summer_publication(self):
        t=datetime(2026,8,28,21,tzinfo=timezone.utc)
        self.assertEqual(available_at(t),datetime(2026,8,29,22,tzinfo=timezone.utc))
    def test_midnight_end_conservative(self):
        t=datetime(2026,8,28,22,tzinfo=timezone.utc)
        self.assertEqual(available_at(t),datetime(2026,8,30,22,tzinfo=timezone.utc))
    def test_dst_spring(self):
        t=datetime(2026,3,28,10,tzinfo=timezone.utc)
        self.assertEqual(available_at(t),datetime(2026,3,29,22,tzinfo=timezone.utc))
    def test_dst_fall(self):
        t=datetime(2026,10,24,10,tzinfo=timezone.utc)
        self.assertEqual(available_at(t),datetime(2026,10,25,23,tzinfo=timezone.utc))
    def test_naive_rejected(self):
        with self.assertRaises(ValueError): available_at(datetime(2026,1,1))
    def test_no_recent_future_leak(self):
        t=END+HOUR
        known=t-timedelta(days=3)
        series={known:3,t-HOUR:99,t:100,t+HOUR:88,t-WEEK:9}
        _,issue,p,s=next(predictions(series,t,t+HOUR))
        self.assertEqual(p,{'persistence':3,'weekly_168h':9})
        self.assertLessEqual(available_at(s['persistence']),issue)
    def test_exact_availability_inclusive(self):
        source=END-timedelta(days=2)+HOUR
        target=available_at(source)+HOUR
        _,_,p,_=next(predictions({source:4},target,target+HOUR))
        self.assertEqual(p['persistence'],4)
    def test_missing_week_not_imputed(self):
        t=END+HOUR
        _,_,p,_=next(predictions({t-timedelta(days=3):7},t,t+HOUR))
        self.assertIsNone(p['weekly_168h'])
    def test_duplicates_and_invalid(self):
        t=END-WEEK
        v=load_values([row(t),row(t,2),row(t+HOUR,'nan'),row(t+2*HOUR,7,state='Invalide'),row(t+3*HOUR,0)],['10'])
        self.assertEqual(v,{'10':{t+3*HOUR:0.}})
    def test_reject_november(self):
        with self.assertRaises(ValueError): load_values([row(VAL_END)],['10'])
        with self.assertRaises(ValueError): evaluate({'10':{}},VAL_END,VAL_END+HOUR)
    def test_reject_unsorted_and_unknown_arc(self):
        with self.assertRaises(ValueError): load_values([row(END),row(END-HOUR)],['10'])
        with self.assertRaises(ValueError): load_values([row(END,arc='11')],['10'])
    def test_common_support_and_coverage(self):
        t=END+HOUR
        v={'10':{t-WEEK:2,t-3*WEEK:3,t:5,t+HOUR:7},'11':{}}
        r=evaluate(v,t,t+3*HOUR)
        self.assertEqual(r['expected_arc_hours'],6)
        self.assertEqual(r['valid_labels'],2)
        self.assertEqual(r['common_support_n'],1)
        self.assertEqual(r['models']['persistence']['own_support']['mae_pp'],4.)
        self.assertEqual(r['models']['weekly_168h']['common_support']['rmse_pp'],3.)
        self.assertEqual(r['models']['persistence']['prediction_coverage'],.5)
    def test_no_labels(self):
        r=evaluate({'10':{}},END,END+HOUR)
        self.assertIsNone(r['models']['weekly_168h']['own_support']['mae_pp'])
        self.assertIsNone(r['common_label_coverage'])
    def test_dst_validation_grid(self):
        r=evaluate({'10':{}})
        self.assertEqual(r['expected_arc_hours'],1465)
    def test_selection_provenance_fields(self):
        s={'train_start_utc':iso(START),'train_end_utc_exclusive':iso(END),'policy':'train_only_open_finite_k_exclude_all_duplicates_v1','input_sha256':'a'*64,'selected_arcs':['10']}
        self.assertEqual(selection_ids(s),['10'])
        for k,bad in [('train_end_utc_exclusive',iso(VAL_END)),('input_sha256','bad'),('selected_arcs',['10','10'])]:
            with self.assertRaises(ValueError): selection_ids(dict(s,**{k:bad}))

    def test_cli_frozen_hash_and_output(self):
        with TemporaryDirectory() as d:
            root=Path(d); source=root/'train.csv'; inp=root/'eval.csv'; sel=root/'selection.json'; out=root/'result.json'
            data=[row(END-WEEK,2),row(END,5)]
            for path,rows in [(source,data[:1]),(inp,data)]:
                with path.open('w',newline='') as f:
                    w=csv.DictWriter(f,fieldnames=list(data[0])); w.writeheader(); w.writerows(rows)
            report={'train_start_utc':iso(START),'train_end_utc_exclusive':iso(END),'policy':'train_only_open_finite_k_exclude_all_duplicates_v1','input_sha256':sha256_file(source),'selected_arcs':['10']}
            sel.write_text(json.dumps(report))
            args=['baselines','--input',str(inp),'--selection',str(sel),'--training-source',str(source),'--output',str(out)]
            with patch('sys.argv',args): main()
            result=json.loads(out.read_text()); self.assertEqual(result['valid_labels'],1)
            self.assertEqual(result['input_sha256'],sha256_file(inp)); self.assertEqual(result['selection_sha256'],sha256_file(sel))
            with patch('sys.argv',args),self.assertRaises(FileExistsError): main()
            out.unlink(); source.write_text('altered')
            with patch('sys.argv',args),self.assertRaises(ValueError): main()
            self.assertFalse(out.exists())

if __name__=='__main__': unittest.main()
