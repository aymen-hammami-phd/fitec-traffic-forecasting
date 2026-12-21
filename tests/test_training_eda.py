import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import urlparse,parse_qs
from src.training_eda import validation_plan,FROZEN
from src.select_arcs import sha256_file

class ValidationPlanTests(unittest.TestCase):
    selection=Path(__file__).resolve().parents[1]/'evidence/training_selection_real_v1.json'
    def test_exact_frozen_selection(self):
        p=validation_plan(self.selection)
        self.assertEqual(p['selection_sha256'],sha256_file(self.selection))
        self.assertEqual(p['arcs'],json.loads(self.selection.read_text())['selected_arcs'])
        self.assertEqual(len(p['arcs']),42)
    def test_chronological_bounds_dst(self):
        a,b=validation_plan(self.selection)['partitions']
        self.assertEqual(a['start_utc'],'2026-08-31T22:00:00Z')
        self.assertEqual(a['end_utc_exclusive'],b['start_utc'])
        self.assertEqual(b['end_utc_exclusive'],'2026-10-31T23:00:00Z')
        self.assertEqual([a['expected_arc_hours'],b['expected_arc_hours']],[30240,31290])
    def test_queries_same_where(self):
        p=validation_plan(self.selection)
        for part in p['partitions']:
            a=parse_qs(urlparse(part['export_url']).query); b=parse_qs(urlparse(part['count_url']).query)
            self.assertEqual(a['where'],b['where']);self.assertEqual(a['timezone'],['UTC'])
            self.assertEqual(a['where'][0].split(' IN (')[1].rstrip(')').split(','),["'"+x+"'" for x in p['arcs']])
    def test_modified_selection_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'s.json';p.write_bytes(self.selection.read_bytes()+b'\n')
            with self.assertRaises(ValueError):validation_plan(p)
