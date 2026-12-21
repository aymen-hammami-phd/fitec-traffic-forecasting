import csv,json,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from src.acquire_pilot import FIELDS,iso
from src.select_arcs import PARIS,sha256_file
from src.reconcile_monthly_exports import reconcile

class MonthlyExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.output=self.root/'output'
        (self.root/'inventory.csv').write_text('iu_ac\n10\n20\n');self.manifest={'inventory_sha256':sha256_file(self.root/'inventory.csv'),'partitions':[]}
        for m in range(1,9):
            name=f'ParisData_120arcs_2026-{m:02}.csv';p=self.root/name;s=datetime(2026,m,1,tzinfo=PARIS).astimezone(timezone.utc);e=datetime(2026,m+1,1,tzinfo=PARIS).astimezone(timezone.utc)
            with p.open('w',encoding='utf-8-sig',newline='') as f:
                w=csv.writer(f,delimiter=';');w.writerow(FIELDS);w.writerow(['10',iso(s),'5','10','Fluide','Ouvert'])
            self.manifest['partitions'].append(dict(month=m,file=name,start_utc=iso(s),end_utc_exclusive=iso(e),api_total_count=1,api_status='200 OK',bytes=p.stat().st_size,sha256=sha256_file(p)))
        self.save()
    def tearDown(self): self.tmp.cleanup()
    def save(self): (self.root/'export_manifest.json').write_text(json.dumps(self.manifest))
    def rewrite(self, row):
        item=self.manifest['partitions'][0];p=self.root/item['file']
        with p.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(FIELDS);w.writerow(row)
        item.update(bytes=p.stat().st_size,sha256=sha256_file(p));self.save()
    def test_complete_plan_and_empty_candidate(self):
        r=reconcile(self.root,self.output);self.assertEqual(r['rows'],8);self.assertEqual(r['usable_unique_hours'],8);self.assertEqual(r['expected_arc_hours'],11662);self.assertEqual(r['missing_arc_hours'],11654);self.assertEqual(r['months'][0]['absent_candidates'],['20'])
    def test_invalid_months(self):
        self.manifest['partitions'].pop();self.save();self.assertRaises(ValueError,reconcile,self.root,self.output);self.assertFalse(self.output.exists())
    def test_wrong_count(self):
        self.manifest['partitions'][0]['api_total_count']=2;self.save();self.assertRaises(ValueError,reconcile,self.root,self.output);self.assertFalse(self.output.exists())
    def test_wrong_hash(self):
        self.manifest['partitions'][0]['sha256']='bad';self.save();self.assertRaises(ValueError,reconcile,self.root,self.output)
    def test_wrong_arc(self):
        self.rewrite(['99','2025-12-31T23:00:00Z','5','10','Fluide','Ouvert']);self.assertRaises(ValueError,reconcile,self.root,self.output)
    def test_wrong_period(self):
        self.rewrite(['10','2026-11-01T00:00:00Z','5','10','Fluide','Ouvert']);self.assertRaises(ValueError,reconcile,self.root,self.output)
    def test_existing_output(self):
        self.output.mkdir();self.assertRaises(FileExistsError,reconcile,self.root,self.output)
