"""Rebuild preregistered history from previously reconciled CSVs, without test access.
Requires exact hashes recorded before November. Stable sort preserves duplicates.
"""
import argparse
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from src.holdout import ROOT, verify_freeze, BATCH, VAL_END
from src.select_arcs import START, END, parse, sha256_file
from src.acquire_pilot import FIELDS, iso
from src.run_batch import write_json

FREEZE_SHA = '41ad7dbd6cb53bf3e44c89dade263f088138a6dd400faf73b3a1b19a6f549513'

def sorted_rows(path, start, end):
    with Path(path).open(encoding='utf-8-sig',newline='') as h:
        reader=csv.DictReader(h,strict=True)
        if tuple(reader.fieldnames or ())!=FIELDS: raise ValueError('Wrong canonical schema')
        rows=[]
        for row in reader:
            if None in row or any(v is None for v in row.values()): raise ValueError('Malformed row')
            a,t=parse(row)
            if not start<=t<end: raise ValueError('Split violation')
            rows.append((a,iso(t),row['q'],row['k'],row['etat_trafic'],row['etat_barre']))
    rows.sort(key=lambda r:r[:2])
    return rows

def write_rows(path, rows):
    with path.open('x',encoding='utf-8',newline='') as h:
        w=csv.writer(h); w.writerow(FIELDS); w.writerows(rows)

def check_hash(path, digest):
    if sha256_file(path)!=digest: raise ValueError('Frozen hash mismatch: '+str(path))

def reconstruct(train, validation, output):
    train,validation,output=map(Path,(train,validation,output))
    if output.exists(): raise FileExistsError(output)
    f=verify_freeze(ROOT/'evidence/november_freeze_v1.json',FREEZE_SHA)
    b=json.loads((ROOT/BATCH).read_text()); raw=b['raw_sha256']
    for key,p in [('train',train),('validation',validation)]: check_hash(p,raw[key])
    output.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        d=Path(temp)/'result'; d.mkdir()
        tr=sorted_rows(train,START,END); va=sorted_rows(validation,END,VAL_END)
        t=d/'training_sorted.csv'; v=Path(temp)/'validation_sorted.csv'; h=d/'selected_train_validation.csv'
        write_rows(t,tr); write_rows(v,va)
        check_hash(t,f['training_source_sha256']); check_hash(v,b['files']['validation/sorted.csv']['sha256'])
        chosen=set(f['arcs']); st=[r for r in tr if r[0] in chosen]; sv=[r for r in va if r[0] in chosen]
        counts={'train':len(st),'validation':len(sv)}
        if counts!=b['selected_projection_rows']: raise ValueError('Projection counts differ')
        write_rows(h,sorted(st+sv,key=lambda r:r[:2])); check_hash(h,f['history_sha256'])
        for key,p in [('train',train),('validation',validation)]: check_hash(p,raw[key])
        verify_freeze(ROOT/'evidence/november_freeze_v1.json',FREEZE_SHA)
        report={'status':'exact_history_reconstructed','freeze_sha256':FREEZE_SHA,'raw_hashes':raw,'reconciled_rows':{'train':len(tr),'validation':len(va)},'projection_rows':counts,'november_accessed':False,'model_fit':False,'method':'stable Python sort; exact frozen byte hashes, not a new SQL or model run','files':{x.name:{'sha256':sha256_file(x),'bytes':x.stat().st_size} for x in d.iterdir()}}
        write_json(d/'reconstruction.json',report)
        if output.exists(): raise FileExistsError(output)
        d.rename(output)
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('train','validation','output'): p.add_argument('--'+arg,type=Path,required=True)
    a=p.parse_args(); print(json.dumps(reconstruct(a.train,a.validation,a.output),indent=2))
