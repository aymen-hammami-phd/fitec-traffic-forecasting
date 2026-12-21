"""Plan and reconcile all training arc-month snapshots without opening validation/test.

The candidate inventory must be independently sourced and frozen. No network
requests are made here. A completed plan is not a certificate of source truth.
"""
import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
import tempfile
from src.acquire_pilot import BASE, FIELDS, audit, iso, params_for, utc
from src.select_arcs import PARIS, sha256_file


def inventory(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f, strict=True)
        if reader.fieldnames != ['iu_ac']:
            raise ValueError('Inventory must have exactly the iu_ac column')
        arcs = []
        for row in reader:
            a = row['iu_ac']
            if None in row or a is None or not a.isascii() or not a.isdigit() or str(int(a)) != a:
                raise ValueError('Invalid arc ID')
            arcs.append(a)
    if not arcs or len(arcs) != len(set(arcs)):
        raise ValueError('Empty or duplicate inventory')
    return sorted(arcs)


def build_plan(path, provenance):
    if not provenance.strip():
        raise ValueError('Inventory provenance required')
    digest = sha256_file(path)
    arcs = inventory(path)
    if sha256_file(path) != digest:
        raise ValueError('Inventory changed')
    tasks = []
    for month in range(1, 9):
        start = datetime(2026, month, 1, tzinfo=PARIS).astimezone(timezone.utc)
        end = datetime(2026, month+1, 1, tzinfo=PARIS).astimezone(timezone.utc)
        for arc in arcs:
            tasks.append(dict(key=f'2026-{month:02d}/arc_{arc}', arc=arc, start=iso(start), end=iso(end), expected_hours=int((end-start).total_seconds()//3600)))
    return dict(policy='training_arc_month_v1', inventory_sha256=digest, inventory_provenance=provenance,
                candidate_count=len(arcs), task_count=len(tasks), expected_arc_hours=sum(t['expected_hours'] for t in tasks), tasks=tasks)


def reconcile(inventory_path, plan_path, snapshots, output):
    plan_hash = sha256_file(plan_path)
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    if plan != build_plan(inventory_path, plan['inventory_provenance']):
        raise ValueError('Plan differs from frozen inventory and training calendar')
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    reports = []
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        folder = Path(tmp)/'result'; folder.mkdir()
        projected = folder/'train.csv'
        with projected.open('x',encoding='utf-8',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=FIELDS); writer.writeheader()
            for task in plan['tasks']:
                directory=snapshots/task['key']
                manifest_path=directory/'manifest.json'; raw=directory/'records.json'
                if not manifest_path.is_file() or not raw.is_file():
                    raise ValueError(f"Missing snapshot: {task['key']}")
                mh=sha256_file(manifest_path); rh=sha256_file(raw)
                m=json.loads(manifest_path.read_text(encoding='utf-8'))
                if (m['source'],m['arc'],m['start_utc'],m['end_utc_exclusive'],m['sha256_records_json']) != (BASE,task['arc'],task['start'],task['end'],rh):
                    raise ValueError(f"Snapshot identity/hash mismatch: {task['key']}")
                start,end=utc(task['start']),utc(task['end'])
                utc(m['retrieved_at_utc'])
                rows=json.loads(raw.read_text(encoding='utf-8'))
                if not isinstance(rows,list): raise ValueError('Expected JSON row list')
                report=audit(rows,task['arc'],start,end)
                if report!=m['audit']: raise ValueError('Audit mismatch')
                queries=m['queries']
                if not queries or queries[0]!=params_for(task['arc'],start,end,0): raise ValueError('First query mismatch')
                # Offsets are actual page lengths, not assumed to be 100.
                offsets=[]
                for query in queries:
                    offset=query['offset']
                    if type(offset) is not int or offset<0 or query!=params_for(task['arc'],start,end,offset): raise ValueError('Query mismatch')
                    offsets.append(offset)
                if any(not 0<b-a<=100 for a,b in zip(offsets,offsets[1:])) or not 0<=len(rows)-offsets[-1]<=100 or (rows and offsets[-1]>=len(rows)):
                    raise ValueError('Pagination offsets inconsistent')
                if sha256_file(raw)!=rh or sha256_file(manifest_path)!=mh: raise ValueError('Snapshot changed')
                for row in rows:
                    writer.writerow({k:row[k] for k in FIELDS})
                reports.append(dict(key=task['key'],raw_sha256=rh,manifest_sha256=mh,rows=len(rows),missing_hours=report['missing_hours'],duplicate_rows=report['duplicate_rows']))
        if sha256_file(plan_path)!=plan_hash or sha256_file(inventory_path)!=plan['inventory_sha256']: raise ValueError('Plan/inventory changed')
        result=dict(plan_sha256=plan_hash,inventory_sha256=plan['inventory_sha256'],candidate_count=plan['candidate_count'],tasks_verified=len(reports),expected_arc_hours=plan['expected_arc_hours'],rows=sum(r['rows'] for r in reports),empty_tasks=sum(r['rows']==0 for r in reports),missing_hours=sum(r['missing_hours'] for r in reports),duplicate_rows=sum(r['duplicate_rows'] for r in reports),train_sha256=sha256_file(projected),snapshots=reports,limitations=['Local identity and audit verification only; source completeness and authenticity require independent evidence.','Zero-row snapshots are retained in the reconciliation report. Never-seen candidates are not counted by downstream observed-arc staging.','No validation or test access; no model fitting.'])
        if not result['rows']: raise ValueError('All snapshots empty')
        (folder/'manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        if output.exists(): raise FileExistsError(output)
        folder.rename(output)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__); sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('plan'); p.add_argument('--inventory',type=Path,required=True); p.add_argument('--provenance',required=True); p.add_argument('--output',type=Path,required=True)
    p=sub.add_parser('reconcile')
    for name in ('inventory','plan','snapshots','output'): p.add_argument('--'+name,type=Path,required=True)
    a=parser.parse_args()
    if a.command=='plan':
        result=build_plan(a.inventory,a.provenance)
        with a.output.open('x',encoding='utf-8') as f: json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
        print(f"Planned {result['task_count']} tasks; no acquisition performed")
    else:
        result=reconcile(a.inventory,a.plan,a.snapshots,a.output); print(f"Verified {result['tasks_verified']} snapshots; {result['rows']} rows")

if __name__=='__main__': main()
