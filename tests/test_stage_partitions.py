import csv
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from src.acquire_pilot import FIELDS
from src.select_arcs import rank_arcs, sha256_file
from src.stage_partitions import stage, metric_status, month_hours


def row(arc='10',stamp='2026-01-01T00:00:00+01:00',q='12',k='20',state='Ouvert'):
    return dict(zip(FIELDS,(arc,stamp,q,k,'Fluide',state)))


class StageTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.src=self.root/'source.csv'; self.out=self.root/'stage'

    def write(self,rows,fields=FIELDS):
        with self.src.open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)

    def test_numeric_status(self):
        for v in ['','  ']: self.assertEqual(metric_status(v),'missing')
        for v in ['nan','inf','-1','abc','101']: self.assertEqual(metric_status(v,100),'invalid')
        for v in ['0','100','1e1']: self.assertEqual(metric_status(v,100),'valid')
        self.assertEqual(metric_status('101'),'valid')

    def test_dst_month_hours(self):
        self.assertEqual(month_hours(3),743); self.assertEqual(month_hours(10),745)
        self.assertEqual(sum(month_hours(m) for m in range(1,9)),5831)
        self.assertEqual(sum(month_hours(m) for m in (9,10)),1465)

    def test_local_month_boundary(self):
        self.write([row(stamp='2026-02-01T00:00:00+01:00'),row(stamp='2026-01-31T23:00:00+01:00')])
        m=stage(self.src,self.out,'train')
        self.assertEqual(m['partitions']['2026-01']['rows'],1); self.assertEqual(m['partitions']['2026-02']['rows'],1)
        with (self.out/'monthly/2026-02.csv').open() as f:
            self.assertEqual(next(csv.DictReader(f))['t_1h'],'2026-01-31T23:00:00Z')

    def test_dst_repeated_local_hour(self):
        self.write([row(stamp='2026-10-25T02:00:00+02:00'),row(stamp='2026-10-25T02:00:00+01:00')])
        m=stage(self.src,self.out,'validation'); self.assertEqual(m['quality']['usable_hours'],2)
        self.assertEqual(m['quality']['duplicate_hours'],0)

    def test_duplicates_invalid_and_parity(self):
        self.write([row('2'),row('10',k='101'),row('2',stamp='2025-12-31T23:00:00Z',k='30'),
                    row('10',stamp='2026-01-01T01:00:00+01:00',q='',k='0'),
                    row('10',stamp='2026-01-01T02:00:00+01:00',state='Invalide'),
                    row('10',stamp='2026-01-01T03:00:00+01:00',q='-1',k='')])
        m=stage(self.src,self.out,'train'); q=m['quality']
        self.assertEqual((q['rows'],q['unique_hours'],q['duplicate_hours'],q['usable_hours']),(6,5,1,1))
        self.assertEqual((q['missing_q_rows'],q['invalid_q_rows'],q['missing_k_rows'],q['invalid_k_rows']),(1,1,1,1))
        with (self.out/'sorted.csv').open() as f:
            rows=list(csv.DictReader(f)); report=rank_arcs(rows)
        self.assertEqual([r['iu_ac'] for r in rows],['10']*4+['2']*2)
        for key in ('rows','unique_hours','duplicate_hours','duplicate_extra_rows','usable_hours','unusable_singleton_hours'):
            self.assertEqual(q[key],sum(r[key] for r in report['metrics']))
        self.assertEqual(q['missing_hours_observed_arcs'],sum(r['missing_hours'] for r in report['metrics']))

    def test_absent_month_and_raw_values(self):
        self.write([row(q=' 1e1 ',k='bad')]); stage(self.src,self.out,'train')
        with (self.out/'quality_by_arc_month.csv').open() as f:
            quality=list(csv.DictReader(f))
        self.assertEqual(len(quality),8); self.assertEqual(quality[1]['rows'],'0')
        self.assertEqual(quality[1]['missing_hours'],str(month_hours(2)))
        with (self.out/'sorted.csv').open() as f:
            r=next(csv.DictReader(f)); self.assertEqual((r['q'],r['k']),(' 1e1 ','bad'))

    def test_manifest_and_database(self):
        self.write([row()]); m=stage(self.src,self.out,'train')
        self.assertEqual(json.loads((self.out/'manifest.json').read_text()),m)
        self.assertEqual(m['source_sha256'],sha256_file(self.src))
        for path,metadata in m['files'].items():
            p=self.out/path; self.assertEqual(metadata['sha256'],sha256_file(p)); self.assertEqual(metadata['bytes'],p.stat().st_size)
        with sqlite3.connect(self.out/'traffic.sqlite') as conn:
            self.assertEqual(conn.execute('SELECT source_row,usable FROM traffic_raw JOIN hour_quality USING(iu_ac,t_1h,local_month)').fetchall(),[(1,1)])

    def test_monthly_union_preserves_multiplicity(self):
        from collections import Counter
        self.write([row('2'),row('2'),row('10',stamp='2026-02-01T00:00:00+01:00'),row('2',k='21')])
        m=stage(self.src,self.out,'train')
        def contents(path):
            with path.open() as f:
                return Counter(tuple(r[c] for c in FIELDS) for r in csv.DictReader(f))
        combined=Counter()
        for p in m['partitions'].values(): combined.update(contents(self.out/p['path']))
        self.assertEqual(combined,contents(self.out/'sorted.csv'))
        self.assertEqual(sum(combined.values()),4)

    def test_reject_november_in_validation(self):
        self.write([row(stamp='2026-11-01T00:00:00+01:00')])
        with self.assertRaisesRegex(ValueError,'November'): stage(self.src,self.out,'validation')
        self.assertFalse(self.out.exists()); self.assertEqual(list(self.root.glob('.fitec-stage-*')),[])

    def test_reject_validation_in_training(self):
        self.write([row(stamp='2026-09-01T00:00:00+02:00')])
        with self.assertRaises(ValueError): stage(self.src,self.out,'train')

    def test_reject_training_in_validation(self):
        self.write([row()])
        with self.assertRaises(ValueError): stage(self.src,self.out,'validation')

    def test_reject_empty_and_bad_header(self):
        self.write([])
        with self.assertRaisesRegex(ValueError,'Empty'): stage(self.src,self.out,'train')
        self.write([],fields=FIELDS[:-1])
        with self.assertRaisesRegex(ValueError,'six'): stage(self.src,self.out,'train')

    def test_reject_malformed_row(self):
        self.src.write_text(','.join(FIELDS)+'\n10,2026-01-01T00:00:00+01:00,1\n')
        with self.assertRaisesRegex(ValueError,'Malformed'): stage(self.src,self.out,'train')

    def test_reject_invalid_key(self):
        for bad in (row('010'),row(stamp='2026-01-01T00:10:00+01:00'),row(stamp='2026-01-01T00:00:00')):
            self.write([bad])
            with self.assertRaises(ValueError): stage(self.src,self.out,'train')
            self.assertFalse(self.out.exists())

    def test_no_overwrite(self):
        self.write([row()]); stage(self.src,self.out,'train'); digest=sha256_file(self.out/'manifest.json')
        with self.assertRaises(FileExistsError): stage(self.src,self.out,'train')
        self.assertEqual(sha256_file(self.out/'manifest.json'),digest)

    def test_source_mutation_refused(self):
        self.write([row()]); real=sha256_file
        def changed(path): return '0'*64 if path==self.src and changed.called else real(path)
        changed.called=False
        def wrapper(path):
            result=changed(path)
            if path==self.src: changed.called=True
            return result
        with patch('src.stage_partitions.sha256_file',side_effect=wrapper):
            with self.assertRaisesRegex(ValueError,'Source changed'): stage(self.src,self.out,'train')
        self.assertFalse(self.out.exists())

    def test_cli(self):
        self.write([row()]); r=subprocess.run([sys.executable,'-m','src.stage_partitions','--input',str(self.src),'--output',str(self.out),'--split','train'],capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr); self.assertEqual(json.loads(r.stdout)['rows'],1)


if __name__=='__main__': unittest.main()
