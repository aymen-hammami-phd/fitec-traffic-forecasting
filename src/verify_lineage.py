"""Verify frozen training selection and exact selected training projection.

Checks normalized timestamp and all CSV fields, including duplicate row
multiplicity. Does not establish completeness/authenticity of the source.
"""
import csv
from collections import Counter
from itertools import groupby, zip_longest
from pathlib import Path
import json
from src.select_arcs import START, END, REQUIRED, parse, rank_arcs, sha256_file
from src.baselines import VAL_END, selection_ids
from src.acquire_pilot import iso


def csv_reader(handle):
    reader = csv.DictReader(handle)
    headers = reader.fieldnames or []
    if not REQUIRED.issubset(headers) or len(headers) != len(set(headers)):
        raise ValueError('Missing or duplicated CSV headers')
    return reader


def checked_rows(reader, end, selected=None):
    previous = None
    for row in reader:
        if None in row or any(v is None for v in row.values()):
            raise ValueError('Malformed CSV row')
        key = parse(row)
        if not START <= key[1] < end:
            raise ValueError('Row outside authorized interval; November is sealed')
        if selected is not None and key[0] not in selected:
            raise ValueError('Unselected arc in evaluation input')
        if previous is not None and key < previous:
            raise ValueError('Input not sorted by arc and UTC hour')
        previous = key
        yield key, row


def grouped(rows, headers):
    for key, group in groupby(rows, key=lambda x:x[0]):
        yield key, Counter(tuple(iso(key[1]) if col == 't_1h' else row[col]
                                for col in headers) for _, row in group)


def verify_lineage(training_source: Path, input_path: Path, selection_path: Path):
    """Return verified arc IDs and provenance hashes; fail on any discrepancy."""
    paths = {'training_input_sha256':training_source, 'input_sha256':input_path,
             'selection_sha256':selection_path}
    hashes = {k:sha256_file(p) for k,p in paths.items()}
    selection = json.loads(selection_path.read_text(encoding='utf-8'))
    arcs = selection_ids(selection)
    if hashes['training_input_sha256'] != selection['input_sha256']:
        raise ValueError('Training source hash does not match frozen selection')
    # Recompute the entire report, not only the selected list. Pilot parameters
    # are frozen at 100 and 90%; alternative runs require a distinct protocol.
    if selection.get('requested_arcs') != 100 or selection.get('min_usable_coverage') != .90:
        raise ValueError('Selection parameters differ from frozen pilot protocol')
    with training_source.open(encoding='utf-8-sig',newline='') as f:
        reader = csv_reader(f)
        actual = rank_arcs((row for _,row in checked_rows(reader, END)))
    if any(selection.get(k) != v for k,v in actual.items()):
        raise ValueError('Frozen selection does not match recomputed training ranking')
    chosen = set(arcs)
    with training_source.open(encoding='utf-8-sig',newline='') as src, input_path.open(encoding='utf-8-sig',newline='') as inp:
        s, e = csv_reader(src), csv_reader(inp)
        if set(s.fieldnames) != set(e.fieldnames):
            raise ValueError('CSV schemas differ')
        headers = sorted(s.fieldnames)
        expected = grouped((item for item in checked_rows(s, END) if item[0][0] in chosen), headers)
        observed = grouped((item for item in checked_rows(e, VAL_END, chosen) if item[0][1] < END), headers)
        missing = object()
        groups = rows = 0
        for x,y in zip_longest(expected, observed, fillvalue=missing):
            if x != y:
                raise ValueError('Selected training projection differs from frozen source')
            groups += 1
            rows += sum(x[1].values())
    if any(sha256_file(p) != hashes[k] for k,p in paths.items()):
        raise ValueError('Input changed during lineage verification')
    return arcs, dict(hashes, training_projection_groups=groups, training_projection_rows=rows,
                      lineage_status='recomputed_selection_and_exact_training_projection')
