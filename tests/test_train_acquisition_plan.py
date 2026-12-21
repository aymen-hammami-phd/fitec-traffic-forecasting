import json
import tempfile
import unittest
from pathlib import Path
from src.acquire_pilot import BASE, audit, params_for, utc
from src.select_arcs import sha256_file
from src.train_acquisition_plan import build_plan, reconcile


class AcquisitionPlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.inv=self.root/'inventory.csv'; self.inv.write_text('iu_ac\n10\n2\n')
        self.plan=build_plan(self.inv,'synthetic inventory fixture'); self.path=self.root/'plan.json'; self.path.write_text(json.dumps(self.plan))
        self.snap=self.root/'snapshots'; self.out=self.root/'out'

    def fill(self, empty=False):
        for i,t in enumerate(self.plan['tasks']):
            d=self.snap/t['key']; d.mkdir(parents=True)
            rows=[] if empty or i else [dict(iu_ac=t['arc'],t_1h=t['start'],q=12,k=5,etat_trafic='Fluide',etat_barre='Ouvert')]*2
            raw=d/'records.json'; raw.write_text(json.dumps(rows))
            start,end=utc(t['start']),utc(t['end'])
            m=dict(source=BASE,arc=t['arc'],start_utc=t['start'],end_utc_exclusive=t['end'],retrieved_at_utc='2026-12-15T00:00:00Z',sha256_records_json=sha256_file(raw),audit=audit(rows,t['arc'],start,end),queries=[params_for(t['arc'],start,end)])
            (d/'manifest.json').write_text(json.dumps(m))

    def run_reconcile(self): return reconcile(self.inv,self.path,self.snap,self.out)
    def test_calendar(self):
        self.assertEqual(self.plan['expected_arc_hours'],11662); self.assertEqual(self.plan['task_count'],16)
        self.assertEqual(self.plan['tasks'][0]['start'],'2025-12-31T23:00:00Z')
        self.assertEqual(self.plan['tasks'][-1]['end'],'2026-08-31T22:00:00Z')
        self.assertEqual(self.plan['tasks'][4]['expected_hours'],743)
    def test_duplicate_inventory(self):
        self.inv.write_text('iu_ac\n10\n10\n'); self.assertRaises(ValueError,build_plan,self.inv,'fixture')
    def test_noncanonical_inventory(self):
        self.inv.write_text('iu_ac\n010\n'); self.assertRaises(ValueError,build_plan,self.inv,'fixture')
    def test_provenance_required(self): self.assertRaises(ValueError,build_plan,self.inv,' ')
    def test_missing_partition(self):
        with self.assertRaisesRegex(ValueError,'Missing snapshot'): self.run_reconcile()
        self.assertFalse(self.out.exists())
    def test_complete_plan_preserves_duplicates_and_empty(self):
        self.fill(); r=self.run_reconcile(); self.assertEqual(r['rows'],2); self.assertEqual(r['empty_tasks'],15); self.assertEqual(r['duplicate_rows'],1); self.assertEqual(r['missing_hours'],11661); self.assertEqual(r['train_sha256'],sha256_file(self.out/'train.csv'))
    def test_hash_mismatch(self):
        self.fill(); (self.snap/self.plan['tasks'][0]['key']/'records.json').write_text('[]')
        with self.assertRaisesRegex(ValueError,'hash mismatch'): self.run_reconcile()
        self.assertFalse(self.out.exists())
    def test_tampered_plan(self):
        self.plan['tasks'].pop(); self.path.write_text(json.dumps(self.plan)); self.assertRaises(ValueError,self.run_reconcile)
    def test_all_empty(self):
        self.fill(empty=True)
        with self.assertRaisesRegex(ValueError,'All snapshots empty'): self.run_reconcile()
        self.assertFalse(self.out.exists())
    def test_refuse_overwrite(self):
        self.fill(); self.run_reconcile(); self.assertRaises(FileExistsError,self.run_reconcile)
    def test_bad_query(self):
        self.fill(); p=self.snap/self.plan['tasks'][0]['key']/'manifest.json'; m=json.loads(p.read_text()); m['queries'][0]['where']='1=1'; p.write_text(json.dumps(m)); self.assertRaises(ValueError,self.run_reconcile)
