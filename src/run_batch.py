"""Integrate CSV staging, frozen selection, exact projections and validation.

Input provenance is an external responsibility; no November inputs are accepted.
The output directory is published only after all checks pass.
"""
import argparse
import csv
import heapq
from itertools import zip_longest
import json
from pathlib import Path
import shutil
import tempfile

from src.acquire_pilot import FIELDS
from src.select_arcs import END, START, parse, rank_arcs, sha256_file
from src.baselines import VAL_END, load_values
from src.stage_partitions import stage
from src.verify_lineage import verify_lineage, checked_rows, csv_reader
from src.compare_models import compare

ORIGINS = ('synthetic', 'external_unverified')


def write_json(path, obj):
    with path.open('x', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write('\n')


def selected_rows(path, chosen, start, end):
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv_reader(f)
        if set(reader.fieldnames) != set(FIELDS):
            raise ValueError('Unexpected staged schema')
        for key, row in checked_rows(reader, end):
            if key[1] < start:
                raise ValueError('Wrong split in staged file')
            if key[0] in chosen:
                yield key, row


def project(train, validation, dest, chosen):
    # The source files are separately sorted by (arc string, UTC hour).
    # Concatenation would violate sorting whenever there is more than one arc.
    a = selected_rows(train, chosen, START, END)
    b = selected_rows(validation, chosen, END, VAL_END)
    with dest.open('x', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for _, row in heapq.merge(a, b, key=lambda x:x[0]):
            writer.writerow(row)


def verify_projection(source, combined, chosen, start, end):
    """Independent ordered row equality for one split, including duplicates."""
    with source.open(encoding='utf-8-sig', newline='') as s, combined.open(encoding='utf-8-sig', newline='') as c:
        expected = (row for row in csv_reader(s) if parse(row)[0] in chosen)
        actual = (row for key,row in checked_rows(csv_reader(c), VAL_END, chosen)
                  if start <= key[1] < end)
        count = 0
        for x,y in zip_longest(expected, actual):
            if x != y:
                raise ValueError('Combined projection differs from staged split')
            count += 1
    return count


def check_stage(root, manifest):
    for name, metadata in manifest['files'].items():
        p = root / name
        if p.stat().st_size != metadata['bytes'] or sha256_file(p) != metadata['sha256']:
            raise ValueError('Stage manifest mismatch: ' + name)


def run_batch(train, validation, output, origin, frozen_selection=None):
    if origin not in ORIGINS:
        raise ValueError('Explicit input origin required')
    train, validation, output = map(Path, (train, validation, output))
    if train.resolve() == validation.resolve():
        raise ValueError('Separate training and validation sources required')
    if output.exists():
        raise FileExistsError(output)
    raw_hashes = {k:sha256_file(p) for k,p in [('train',train),('validation',validation)]}
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix='.fitec-batch-', dir=output.parent))
    try:
        stages = {k:stage(p,temp/k,k) for k,p in [('train',train),('validation',validation)]}
        for k,m in stages.items():
            if m['source_sha256'] != raw_hashes[k]:
                raise ValueError('Raw source changed before staging')
            check_stage(temp/k,m)
        t,v = temp/'train/sorted.csv',temp/'validation/sorted.csv'
        with t.open(encoding='utf-8',newline='') as f:
            selection = rank_arcs(csv_reader(f))
        selection.update(input_sha256=sha256_file(t),policy='train_only_open_finite_k_exclude_all_duplicates_v1')
        sel = temp/'selection.json'
        if frozen_selection is not None:
            frozen_selection = Path(frozen_selection)
            frozen_bytes = frozen_selection.read_bytes()
            if json.loads(frozen_bytes) != selection:
                raise ValueError('Recomputed training selection differs from frozen selection')
            sel.write_bytes(frozen_bytes)
        else:
            write_json(sel,selection)
        chosen = set(selection['selected_arcs'])
        if not chosen:
            raise ValueError('No eligible arc under frozen training criteria')
        combined = temp/'selected_train_validation.csv'
        project(t,v,combined,chosen)
        counts = {k:verify_projection(p,combined,chosen,a,b) for k,p,a,b in
                  [('train',t,START,END),('validation',v,END,VAL_END)]}
        arcs,proof = verify_lineage(t,combined,sel)
        with combined.open(encoding='utf-8',newline='') as f:
            values = load_values(csv_reader(f),arcs)
        report = compare(values)
        for k,p in [('train',train),('validation',validation)]:
            if sha256_file(p) != raw_hashes[k]:
                raise ValueError('Raw source changed during experiment')
            check_stage(temp/k, stages[k])
        for key,p in [('training_input_sha256',t),('input_sha256',combined),('selection_sha256',sel)]:
            if sha256_file(p) != proof[key]:
                raise ValueError('Model input changed during experiment')
        report.update(proof, input_origin=origin, real_performance_certified=False,
                      selected_projection_rows=counts)
        write_json(temp/'validation_report.json',report)
        manifest = {'policy':'integrated_validation_batch_v1', 'input_origin':origin,
                    'source_authenticity_verified':False, 'source_completeness_verified':False,
                    'november_evaluated':False,'raw_sha256':raw_hashes,
                    'selected_arcs':arcs,'selection_shortfall':selection['shortfall'],
                    'selected_projection_rows':counts,
                    'files':{str(p.relative_to(temp)):{'bytes':p.stat().st_size,'sha256':sha256_file(p)}
                             for p in sorted(temp.rglob('*')) if p.is_file()}}
        write_json(temp/'batch_manifest.json',manifest)
        if output.exists(): raise FileExistsError(output)
        temp.rename(output)
        return manifest
    finally:
        if temp.exists(): shutil.rmtree(temp)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('train','validation','output'):
        p.add_argument('--'+name,required=True,type=Path)
    p.add_argument('--origin',required=True,choices=ORIGINS)
    p.add_argument('--frozen-selection',type=Path)
    a=p.parse_args()
    m=run_batch(a.train,a.validation,a.output,a.origin,a.frozen_selection)
    print(json.dumps({k:m[k] for k in ('input_origin','selected_arcs','selection_shortfall','selected_projection_rows','november_evaluated')},indent=2))

if __name__=='__main__': main()
