import csv
import tempfile
import unittest
from pathlib import Path
from src.acquire_pilot import FIELDS
from src.replay import connect, ingest, snapshot
from src.select_arcs import rank_arcs

class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.db=self.root/'replay.sqlite'; self.c=connect(self.db,'synthetic'); self.addCleanup(lambda:self.c.close())
    def file(self,name,rows):
        p=self.root/name
        with p.open('w',newline='',encoding='utf-8') as f:
            w=csv.writer(f); w.writerow(FIELDS); w.writerows(rows)
        return p
    def row(self,stamp='2026-01-03T10:00:00Z',k='20'):
        return ('10',stamp,'100',k,'Fluide','Ouvert')
    def send(self,p,ident='a',when='2026-01-06T00:00:00Z'):
        return ingest(self.c,p,ident,when)
    def count(self): return self.c.execute('SELECT COUNT(*) FROM observations').fetchone()[0]
    def test_retry_after_reopen(self):
        p=self.file('a.csv',[self.row()]); self.assertEqual(self.send(p)['status'],'committed')
        self.c.close(); self.c=connect(self.db,'synthetic')
        self.assertEqual(self.send(p)['status'],'retry_noop'); self.assertEqual(self.count(),1)
    def test_conflict_payload(self):
        self.send(self.file('a.csv',[self.row()])); p=self.file('b.csv',[self.row(k='21')])
        with self.assertRaisesRegex(ValueError,'conflict'): self.send(p)
        self.assertEqual(self.count(),1)
    def test_conflict_arrival(self):
        p=self.file('a.csv',[self.row()]); self.send(p)
        with self.assertRaisesRegex(ValueError,'conflict'): self.send(p,when='2026-01-07T00:00:00Z')
    def test_distinct_delivery_duplicates_preserved(self):
        p=self.file('a.csv',[self.row()]); self.send(p); self.send(p,'b'); self.assertEqual(self.count(),2)
        out=self.root/'s.csv'; snapshot(self.c,out,'train','2026-01-06T00:00:00Z')
        with out.open() as f:
            result=rank_arcs(csv.DictReader(f)); self.assertEqual(result['selected_arcs'],[])
        with out.open() as f: self.assertEqual(len(list(csv.DictReader(f))),2)
    def test_atomic_rollback(self):
        p=self.file('a.csv',[self.row(),self.row('2026-11-02T10:00:00Z')])
        with self.assertRaisesRegex(ValueError,'November'): self.send(p)
        self.assertEqual(self.count(),0); self.assertEqual(self.c.execute('SELECT COUNT(*) FROM deliveries').fetchone()[0],0)
        self.assertEqual(self.send(self.file('b.csv',[self.row()]))['status'],'committed')
    def test_premature(self):
        with self.assertRaisesRegex(ValueError,'Premature'): self.send(self.file('a.csv',[self.row()]),when='2026-01-04T00:00:00Z')
        self.assertEqual(self.count(),0)
    def test_late_event_and_cutoff(self):
        self.send(self.file('a.csv',[self.row('2026-01-04T10:00:00Z')]))
        self.send(self.file('b.csv',[self.row()]),'b','2026-01-07T00:00:00Z')
        a=self.root/'early.csv'; b=self.root/'late.csv'
        self.assertEqual(snapshot(self.c,a,'train','2026-01-06T00:00:00Z')['rows'],1)
        self.assertEqual(snapshot(self.c,b,'train','2026-01-07T00:00:00Z')['rows'],2)
        with b.open() as f: self.assertEqual([r['t_1h'] for r in csv.DictReader(f)],['2026-01-03T10:00:00Z','2026-01-04T10:00:00Z'])
    def test_regression_fractional(self):
        p=self.file('a.csv',[self.row()]); self.send(p,when='2026-01-06T00:00:00.500Z')
        with self.assertRaisesRegex(ValueError,'regressed'): self.send(p,'b','2026-01-06T00:00:00Z')
    def test_split_isolation_and_no_overwrite(self):
        p=self.file('a.csv',[self.row(),self.row('2026-09-01T10:00:00Z')]); self.send(p,when='2026-09-04T00:00:00Z')
        out=self.root/'v.csv'; self.assertEqual(snapshot(self.c,out,'validation','2026-09-04T00:00:00Z')['rows'],1)
        with self.assertRaises(FileExistsError): snapshot(self.c,out,'train','2026-09-04T00:00:00Z')
    def test_origin_guard(self):
        with self.assertRaisesRegex(ValueError,'mix origins'): connect(self.db,'external_unverified')
    def test_empty(self):
        with self.assertRaisesRegex(ValueError,'Empty'): self.send(self.file('a.csv',[]))
        self.assertEqual(self.count(),0)
    def test_malformed(self):
        p=self.file('a.csv',[self.row(),('10',)])
        with self.assertRaisesRegex(ValueError,'Malformed'): self.send(p)
        self.assertEqual(self.count(),0)
