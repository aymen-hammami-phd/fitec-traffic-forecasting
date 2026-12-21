import unittest
from datetime import timedelta
from src.acquire_pilot import utc,params_for,collect,audit

S=utc('2026-01-01T00:00:00Z'); E=S+timedelta(hours=3)
def row(h=0,**changes):
    return dict(iu_ac='10',t_1h=(S+timedelta(hours=h)).isoformat(),q=900,k=12.4,etat_trafic='Fluide',etat_barre='Ouvert') | changes

class Pilot(unittest.TestCase):
    def test_bounds(self):
        p=params_for('10',S,E)
        self.assertIn("iu_ac = '10'",p['where']); self.assertIn("t_1h < date'",p['where'])
    def test_arc_validation(self):
        with self.assertRaises(ValueError): params_for("10' OR 1=1",S,E)
    def test_naive_timestamp(self):
        with self.assertRaises(ValueError): utc('2026-01-01T00:00:00')
    def test_partition(self):
        with self.assertRaises(ValueError): params_for('10',S,S+timedelta(days=32))
    def test_pagination(self):
        pages=[{'total_count':3,'results':[row(0),row(1)]},{'total_count':3,'results':[row(2)]}]
        got,queries=collect('10',S,E,lambda p:pages.pop(0))
        self.assertEqual(len(got),3); self.assertEqual([x['offset'] for x in queries],[0,2])
    def test_count_change(self):
        pages=[{'total_count':3,'results':[row()]},{'total_count':2,'results':[row(1)]}]
        with self.assertRaises(ValueError): collect('10',S,E,lambda p:pages.pop(0))
    def test_empty_page(self):
        with self.assertRaises(ValueError): collect('10',S,E,lambda p:{'total_count':1,'results':[]})
    def test_empty_dataset(self):
        rows,_=collect('10',S,E,lambda p:{'total_count':0,'results':[]})
        self.assertEqual(audit(rows,'10',S,E)['missing_hours'],3)
    def test_audit_missing_duplicate_invalid(self):
        r=audit([row(0),row(0,q=None,k=101,etat_trafic='Inconnu',etat_barre='Invalide'),row(1,k=None,q=-1)],'10',S,E)
        for k in ('duplicate_rows','missing_q','missing_k','invalid_q','invalid_k','unknown_state','invalid_arc_state','missing_hours'): self.assertEqual(r[k],1,k)
        self.assertEqual(r['unique_hours'],2)
    def test_out_of_bounds(self):
        with self.assertRaises(ValueError): audit([row(3)],'10',S,E)
    def test_missing_field(self):
        r=row();del r['q']
        with self.assertRaises(ValueError): audit([r],'10',S,E)
    def test_offset_equivalence(self):
        r=audit([row(0),row(0,t_1h='2026-01-01T01:00:00+01:00')],'10',S,E)
        self.assertEqual(r['duplicate_rows'],1)

if __name__=='__main__': unittest.main()
