"""Receipt-aware baseline replay on frozen validation, not live traffic.

Each record has an explicit simulated receipt. Duplicates invalidate an hour
only once their receipt is visible. Final labels use the complete archive.
No November rows or model tuning are permitted.
"""
import argparse
import csv
import heapq
import json
from datetime import timedelta
from pathlib import Path
from src.baselines import HOUR, WEEK, VAL_END, available_at, hourly, load_values, score
from src.compare_models import FIRST_TARGET
from src.select_arcs import START, END, parse, usable, sha256_file


def replay_arc(events, start=FIRST_TARGET, end=VAL_END):
    """Events are (event timestamp, receipt timestamp, k or None)."""
    if not END <= start < end <= VAL_END:
        raise ValueError('Validation only')
    for t, r, _ in events:
        if not START <= t < VAL_END or r < available_at(t):
            raise ValueError('Unauthorized event or premature receipt')
    events = sorted(events, key=lambda x: x[1]); pos = 0
    counts, values, heap = {}, {}, []
    for target in hourly(start, end):
        issue = target - HOUR
        while pos < len(events) and events[pos][1] <= issue:
            t, _, value = events[pos]; pos += 1
            counts[t] = counts.get(t, 0) + 1
            if counts[t] == 1 and value is not None:
                values[t] = value; heapq.heappush(heap, (-t.timestamp(), t))
            else:
                values.pop(t, None)
        while heap and heap[0][1] not in values:
            heapq.heappop(heap)
        last = heap[0][1] if heap else None
        weekly = target - WEEK
        if last is not None and last >= target:
            raise AssertionError('Future feature')
        yield target, (values.get(last), values.get(weekly))


def evaluate_history(path, freeze):
    if sha256_file(path) != freeze['history_sha256']:
        raise ValueError('History digest differs from frozen input')
    arcs = freeze['arcs']
    with path.open(encoding='utf-8-sig', newline='') as f:
        truth = load_values(csv.DictReader(f), arcs)
    groups = {a: [] for a in arcs}
    with path.open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            a,t = parse(row)
            groups[a].append((t, float(row['k']) if usable(row) else None))
    stats = {str(d): {'predictions': [0,0], 'labels':0, 'paired':0, 'ae':[0.,0.], 'se':[0.,0.]} for d in (0,24)}
    intersection = {str(d): {'ae':[0.,0.], 'se':[0.,0.]} for d in (0,24)}
    n_inter = 0
    for a in arcs:
        streams = [replay_arc([(t, available_at(t)+timedelta(hours=d),v) for t,v in groups[a]]) for d in (0,24)]
        for (t,p0),(t1,p24) in zip(*streams,strict=True):
            if t!=t1: raise AssertionError('Grid mismatch')
            y = truth[a].get(t)
            pairs = {'0':p0,'24':p24}
            for d,p in pairs.items():
                s=stats[d]
                for i,v in enumerate(p): s['predictions'][i] += v is not None
                s['labels'] += y is not None
                if y is not None and all(v is not None for v in p):
                    s['paired'] += 1
                    for i,v in enumerate(p): s['ae'][i]+=abs(v-y); s['se'][i]+=(v-y)**2
            if y is not None and all(v is not None for p in pairs.values() for v in p):
                n_inter+=1
                for d,p in pairs.items():
                    for i,v in enumerate(p): intersection[d]['ae'][i]+=abs(v-y); intersection[d]['se'][i]+=(v-y)**2
    names=('persistence','weekly_168h')
    expected=len(arcs)*int((VAL_END-FIRST_TARGET)/HOUR)
    result={'status':'archived_observations_simulated_receipts_validation_only','history_sha256':freeze['history_sha256'],'expected_arc_hours':expected,'arcs':len(arcs),'intersection_n':n_inter,'scenarios':{}}
    for d,s in stats.items():
        result['scenarios'][d]={'extra_receipt_delay_hours':int(d),'valid_labels':s['labels'],'common_support_n':s['paired'],'prediction_counts':dict(zip(names,s['predictions'])),'metrics':{m:score(s['paired'],s['ae'][i],s['se'][i]) for i,m in enumerate(names)},'intersection_metrics':{m:score(n_inter,intersection[d]['ae'][i],intersection[d]['se'][i]) for i,m in enumerate(names)}}
    if sha256_file(path)!=freeze['history_sha256']: raise ValueError('History changed')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('history','freeze','output'): p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args()
    if a.output.exists(): raise FileExistsError(a.output)
    # Use exact original freeze, not a user-modified selection.
    if sha256_file(a.freeze)!='41ad7dbd6cb53bf3e44c89dade263f088138a6dd400faf73b3a1b19a6f549513': raise ValueError('Freeze hash mismatch')
    result=evaluate_history(a.history,json.loads(a.freeze.read_text()))
    with a.output.open('x',encoding='utf-8') as f: json.dump(result,f,indent=2,allow_nan=False)

if __name__=='__main__': main()
