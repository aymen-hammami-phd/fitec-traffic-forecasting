"""Stage a single training or validation CSV, without opening November.

Preserves all raw rows and textual measurements; canonicalizes only timestamps.
SQLite and CSV use only Python's standard library. Input authenticity is external.
"""
import argparse
import csv
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import shutil
import sqlite3
import tempfile

from src.acquire_pilot import FIELDS, iso
from src.select_arcs import START, END, PARIS, parse, sha256_file
from src.baselines import VAL_END

SCHEMA = Path(__file__).resolve().parents[1] / 'sql' / 'staging.sql'
SPLITS = {'train': (START, END, range(1, 9)), 'validation': (END, VAL_END, range(9, 11))}
METRICS = ('rows','unique_hours','duplicate_hours','duplicate_extra_rows','usable_hours',
           'unusable_singleton_hours','missing_q_rows','invalid_q_rows','missing_k_rows','invalid_k_rows')
POLICY = 'local_month_partition_preserve_all_rows_utc_v1'


def metric_status(value, maximum=None):
    if not value.strip():
        return 'missing'
    try:
        v = float(value)
    except (ValueError, OverflowError):
        return 'invalid'
    return 'valid' if math.isfinite(v) and v >= 0 and (maximum is None or v <= maximum) else 'invalid'


def month_hours(month):
    start = datetime(2026,month,1,tzinfo=PARIS).astimezone(timezone.utc)
    end = datetime(2026 + (month==12),month%12+1,1,tzinfo=PARIS).astimezone(timezone.utc)
    return int((end-start).total_seconds() // 3600)


def insert_rows(conn, source, start, end):
    count = 0
    batch = []
    with source.open(encoding='utf-8-sig',newline='') as f:
        reader = csv.DictReader(f,strict=True)
        headers = reader.fieldnames or []
        if len(headers)!=len(FIELDS) or set(headers)!=set(FIELDS):
            raise ValueError('Expected exactly the six documented acquisition fields')
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError('Malformed CSV row')
            arc, stamp = parse(row)
            if not start <= stamp < end:
                raise ValueError('Row outside requested split; November is sealed')
            count += 1
            batch.append((count,arc,iso(stamp),stamp.astimezone(PARIS).strftime('%Y-%m'),
                          row['q'],row['k'],row['etat_trafic'],row['etat_barre'],
                          metric_status(row['q']),metric_status(row['k'],100)))
            if len(batch)>=10000:
                conn.executemany('INSERT INTO traffic_raw VALUES (?,?,?,?,?,?,?,?,?,?)',batch)
                batch.clear()
    conn.executemany('INSERT INTO traffic_raw VALUES (?,?,?,?,?,?,?,?,?,?)',batch)
    if not count:
        raise ValueError('Empty acquisition is not a successful stage')
    return count


def export_csv(conn, path, month=None):
    columns = ','.join(FIELDS)
    query = f'SELECT {columns} FROM traffic_raw'
    params = ()
    if month is not None:
        query += ' WHERE local_month=?'
        params = (month,)
    query += ' ORDER BY iu_ac COLLATE BINARY,t_1h,source_row'
    count = 0
    with path.open('x',encoding='utf-8',newline='') as f:
        w=csv.writer(f); w.writerow(FIELDS)
        for row in conn.execute(query,params):
            w.writerow(row); count += 1
    return count


def export_quality(conn, path, months):
    observed = conn.execute('SELECT DISTINCT iu_ac FROM traffic_raw ORDER BY iu_ac COLLATE BINARY').fetchall()
    query = 'SELECT iu_ac,local_month,' + ','.join(METRICS) + ' FROM monthly_quality'
    data = {(r[0],r[1]):r[2:] for r in conn.execute(query)}
    total = dict.fromkeys(METRICS,0)
    with path.open('x',encoding='utf-8',newline='') as f:
        w=csv.writer(f)
        w.writerow(('iu_ac','local_month','expected_hours',*METRICS,'missing_hours','usable_coverage'))
        for (arc,) in observed:
            for m in months:
                month=f'2026-{m:02d}'; expected=month_hours(m)
                values=data.get((arc,month),(0,)*len(METRICS))
                for name,value in zip(METRICS,values): total[name]+=value
                missing=expected-values[1]
                if missing<0: raise AssertionError('Excess distinct hours')
                w.writerow((arc,month,expected,*values,missing,values[4]/expected))
    expected=len(observed)*sum(month_hours(m) for m in months)
    return dict(total,observed_arcs=len(observed),expected_hours_observed_arcs=expected,
                missing_hours_observed_arcs=expected-total['unique_hours'],
                usable_coverage_observed_arcs=total['usable_hours']/expected)


def stage(source: Path, output: Path, split: str):
    start,end,months=SPLITS[split]
    if output.exists(): raise FileExistsError(output)
    digest=sha256_file(source)
    output.parent.mkdir(parents=True,exist_ok=True)
    temp=Path(tempfile.mkdtemp(prefix='.fitec-stage-',dir=output.parent))
    try:
        db=temp/'traffic.sqlite'; conn=sqlite3.connect(db)
        try:
            conn.executescript(SCHEMA.read_text(encoding='utf-8'))
            with conn:
                count=insert_rows(conn,source,start,end)
            if conn.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
                raise ValueError('SQLite integrity check failed')
            if export_csv(conn,temp/'sorted.csv')!=count: raise AssertionError('Sorted export count mismatch')
            partitions={}
            (temp/'monthly').mkdir()
            for m in months:
                month=f'2026-{m:02d}'; path=temp/'monthly'/f'{month}.csv'
                partitions[month]={'path':str(path.relative_to(temp)), 'rows':export_csv(conn,path,month),
                                   'expected_hours_per_observed_arc':month_hours(m)}
            report=export_quality(conn,temp/'quality_by_arc_month.csv',months)
            if sum(p['rows'] for p in partitions.values())!=count or report['rows']!=count:
                raise AssertionError('Partition or SQL quality count mismatch')
        finally:
            conn.close()
        if sha256_file(source)!=digest: raise ValueError('Source changed during staging')
        files={str(p.relative_to(temp)): {'sha256':sha256_file(p),'bytes':p.stat().st_size}
               for p in sorted(temp.rglob('*')) if p.is_file()}
        manifest={'policy':POLICY,'split':split,'start_utc':iso(start),'end_utc_exclusive':iso(end),
                  'source_sha256':digest,'schema_sha256':sha256_file(SCHEMA),'sqlite_version':sqlite3.sqlite_version,
                  'rows':count,'partitions':partitions,'quality':report,'files':files,
                  'limitations':['Source authenticity and completeness are not verified by staging.',
                  'Coverage denominator includes observed arcs only; never-seen candidates need an independent inventory.',
                  'All duplicate groups retained; no imputation or model fitting performed.']}
        (temp/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
        if output.exists(): raise FileExistsError(output)
        temp.rename(output)
        return manifest
    finally:
        if temp.exists(): shutil.rmtree(temp)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--split',choices=SPLITS,required=True)
    a=p.parse_args()
    result=stage(a.input,a.output,a.split)
    print(json.dumps({'split':result['split'],'rows':result['rows'],'quality':result['quality']},indent=2))


if __name__=='__main__': main()
