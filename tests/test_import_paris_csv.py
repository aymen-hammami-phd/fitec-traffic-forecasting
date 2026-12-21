import csv
import tempfile
import unittest
from pathlib import Path
from src.import_paris_csv import inspect,convert
from src.acquire_pilot import utc
from src.select_arcs import sha256_file

class ImportTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.root=Path(t.name)
        self.source=self.root/'source.csv'; self.out=self.root/'out'
        self.start=utc('2026-01-05T00:00:00Z'); self.end=utc('2026-01-05T02:00:00Z')
        self.fields=['iu_ac','libelle','t_1h','q','k','etat_trafic','etat_barre','date_fin']
        self.rows=[['10','test','2026-01-05T00:00:00+00:00','12','15','Fluide','Ouvert','2023-01-01'],['10','test','2026-01-05T01:00:00+00:00','','','Inconnu','Invalide','2023-01-01']]
    def write(self):
        with self.source.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';'); w.writerow(self.fields); w.writerows(self.rows)
        return sha256_file(self.source)
    def read(self): return inspect(self.source,self.write(),'10',self.start,self.end)[1]
    def test_quality(self):
        r=self.read(); self.assertEqual((r['rows'],r['missing_hours'],r['usable_paired_hours']),(2,0,1)); self.assertEqual(r['paired_coverage'],.5)
    def test_duplicates(self):
        self.rows.append(self.rows[0]); r=self.read(); self.assertEqual(r['duplicate_hours'],1); self.assertEqual(r['usable_paired_hours'],0)
    def test_wrong_hash(self):
        self.write(); self.assertRaises(ValueError,inspect,self.source,'0'*64,'10',self.start,self.end)
    def test_wrong_arc(self):
        self.rows[0][0]='11'; self.assertRaises(ValueError,self.read)
    def test_schema(self):
        self.fields[1]='unexpected'; self.assertRaises(ValueError,self.read)
    def test_outside_window(self):
        self.rows[0][2]='2026-11-01T00:00:00Z'; self.assertRaises(ValueError,self.read)
    def test_projection_and_no_overwrite(self):
        args=(self.source,self.out,self.write(),'10',self.start,self.end); r=convert(*args)
        self.assertEqual(r['projected_sha256'],sha256_file(self.out/'projected.csv'))
        with (self.out/'projected.csv').open() as f:
            rows=list(csv.DictReader(f)); self.assertEqual(len(rows),2); self.assertEqual(rows[1]['k'],''); self.assertNotIn('date_fin',rows[0])
        self.assertRaises(FileExistsError,convert,*args)
    def test_missing_hour(self):
        self.rows.pop(); self.assertEqual(self.read()['missing_hours'],1)
    def test_invalid_occupancy(self):
        self.rows[0][4]='101'; self.assertEqual(self.read()['usable_paired_hours'],0)
