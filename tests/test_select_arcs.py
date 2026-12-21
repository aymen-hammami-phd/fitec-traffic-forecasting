import unittest
import csv
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO
from datetime import timedelta
from src.select_arcs import START,END,rank_arcs,usable,main,sha256_file
from src.acquire_pilot import utc,iso
S=utc('2026-01-01T00:00:00Z'); E=S+timedelta(hours=4)
def row(a,h,k=10,state='Ouvert',**kw):
    return dict(iu_ac=a,t_1h=iso(S+timedelta(hours=h)),k=k,etat_barre=state)|kw

class Selection(unittest.TestCase):
    def rank(self,rows,**kw): return rank_arcs(rows,S,E,**kw)
    def test_calendar_dst(self):
        self.assertEqual((END-START).total_seconds()/3600,5831)
    def test_rank_and_tie(self):
        rows=[row(a,h) for a in ('10','2') for h in range(4)]
        self.assertEqual(self.rank(rows,n=1)['selected_arcs'],['10'])
    def test_quality_threshold(self):
        rows=[row('10',h) for h in range(3)]+[row('2',h) for h in range(4)]
        r=self.rank(rows,n=3,min_coverage=.9)
        self.assertEqual(r['selected_arcs'],['2']);self.assertEqual(r['shortfall'],2)
    def test_duplicate_exclusion(self):
        r=self.rank([row('10',0),row('10',0),row('10',1)],min_coverage=.25)
        m=r['metrics'][0];self.assertEqual(m['usable_hours'],1);self.assertEqual(m['duplicate_hours'],1);self.assertEqual(m['missing_hours'],2)
    def test_same_hour_different_offset(self):
        r=self.rank([row('10',0),row('10',0,t_1h='2026-01-01T01:00:00+01:00')]); self.assertEqual(r['metrics'][0]['duplicate_hours'],1)
    def test_unusable(self):
        for v in (None,'',float('inf'),float('nan'),-1,101,True,'abc'):
            self.assertFalse(usable(row('10',0,v)))
        for state in ('Barré','Invalide',None): self.assertFalse(usable(row('10',0,10,state)))
        self.assertTrue(usable(row('10',0,0)));self.assertTrue(usable(row('10',0,100)))
    def test_no_future(self):
        for h in (-1,4):
            with self.assertRaises(ValueError): self.rank([row('10',h)])
    def test_unsorted(self):
        with self.assertRaises(ValueError): self.rank([row('2',0),row('10',0)])
        with self.assertRaises(ValueError): self.rank([row('10',1),row('10',0)])
    def test_naive_or_unaligned(self):
        for t in ('2026-01-01T00:00:00','2026-01-01T00:15:00Z'):
            with self.assertRaises(ValueError): self.rank([row('10',0,t_1h=t)])
    def test_empty(self):
        r=self.rank([],n=100); self.assertEqual(r['shortfall'],100);self.assertEqual(r['metrics'],[])
    def test_no_zero_coverage_selection(self):
        self.assertEqual(self.rank([row('10',0,None)],min_coverage=0)['selected_arcs'],[])
    def test_bad_parameters(self):
        for kw in ({'n':0},{'min_coverage':1.1},{'n':True}):
            with self.assertRaises(ValueError): self.rank([],**kw)
    def test_bad_arc(self):
        for a in ('01','abc','-1'):
            with self.assertRaises(ValueError): self.rank([row(a,0)])

    def test_cli_manifest_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'input.csv'; output=Path(tmp)/'result.json'
            with source.open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=['iu_ac','t_1h','k','etat_barre']); w.writeheader(); w.writerow(dict(iu_ac='10',t_1h=iso(START),k=10,etat_barre='Ouvert'))
            args=['select_arcs','--input',str(source),'--output',str(output),'--n','1','--min-coverage','0']
            with patch('sys.argv',args),redirect_stdout(StringIO()): main()
            r=json.loads(output.read_text());self.assertEqual(r['selected_arcs'],['10']);self.assertEqual(r['input_sha256'],sha256_file(source));self.assertEqual(r['expected_hours_per_arc'],5831)
            with patch('sys.argv',args), self.assertRaises(FileExistsError): main()
    def test_cli_duplicate_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'input.csv'; output=Path(tmp)/'result.json'
            source.write_text('iu_ac,t_1h,k,k,etat_barre\n')
            with patch('sys.argv',['select_arcs','--input',str(source),'--output',str(output)]),self.assertRaises(ValueError): main()
            self.assertFalse(output.exists())

if __name__=='__main__': unittest.main()
