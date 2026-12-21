"""Reconcile official bounded CSV exports for the frozen training inventory.

Counts are recorded observations of the API console, not independently signed
upstream evidence. Preserve raw rows and reject wrong periods or candidate IDs.
"""
import argparse
import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from src.acquire_pilot import FIELDS, iso
from src.select_arcs import PARIS, parse, sha256_file, usable
from src.train_acquisition_plan import inventory


def reconcile(directory, output):
    directory, output = Path(directory), Path(output)
    if output.exists():
        raise FileExistsError(output)
    ip, mp = directory/'inventory.csv', directory/'export_manifest.json'
    ih, mh = sha256_file(ip), sha256_file(mp)
    arcs = set(inventory(ip))
    manifest = json.loads(mp.read_text(encoding='utf-8'))
    if manifest['inventory_sha256'] != ih:
        raise ValueError('Inventory hash mismatch')
    items = manifest['partitions']
    if [p['month'] for p in items] != list(range(1,9)):
        raise ValueError('Exactly January through August required in order')
    output.parent.mkdir(parents=True, exist_ok=True)
    reports = []
    with TemporaryDirectory(dir=output.parent) as tmp:
        folder = Path(tmp)/'result'; folder.mkdir()
        dest = folder/'train.csv'
        with dest.open('x',encoding='utf-8',newline='') as target:
            writer=csv.DictWriter(target,fieldnames=FIELDS); writer.writeheader()
            for item in items:
                month=item['month']; name=f'ParisData_120arcs_2026-{month:02}.csv'
                # The fixed names are the actual acquisition naming convention.
                if item['file'] != name:
                    raise ValueError('Unexpected partition filename')
                p=directory/name
                start=datetime(2026,month,1,tzinfo=PARIS).astimezone(timezone.utc)
                end=datetime(2026,month+1,1,tzinfo=PARIS).astimezone(timezone.utc)
                if (item['start_utc'],item['end_utc_exclusive']) != (iso(start),iso(end)):
                    raise ValueError('Partition bounds mismatch')
                count=item['api_total_count']
                if type(count) is not int or count < 0 or item['api_status']!='200 OK':
                    raise ValueError('Missing successful source count')
                if sha256_file(p)!=item['sha256'] or p.stat().st_size!=item['bytes']:
                    raise ValueError('Partition hash/size mismatch')
                keys=Counter(); good=Counter(); state=Counter(); row_count=0; observed=set()
                with p.open(encoding='utf-8-sig',newline='') as f:
                    reader=csv.DictReader(f,delimiter=';',strict=True)
                    if len(reader.fieldnames or [])!=len(FIELDS) or set(reader.fieldnames)!=set(FIELDS):
                        raise ValueError('Invalid acquisition CSV schema')
                    for row in reader:
                        if None in row or any(v is None for v in row.values()):raise ValueError('Malformed CSV row')
                        arc, stamp=parse(row)
                        if arc not in arcs or not start<=stamp<end:
                            raise ValueError('Unexpected arc or timestamp outside partition')
                        key=(arc,stamp);keys[key]+=1;good[key]+=usable(row);observed.add(arc);state[row['etat_barre']]+=1
                        writer.writerow({**row,'t_1h':iso(stamp)});row_count+=1
                if row_count!=count or sha256_file(p)!=item['sha256']:
                    raise ValueError('Source count mismatch or file changed')
                expect=int((end-start).total_seconds()//3600)*len(arcs)
                dup=sum(n>1 for n in keys.values()); usable_count=sum(n==1 and good[k]==1 for k,n in keys.items())
                reports.append({'month':month,'sha256':item['sha256'],'source_reported_rows':count,'rows':row_count,'unique_hours':len(keys),'duplicate_arc_hours':dup,'duplicate_extra_rows':row_count-len(keys),'expected_arc_hours':expect,'missing_arc_hours':expect-len(keys),'usable_unique_hours':usable_count,'observed_arcs':len(observed),'absent_candidates':sorted(arcs-observed),'sensor_state_counts':dict(state)})
        if sha256_file(ip)!=ih or sha256_file(mp)!=mh:
            raise ValueError('Inventory or manifest modified')
        fields=['rows','unique_hours','duplicate_arc_hours','duplicate_extra_rows','expected_arc_hours','missing_arc_hours','usable_unique_hours']
        report={k:sum(r[k] for r in reports) for k in fields}
        if not report['rows']:raise ValueError('All exports empty')
        report.update({'inventory_sha256':ih,'export_manifest_sha256':mh,'train_sha256':sha256_file(dest),'candidate_count':len(arcs),'months':reports,'source_counts_match':True,'limitations':['Counts and URLs supplied by observed API console; no raw HTTP headers or cryptographic source attestations.','Restricted first-day candidate set; no Paris-wide inference.','No validation or test access.']})
        (folder/'reconciliation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        if output.exists():raise FileExistsError(output)
        folder.rename(output)
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--directory',required=True,type=Path);p.add_argument('--output',required=True,type=Path);a=p.parse_args()
    r=reconcile(a.directory,a.output);print(f"Reconciled {r['rows']} rows; missing arc-hours={r['missing_arc_hours']}; candidates={r['candidate_count']}")

if __name__=='__main__':main()
