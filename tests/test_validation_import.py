"""Synthetic unit fixtures, not Paris Data measurements."""
import csv,json,unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from src.validation_import import audit
from src.acquire_pilot import FIELDS
from src.select_arcs import sha256_file

class ValidationImportTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.selection=self.root/'selection.json';self.selection.write_text('{}')
        self.archive=self.root/'archive.zip';self.archive.write_bytes(b'fixture only')
        self.plan={'selection_sha256':sha256_file(self.selection),'arcs':['1'],'partitions':[]}
        self.manifest={'selection_sha256':self.plan['selection_sha256'],'technical_archive_v12_sha256':sha256_file(self.archive),'license':'ODbL','partitions':[]}
        for mo in (9,10):
            stamp=f'2026-{mo:02d}-01T00:00:00Z';end=f'2026-{mo:02d}-01T01:00:00Z';name=f'{mo}.csv';cname=f'count_{mo:02}.json'
            p={'month':mo,'file':name,'start_utc':stamp,'end_utc_exclusive':end,'expected_arc_hours':1,'export_url':f'https://example.invalid/{mo}.csv','count_url':f'https://example.invalid/{mo}.json'};self.plan['partitions'].append(p)
            with (self.root/name).open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=FIELDS,delimiter=';');w.writeheader();w.writerow(dict(iu_ac='1',t_1h=stamp,q='100',k='20',etat_trafic='Fluide',etat_barre='Ouvert'))
            (self.root/cname).write_text(json.dumps({'total_count':1}));self.manifest['partitions'].append(dict(month=mo,start_utc=stamp,end_utc_exclusive=end,rows=1,api_count=1,expected_keys=1,present_keys=1,missing_keys=0,duplicate_extra_rows=0,usable_occupancy=1,present_unusable=0,status_counts={'Ouvert':1},files={n:dict(http=200,url=u,sha256=sha256_file(self.root/n),bytes=(self.root/n).stat().st_size) for n,u in ((name,p['export_url']),(cname,p['count_url']))}))
        (self.root/'plan.json').write_text(json.dumps(self.plan));self.save_manifest()
    def save_manifest(self): (self.root/'manifeste_validation.json').write_text(json.dumps(self.manifest))
    def run_audit(self):
        with patch('src.validation_import.validation_plan',return_value=self.plan):return audit(self.root,self.selection,self.archive,self.root/'out')
    def test_valid(self):
        r=self.run_audit();self.assertEqual(r['rows'],2);self.assertEqual(r['usable_occupancy'],2);self.assertFalse(r['source_authenticity_independently_verified']);self.assertTrue((self.root/'out/validation.csv').is_file())
    def test_tamper(self):
        with (self.root/'9.csv').open('a') as f:f.write('\n')
        with self.assertRaisesRegex(ValueError,'File evidence'):self.run_audit()
        self.assertFalse((self.root/'out').exists())
    def test_wrong_arc_even_with_updated_hash(self):
        f=self.root/'9.csv';f.write_text(f.read_text().replace('1;2026','2;2026'));self.manifest['partitions'][0]['files']['9.csv'].update(sha256=sha256_file(f),bytes=f.stat().st_size);self.save_manifest()
        with self.assertRaisesRegex(ValueError,'Unexpected arc'):self.run_audit()
        self.assertFalse((self.root/'out').exists())
    def test_wrong_count_even_with_updated_hash(self):
        f=self.root/'count_09.json';f.write_text('{"total_count":2}');self.manifest['partitions'][0]['files'][f.name].update(sha256=sha256_file(f),bytes=f.stat().st_size);self.save_manifest()
        with self.assertRaisesRegex(ValueError,'Recomputed counts'):self.run_audit()
        self.assertFalse((self.root/'out').exists())
    def test_wrong_plan(self):
        (self.root/'plan.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'Returned plan'):self.run_audit()
