"""Validation-only one-hour forecasts under an explicit delayed-data assumption.

No learned parameters, no November labels. Input: frozen selected-arc CSV from
training start through validation end (exclusive), with all duplicate rows.
"""
import argparse
from bisect import bisect_right
import csv
from datetime import datetime, time, timedelta, timezone
from itertools import groupby
import json
import math
from pathlib import Path
from src.acquire_pilot import iso
from src.select_arcs import PARIS, START, END, parse, usable, sha256_file

HOUR = timedelta(hours=1)
WEEK = timedelta(hours=168)
VAL_END = datetime(2026, 11, 1, tzinfo=PARIS).astimezone(timezone.utc)
POLICY = 'assumed_local_midnight_D_plus_2_by_end_timestamp_v1'
MODELS = ('persistence', 'weekly_168h')


def available_at(stamp):
    """Assume publication by midnight after the following local calendar day.

    This is an assumption, not a measured SLA. Use actual ingest times when known.
    """
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError('Timezone-aware stamp required')
    day = stamp.astimezone(PARIS).date() + timedelta(days=2)
    return datetime.combine(day, time.min, tzinfo=PARIS).astimezone(timezone.utc)


def hourly(start, end):
    while start < end:
        yield start
        start += HOUR


def load_values(rows, arcs, history_start=START, evaluation_end=VAL_END):
    """Require sorted input; exclude all duplicate groups (including invalid rows)."""
    selected = set(arcs)
    if not selected or len(selected) != len(arcs):
        raise ValueError('Unique nonempty selected arcs required')
    values = {arc: {} for arc in arcs}
    previous = None
    def checked():
        nonlocal previous
        for row in rows:
            key = parse(row)
            if key[0] not in selected:
                raise ValueError('Unselected arc in evaluation input')
            if not history_start <= key[1] < evaluation_end:
                raise ValueError('Row outside authorized interval; November is sealed')
            if previous is not None and key < previous:
                raise ValueError('Input not sorted by arc ID and UTC hour')
            previous = key
            yield key, row
    for (arc, stamp), group in groupby(checked(), key=lambda item: item[0]):
        _, first = next(group)
        if next(group, None) is None and usable(first):
            values[arc][stamp] = float(first['k'])
    return values


def predictions(values, start, end):
    """Yield predictions even without targets; predictions never depend on labels."""
    stamps = sorted(values)
    availability = [available_at(t) for t in stamps]
    for target in hourly(start, end):
        issue = target - HOUR
        pos = bisect_right(availability, issue) - 1
        latest = stamps[pos] if pos >= 0 else None
        weekly = target - WEEK
        if weekly not in values or available_at(weekly) > issue:
            weekly = None
        sources = {'persistence': latest, 'weekly_168h': weekly}
        yield target, issue, {m: (values[s] if s is not None else None) for m,s in sources.items()}, sources


def score(n, ae, se):
    return {'n': n, 'mae_pp': ae/n if n else None, 'rmse_pp': math.sqrt(se/n) if n else None}


def evaluate(values, start=END, end=VAL_END):
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError('Timezone-aware validation bounds required')
    start,end=start.astimezone(timezone.utc),end.astimezone(timezone.utc)
    if not END <= start < end <= VAL_END or any(t.minute or t.second or t.microsecond for t in (start,end)):
        raise ValueError('Only aligned validation hours allowed; November is sealed')
    if not values:
        raise ValueError('No selected arcs')
    accum = {m: {'prediction_hours':0,'n':0,'ae':0.,'se':0.,'common_ae':0.,'common_se':0.,'source_age_sum':0.,'source_age_max':0.} for m in MODELS}
    expected = labels = common = 0
    for arc, series in values.items():
        for target, issue, preds, sources in predictions(series,start,end):
            expected += 1
            truth = series.get(target)
            labels += truth is not None
            paired = truth is not None and all(preds[m] is not None for m in MODELS)
            common += paired
            for model in MODELS:
                pred = preds[model]
                if pred is None:
                    continue
                source = sources[model]
                if source >= target or available_at(source) > issue:
                    raise AssertionError('Future or unavailable feature')
                a = accum[model]
                a['prediction_hours'] += 1
                age = (issue-source).total_seconds()/3600
                a['source_age_sum'] += age
                a['source_age_max'] = max(a['source_age_max'],age)
                if truth is not None:
                    err=pred-truth
                    a['n']+=1; a['ae']+=abs(err); a['se']+=err*err
                    if paired:
                        a['common_ae']+=abs(err); a['common_se']+=err*err
    report = {}
    for m,a in accum.items():
        p=a['prediction_hours']
        report[m] = {'prediction_hours':p, 'prediction_coverage':p/expected,
            'label_coverage':a['n']/labels if labels else None,
            'source_age_mean_h':a['source_age_sum']/p if p else None,
            'source_age_max_h':a['source_age_max'] if p else None,
            'own_support':score(a['n'],a['ae'],a['se']),
            'common_support':score(common,a['common_ae'],a['common_se'])}
    return {'policy':POLICY,'horizon_elapsed_hours':1,'weekly_lag_elapsed_hours':168,
        'validation_start_utc':iso(start),'validation_end_exclusive_utc':iso(end),
        'selected_arc_count':len(values),'expected_arc_hours':expected,'valid_labels':labels,
        'valid_label_fraction':labels/expected,'common_support_n':common,
        'common_label_coverage':common/labels if labels else None,'models':report}


def selection_ids(report):
    if report.get('train_start_utc') != iso(START) or report.get('train_end_utc_exclusive') != iso(END) or report.get('policy') != 'train_only_open_finite_k_exclude_all_duplicates_v1':
        raise ValueError('Invalid training selection policy/bounds')
    digest = report.get('input_sha256','')
    if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):
        raise ValueError('Missing training input SHA-256')
    ids=report['selected_arcs']
    if not isinstance(ids,list) or not ids or any(not isinstance(a,str) or not a.isascii() or not a.isdigit() or str(int(a))!=a for a in ids) or len(set(ids))!=len(ids):
        raise ValueError('Invalid selected IDs')
    return ids


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--selection',type=Path,required=True)
    p.add_argument('--training-source',type=Path,required=True,help='Exact training CSV used to generate selection report')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if a.output.exists(): raise FileExistsError(a.output)
    sd=sha256_file(a.selection); digest=sha256_file(a.input)
    selection=json.loads(a.selection.read_text(encoding='utf-8'))
    arcs=selection_ids(selection)
    if sha256_file(a.training_source)!=selection['input_sha256']:
        raise ValueError('Training source hash does not match frozen selection')
    with a.input.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        headers=reader.fieldnames or []
        if not {'iu_ac','t_1h','k','etat_barre'}.issubset(headers) or len(headers)!=len(set(headers)):
            raise ValueError('Missing or duplicated CSV headers')
        values=load_values(reader,arcs)
    if sha256_file(a.input)!=digest or sha256_file(a.selection)!=sd:
        raise ValueError('Input changed during processing')
    report=evaluate(values)
    report.update(input_sha256=digest,selection_sha256=sd,training_input_sha256=selection['input_sha256'],
        status='validation_only_assumed_availability_not_live_verified')
    with a.output.open('x',encoding='utf-8') as f:
        json.dump(report,f,indent=2,allow_nan=False)
    print(f"Validation labels={report['valid_labels']}; paired={report['common_support_n']}")

if __name__=='__main__': main()
