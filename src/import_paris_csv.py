"""Verify a Paris Data CSV pilot and project it into the existing staging schema.

The raw export stays outside the code archive. Hash agreement proves byte identity,
not independent source authenticity or completeness outside the requested interval.
"""
import argparse
import csv
import json
from collections import Counter
from datetime import timedelta
from pathlib import Path
from statistics import mean, median
import tempfile
from src.acquire_pilot import FIELDS, utc, iso
from src.select_arcs import parse, sha256_file, START, END
from src.stage_partitions import metric_status

EXPORT_FIELDS = set(FIELDS) | {'libelle', 'date_fin'}


def inspect(source, expected_sha, arc, start, end):
    if sha256_file(source) != expected_sha:
        raise ValueError('Raw SHA-256 mismatch')
    if not START <= start < end <= END or (end-start)>timedelta(days=31):
        raise ValueError('Pilot must be within training, at most 31 days')
    if any(t.minute or t.second or t.microsecond for t in (start,end)):
        raise ValueError('UTC hour alignment required')
    rows=[]; stamps=Counter(); labels=Counter(); states=Counter(); dates=Counter()
    with source.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f,delimiter=';',strict=True)
        if set(reader.fieldnames or [])!=EXPORT_FIELDS or len(reader.fieldnames)!=len(EXPORT_FIELDS):
            raise ValueError('Unexpected Paris Data export schema')
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError('Malformed export row')
            a,t=parse(row)
            if a!=arc or not start<=t<end:
                raise ValueError('Unexpected arc or timestamp')
            stamps[t]+=1; labels[row['libelle']]+=1; states[row['etat_barre']]+=1; dates[row['date_fin']]+=1
            rows.append(dict(row,t_1h=iso(t)))
    if not rows: raise ValueError('Empty export')
    if sha256_file(source)!=expected_sha: raise ValueError('Source changed')
    expected=int((end-start)/timedelta(hours=1))
    quality={field:dict(Counter(metric_status(r[field],100 if field=='k' else None) for r in rows)) for field in ('q','k')}
    valid_k=[r for r in rows if stamps[utc(r['t_1h'])]==1 and r['etat_barre']=='Ouvert' and metric_status(r['k'],100)=='valid']
    paired=[r for r in valid_k if metric_status(r['q'])=='valid']
    def stats(field):
        vals=[float(r[field]) for r in paired]
        return dict(n=len(vals),min=min(vals),max=max(vals),mean=mean(vals),median=median(vals)) if vals else {'n':0}
    report=dict(raw_sha256=expected_sha,arc=arc,start_utc=iso(start),end_utc_exclusive=iso(end),rows=len(rows),expected_hours=expected,unique_hours=len(stamps),missing_hours=expected-len(stamps),duplicate_hours=sum(n>1 for n in stamps.values()),duplicate_extra_rows=sum(n-1 for n in stamps.values()),usable_occupancy_hours=len(valid_k),usable_paired_hours=len(paired),paired_coverage=len(paired)/expected,quality=quality,arc_states=dict(states),labels=dict(labels),date_fin_metadata=dict(dates),paired_descriptive_statistics={f:stats(f) for f in ('q','k')},excluded_paired_timestamps=[r['t_1h'] for r in rows if r not in paired],limitations=['Single externally acquired training pilot; not representative of Paris.','Hash match does not prove upstream authenticity.','date_fin retained in raw metadata, not used as a validity filter.','No model fitting, no historical availability timestamps, no November.'])
    return rows,report


def convert(source, output, expected_sha, arc, start, end):
    if output.exists(): raise FileExistsError(output)
    rows,report=inspect(source,expected_sha,arc,start,end)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        folder=Path(tmp)/'result'; folder.mkdir()
        projected=folder/'projected.csv'
        with projected.open('x',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=FIELDS,extrasaction='ignore'); w.writeheader(); w.writerows(rows)
        report['projected_sha256']=sha256_file(projected)
        (folder/'audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        if output.exists(): raise FileExistsError(output)
        folder.rename(output)
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('input','output'): p.add_argument('--'+key,type=Path,required=True)
    for key in ('sha256','arc','start','end'): p.add_argument('--'+key,required=True)
    a=p.parse_args(); print(json.dumps(convert(a.input,a.output,a.sha256,a.arc,utc(a.start),utc(a.end)),ensure_ascii=False,indent=2))

if __name__=='__main__': main()
