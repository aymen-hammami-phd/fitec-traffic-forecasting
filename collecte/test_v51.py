"""Offline regression and evidence tests. Never call Paris Data."""
import unittest as ut
from unittest.mock import patch
from contextlib import closing
from datetime import datetime
import shutil, os, sqlite3, tempfile, subprocess, sys
from pathlib import Path
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from capture import gate,query,threshold,micros,stamp,DAY,DB,digest
from controle import (ARCS,Reader,read,inspect,view,eligible,consume,canonical,
                      export_atomic,audit,diff,history,offline,available_at,dt)
class Evidence(ut.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries=inspect(['vague1'],DB)
        cls.req=[e for e,p,r in cls.entries]
        cls.cut=micros(cls.entries[-1][1]['read_after_commit'])
        cls.first=micros(cls.entries[0][1]['read_after_commit'])
    def test_hash_recovery(self):
        offline()
    def test_six_real_cases(self):
        self.assertEqual([len(rr) for e,p,rr in self.entries],[24]*6)
        self.assertEqual([p['n_at'] for e,p,rr in self.entries],[24,48,72,96,120,144])
        self.assertEqual(self.entries[0][1]['staged_exit'],73)
    def test_ledger_separate_gate(self):
        for i,(e,p,rr) in enumerate(self.entries):
            w=micros(p['read_after_commit'])
            self.assertEqual(len(view(self.entries,w-1)['rows']),i*24)
            self.assertEqual(len(view(self.entries,w)['rows']),i*24+24)
            self.assertLess(micros(p['witness']),w)
    def test_previous_aligned_hour(self):
        pre=consume(self.entries,self.cut)
        for row in pre['arcs']:
            self.assertEqual(row['available_at_previous_origin'],0)
            self.assertEqual(row['previous_origin_features'],dict(persistence=None,weekly_168h=None))
    def test_no_fill_k(self):
        eligible_k=eligible(self.entries,self.cut)
        self.assertEqual([len(eligible_k[a]) for a in ARCS],[47,48,48])
        self.assertNotIn(datetime.fromisoformat('2026-12-21T10:00:00Z'),eligible_k['1'])
    def test_q_absent_does_not_invalidate_k(self):
        data=view(self.entries,self.cut)['rows']
        self.assertEqual(sum(r['q'] is None for r in data if r['iu_ac']=='1'),48)
        self.assertEqual(sum(r['k'] is not None for r in data if r['iu_ac']=='1'),47)
    def test_v49_history(self):
        for x in history(self.entries):
            self.assertTrue(x['same_bytes'] and x['interval_h']>39 and x['matching_records']==24)
    def test_actual_backup_restore(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'backup.sqlite'
            with closing(sqlite3.connect(Path(DB).resolve().as_uri()+'?mode=ro',uri=True)) as src, closing(sqlite3.connect(out)) as dest:
                src.backup(dest)
            self.assertEqual(audit(['vague1'],out),read('audit.json'))
    def test_reject_projection_change(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'copy.sqlite'
            shutil.copyfile(DB,out)
            with closing(sqlite3.connect(out)) as cx, cx:
                cx.execute("UPDATE rows SET content='{}' WHERE rowid=1")
            with self.assertRaisesRegex(ValueError,'projection'): inspect(['vague1'],out)
    def test_reject_witness_change(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'copy.sqlite'
            shutil.copyfile(DB,out)
            with closing(sqlite3.connect(out)) as cx, cx:
                cx.execute('UPDATE captures SET witness=witness+1 WHERE rowid=1')
            with self.assertRaisesRegex(ValueError,'metadata'): inspect(['vague1'],out)
    def test_readonly_connection(self):
        with Reader(DB).connect() as cx, self.assertRaises(sqlite3.OperationalError):
            cx.execute('CREATE TABLE forbidden(x TEXT)')
    def test_rebuild_stable_even_after_interrupted_export(self):
        data=canonical(view(self.entries,self.cut)).encode()
        with tempfile.TemporaryDirectory() as td:
            dest=Path(td)/'cut.json'
            with self.assertRaises(InterruptedError): export_atomic(dest,data,True)
            self.assertEqual(list(Path(td).iterdir()),[])
            export_atomic(dest,data)
            self.assertEqual(digest(dest.read_bytes()),read('audit.json')['snapshot_sha'])
    def test_concurrent_export(self):
        with tempfile.TemporaryDirectory() as td:
            dest=Path(td)/'cut.json'
            def write(i):
                try: export_atomic(dest,str(i).encode()*5000)
                except FileExistsError: return None
                return i
            with ThreadPoolExecutor(max_workers=8) as pool:
                wins=[i for i in pool.map(write,range(8)) if i is not None]
            self.assertEqual(len(wins),1)
            self.assertEqual(dest.read_bytes(),str(wins[0]).encode()*5000)
            self.assertEqual(list(Path(td).iterdir()),[dest])
    def test_protocol_reject_before_24h(self):
        with self.assertRaisesRegex(ValueError,'too early'): gate(self.req,stamp(threshold(self.req)-1))
    def test_protocol_accept_at_boundary(self):
        boundary=micros(self.req[-1]['receipt'])+DAY
        self.assertEqual(threshold(self.req),boundary)
        self.assertIsNone(gate(self.req,stamp(boundary)))
    def test_incomplete_block(self):
        for data in (self.req[1:],self.req[::-1],[*self.req[:-1],self.req[-2]]):
            with self.assertRaises(ValueError): threshold(data)
    def test_failed_or_replaced_block(self):
        req=deepcopy(self.req)
        req[3]['qualified']=False
        with self.assertRaises(ValueError): threshold(req)
        with self.assertRaises(ValueError): query('2',22)
        with self.assertRaises(ValueError): query('1',23)
    def test_consumer_consistent_per_arc(self):
        inputs=consume(self.entries,self.cut)
        for x in inputs['arcs']:
            rows=[r for r in view(self.entries,self.cut)['rows'] if r['iu_ac']==x['arc']]
            self.assertEqual(x['persistence_input'],rows[-1]['k'])
            self.assertEqual(x['weekly_input'],next(r['k'] for r in rows if r['t_1h']==micros(x['weekly_feature_hour'])))
            self.assertGreater(x['age_hours'],135)
    def test_immutable_prior_decisions(self):
        a=view(self.entries,self.first)
        self.assertEqual(a,view(self.entries[:1],self.first))
        self.assertEqual(len(a['rows']),24)
    def test_charge_counts(self):
        c=read('charge.json')
        self.assertEqual(c['protocol_hash'],digest(Path('protocole_charge.md').read_bytes()))
        self.assertLessEqual(micros(Path('protocole_charge.utc').read_text().strip()),micros(c['start']))
        self.assertEqual(c['events'],5760)
        self.assertEqual(c['mode'],'synthetic')
        self.assertEqual([x['id'] for x in c['per_batch']],list(range(240)))
        self.assertTrue(c['queue_max']==8 and c['put_waits']>0 and c['rss_mib']<128 and not c['failures'])
class Artificial(ut.TestCase):
    def setUp(self):
        # Fabricated values in memory only. Neither an observed capture nor a second wave.
        self.t=micros('2026-12-21T09:00:00Z')
        self.rec=micros('2026-12-21T10:00:00Z')
        self.ready=micros('2026-12-22T23:00:00Z')
        self.a=self.fake(3.,self.rec)
        self.b=self.fake(5.,self.ready+10)
    def fake(self,x,at):
        row=canonical(dict(iu_ac='1',t_1h=self.t,k=x,q=None,etat_barre='Ouvert',etat_trafic='demo'))
        return ({'id':'synthetic'+str(at),'sha256':digest(row.encode()),'receipt':stamp(at)},
                {'read_after_commit':stamp(at+1)},[('1',self.t,row)])
    def test_extra_D2(self):
        self.assertFalse(eligible([self.a],self.ready-1)['1'])
        self.assertEqual(eligible([self.a],self.ready)['1'][dt(self.t)],3.)
    def test_revision_before(self):
        self.assertEqual(eligible([self.a,self.b],self.ready+10)['1'][dt(self.t)],3.)
    def test_revision_after(self):
        self.assertFalse(eligible([self.a,self.b],self.ready+11)['1'])
        self.assertEqual(view([self.a,self.b],self.ready+11)['conflicts'],[('1',self.t)])
    def test_duplicate_after(self):
        same=self.fake(3.,self.ready+10)
        self.assertEqual(view([self.a,same],self.ready+11),view([self.a],self.ready+11))
    def test_diff_localizes_changes(self):
        d=diff([self.a]*6+[self.a]*5+[self.b])
        self.assertEqual(sum(x['same_bytes'] for x in d),5)
        self.assertEqual(d[5]['changed'][0]['changes'],{'k':[3.,5.]})
    def test_diff_wrong_event(self):
        self.b[2][0]=('1',self.t+1,self.b[2][0][2])
        with self.assertRaises(ValueError): diff([self.a]*6+[self.a]*5+[self.b])
    def test_dst_local_midnights(self):
        # Algorithmic timestamps, no observations fetched or opened.
        self.assertEqual(available_at(datetime.fromisoformat('2026-10-24T00:00:00Z')).isoformat(),'2026-10-25T23:00:00+00:00')
        self.assertEqual(available_at(datetime.fromisoformat('2026-03-28T00:00:00Z')).isoformat(),'2026-03-29T22:00:00+00:00')
if __name__=='__main__': ut.main()
