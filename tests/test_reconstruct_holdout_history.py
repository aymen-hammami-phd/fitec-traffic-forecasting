import csv
import tempfile
import unittest
from pathlib import Path
from src.acquire_pilot import FIELDS
from src.select_arcs import START, END, sha256_file
from src.reconstruct_holdout_history import sorted_rows, write_rows, check_hash, reconstruct

class ReconstructHistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.p=Path(self.tmp.name)
    def make(self, rows):
        p=self.p/'input.csv'; write_rows(p, rows); return p
    def test_sort_stable_duplicates_and_normalize(self):
        p=self.make([('2','2026-01-01T01:00:00+01:00','8','3','Fluide','Ouvert'),('10','2026-01-01T00:00:00Z','1','2','Fluide','Ouvert'),('2','2026-01-01T00:00:00Z','9','3','Fluide','Ouvert')])
        rows=sorted_rows(p,START,END)
        self.assertEqual([(r[0],r[1],r[2]) for r in rows],[('10','2026-01-01T00:00:00Z','1'),('2','2026-01-01T00:00:00Z','8'),('2','2026-01-01T00:00:00Z','9')])
    def test_reject_outside_split(self):
        p=self.make([('2','2026-11-01T00:00:00Z','8','3','Fluide','Ouvert')])
        with self.assertRaisesRegex(ValueError,'Split violation'): sorted_rows(p,START,END)
    def test_reject_schema(self):
        p=self.p/'bad.csv'; p.write_text('iu_ac,t_1h\n2,2026-01-01T00:00:00Z\n')
        with self.assertRaisesRegex(ValueError,'schema'): sorted_rows(p,START,END)
    def test_hash_rejects_changed_input(self):
        p=self.p/'a'; p.write_bytes(b'a'); digest=sha256_file(p); check_hash(p,digest); p.write_bytes(b'b')
        with self.assertRaisesRegex(ValueError,'Frozen hash mismatch'): check_hash(p,digest)
    def test_existing_output_refused(self):
        with self.assertRaises(FileExistsError): reconstruct(self.p/'none',self.p/'none',self.p)
    def test_write_never_overwrites(self):
        p=self.make([]); before=p.read_bytes()
        with self.assertRaises(FileExistsError): write_rows(p,[])
        self.assertEqual(p.read_bytes(),before)
