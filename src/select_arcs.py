"""Deterministically rank candidate arcs using training-period quality only.

Input CSV must be sorted by (canonical decimal arc ID lexicographically,
UTC timestamp chronologically). Duplicate arc-hours are excluded entirely.
Only open arc-hours with finite occupancy in [0,100] count as usable.
"""
import argparse
import csv
import hashlib
import json
import math
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path
from zoneinfo import ZoneInfo
from src.acquire_pilot import utc, iso

PARIS = ZoneInfo('Europe/Paris')
START = datetime(2026,1,1,tzinfo=PARIS).astimezone(timezone.utc)
END = datetime(2026,9,1,tzinfo=PARIS).astimezone(timezone.utc)
REQUIRED = {'iu_ac','t_1h','k','etat_barre'}


def parse(row):
    if not REQUIRED.issubset(row):
        raise ValueError('Missing required training field')
    arc = str(row['iu_ac'])
    if not arc.isascii() or not arc.isdigit() or str(int(arc)) != arc:
        raise ValueError('Arc ID must be canonical nonnegative decimal')
    stamp = utc(row['t_1h'])
    if stamp.minute or stamp.second or stamp.microsecond:
        raise ValueError('Timestamp must be aligned to UTC hours')
    return arc, stamp


def usable(row):
    try:
        value = row['k']
        if isinstance(value, bool):
            return False
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return False
    return math.isfinite(value) and 0 <= value <= 100 and row['etat_barre'] == 'Ouvert'


def rank_arcs(rows, start=START, end=END, n=100, min_coverage=.90):
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError('Timezone-aware bounds required')
    start,end=start.astimezone(timezone.utc),end.astimezone(timezone.utc)
    if any(t.minute or t.second or t.microsecond for t in (start,end)) or end <= start:
        raise ValueError('Invalid hourly interval')
    if type(n) is not int or n <= 0 or not 0 <= min_coverage <= 1:
        raise ValueError('Invalid selection parameters')
    expected = int((end-start).total_seconds() // 3600)
    previous = None
    metrics = []
    def checked():
        nonlocal previous
        for row in rows:
            key = parse(row)
            if not start <= key[1] < end:
                raise ValueError('Non-training observation: refuse selection')
            if previous is not None and key < previous:
                raise ValueError('Input not sorted by arc string and UTC hour')
            previous = key
            yield key,row
    for arc, group in groupby(checked(), key=lambda item:item[0][0]):
        counts = dict(arc=arc, rows=0, unique_hours=0, duplicate_hours=0, duplicate_extra_rows=0, usable_hours=0, unusable_singleton_hours=0)
        for _,hour_rows in groupby(group,key=lambda item:item[0][1]):
            count = 0
            valid = False
            for _, row in hour_rows:
                count += 1
                if count == 1: valid = usable(row)
            counts['rows'] += count
            counts['unique_hours'] += 1
            if count > 1:
                counts['duplicate_hours'] += 1
                counts['duplicate_extra_rows'] += count-1
            elif valid:
                counts['usable_hours'] += 1
            else:
                counts['unusable_singleton_hours'] += 1
        counts['missing_hours'] = expected-counts['unique_hours']
        counts['usable_coverage'] = counts['usable_hours']/expected
        metrics.append(counts)
    metrics.sort(key=lambda m:(-m['usable_hours'], m['arc']))
    chosen = [m['arc'] for m in metrics if m['usable_coverage'] >= min_coverage and m['usable_hours'] > 0][:n]
    return {'train_start_utc':iso(start),'train_end_utc_exclusive':iso(end),'expected_hours_per_arc':expected,'requested_arcs':n,'min_usable_coverage':min_coverage,'candidates':len(metrics),'selected_arcs':chosen,'shortfall':n-len(chosen),'metrics':metrics}


def sha256_file(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--n',type=int,default=100)
    p.add_argument('--min-coverage',type=float,default=.90)
    a=p.parse_args()
    if a.output.exists(): raise FileExistsError(a.output)
    digest=sha256_file(a.input)
    with a.input.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        headers=reader.fieldnames or []
        if not REQUIRED.issubset(headers) or len(headers)!=len(set(headers)):
            raise ValueError('Missing or duplicated CSV headers')
        result=rank_arcs(reader,n=a.n,min_coverage=a.min_coverage)
    if sha256_file(a.input) != digest: raise ValueError('Input changed during processing')
    result['input_sha256']=digest
    result['policy']='train_only_open_finite_k_exclude_all_duplicates_v1'
    with a.output.open('x',encoding='utf-8') as f: json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
    print(f"Selected {len(result['selected_arcs'])}/{a.n}; candidates={result['candidates']}")


if __name__ == '__main__': main()
