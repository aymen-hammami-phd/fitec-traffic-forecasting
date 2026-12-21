"""Reconcile returned validation CSVs against frozen plan, without test data."""
import argparse,csv,json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from src.training_eda import validation_plan
from src.select_arcs import parse,usable,sha256_file
from src.acquire_pilot import FIELDS,iso,utc

def audit(directory,selection,technical_archive,output):
    directory,selection,technical_archive,output=map(Path,(directory,selection,technical_archive,output))
    if output.exists(): raise FileExistsError(output)
    plan=validation_plan(selection)
    if json.loads((directory/'plan.json').read_text())!=plan: raise ValueError('Returned plan differs')
    mp=directory/'manifeste_validation.json'; manifest=json.loads(mp.read_text()); mh=sha256_file(mp)
    if manifest['selection_sha256']!=plan['selection_sha256'] or manifest['technical_archive_v12_sha256']!=sha256_file(technical_archive): raise ValueError('Source version mismatch')
    if manifest['license']!='ODbL' or [p['month'] for p in manifest['partitions']]!=[9,10]: raise ValueError('Wrong partitions or license')
    arcs=set(plan['arcs']); reports=[]
    output.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        folder=Path(tmp)/'audit';folder.mkdir();dest=folder/'validation.csv'
        with dest.open('x',encoding='utf-8',newline='') as h:
            writer=csv.DictWriter(h,fieldnames=FIELDS);writer.writeheader()
            for p,m in zip(plan['partitions'],manifest['partitions']):
                name=p['file'];countname=f"count_{p['month']:02}.json"
                if any(p[k]!=m[k] for k in ('month','start_utc','end_utc_exclusive')):raise ValueError('Partition bounds mismatch')
                if set(m['files'])!={name,countname}:raise ValueError('Unexpected files')
                for n,url in ((name,p['export_url']),(countname,p['count_url'])):
                    meta=m['files'][n];f=directory/n
                    if meta['http']!=200 or meta['url']!=url or meta['sha256']!=sha256_file(f) or meta['bytes']!=f.stat().st_size:raise ValueError('File evidence mismatch: '+n)
                count=json.loads((directory/countname).read_text())['total_count']
                if type(count) is not int or count<0:raise ValueError('Invalid source count')
                keys=Counter();good=Counter();states=Counter();observed=set();n=0
                start,end=utc(p['start_utc']),utc(p['end_utc_exclusive'])
                with (directory/name).open(encoding='utf-8-sig',newline='') as f:
                    reader=csv.DictReader(f,delimiter=';',strict=True)
                    if len(reader.fieldnames or [])!=len(FIELDS) or set(reader.fieldnames)!=set(FIELDS):raise ValueError('Invalid schema')
                    for row in reader:
                        if None in row or any(v is None for v in row.values()):raise ValueError('Malformed row')
                        key=parse(row);a,t=key
                        if a not in arcs or not start<=t<end:raise ValueError('Unexpected arc or time')
                        keys[key]+=1;good[key]+=usable(row);states[row['etat_barre']]+=1;observed.add(a);n+=1
                        writer.writerow({**row,'t_1h':iso(t)})
                r={'month':p['month'],'rows':n,'api_count':count,'expected_keys':p['expected_arc_hours'],'present_keys':len(keys),'missing_keys':p['expected_arc_hours']-len(keys),'duplicate_extra_rows':n-len(keys),'usable_occupancy':sum(v==1 and good[k]==1 for k,v in keys.items()),'status_counts':dict(states)}
                r['present_unusable']=r['present_keys']-r['usable_occupancy']
                if n!=count or any(m[k]!=v for k,v in r.items()):raise ValueError('Recomputed counts differ')
                for filename in (name,countname):
                    if sha256_file(directory/filename)!=m['files'][filename]['sha256']:raise ValueError('Source changed')
                r['absent_arcs']=sorted(arcs-observed);reports.append(r)
        if sha256_file(mp)!=mh or sha256_file(selection)!=plan['selection_sha256']:raise ValueError('Manifest or selection changed')
        result={'status':'local_integrity_and_recorded_source_counts_verified','source_authenticity_independently_verified':False,'selection_sha256':plan['selection_sha256'],'manifest_sha256':mh,'validation_sha256':sha256_file(dest),'partitions':reports}
        for k in ('rows','expected_keys','present_keys','missing_keys','duplicate_extra_rows','usable_occupancy','present_unusable'):result[k]=sum(r[k] for r in reports)
        (folder/'validation_import_report.json').write_text(json.dumps(result,indent=2)+'\n')
        if output.exists():raise FileExistsError(output)
        folder.rename(output)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('directory','selection','technical-archive','output'):p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args();print(json.dumps(audit(a.directory,a.selection,a.technical_archive,a.output),indent=2))
