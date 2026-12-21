"""Validation-only HGB sensitivity to uniform additional simulated receipt delay.
All rows for an arc-hour share receipt time, so duplicate exclusion is equivalent
at receipt. This does not model heterogeneous delays or real receipt history.
"""
import argparse
from bisect import bisect_right
import csv
from datetime import timedelta
import json
import math
from pathlib import Path
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits
from src.baselines import HOUR, WEEK, VAL_END, available_at, hourly, load_values, score
from src.compare_models import FIRST_TARGET, training_arrays
from src.holdout import verify_freeze, REPORT
from src.select_arcs import START, PARIS, sha256_file

DIGEST = '41ad7dbd6cb53bf3e44c89dade263f088138a6dd400faf73b3a1b19a6f549513'


def delayed_features(series, delay, start=FIRST_TARGET, end=VAL_END):
    if delay not in (0,24) or not FIRST_TARGET <= start < end <= VAL_END:
        raise ValueError('Only registered validation scenarios')
    if any(not START <= t < VAL_END for t in series):
        raise ValueError('Outside authorized history')
    stamps = sorted(series)
    receipts = [available_at(t)+timedelta(hours=delay) for t in stamps]
    for target in hourly(start,end):
        issue=target-HOUR
        pos=bisect_right(receipts,issue)-1
        weekly=target-WEEK
        if pos<0 or weekly not in series or available_at(weekly)+timedelta(hours=delay)>issue:
            yield target,None
            continue
        last=stamps[pos]
        if not (last<target and weekly<target and receipts[pos]<=issue):
            raise AssertionError('Unavailable feature')
        local=target.astimezone(PARIS)
        h,w=2*math.pi*local.hour/24,2*math.pi*local.weekday()/7
        yield target,(series[last],series[weekly],(issue-last)/HOUR,math.sin(h),math.cos(h),math.sin(w),math.cos(w),float(local.weekday()>=5))


def run(history, freeze_path):
    f=verify_freeze(freeze_path,DIGEST)
    if sha256_file(history)!=f['history_sha256']: raise ValueError('History digest mismatch')
    with history.open(encoding='utf-8-sig',newline='') as h:
        values=load_values(csv.DictReader(h),f['arcs'])
    X,y=training_arrays(values)
    if len(y)!=f['training_examples_expected']: raise ValueError('Training support mismatch')
    est=HistGradientBoostingRegressor(**f['config'])
    with threadpool_limits(limits=1): est.fit(X,y)
    features=[[],[]]; truths=[]; valid_labels=0; pred_counts=[0,0]; labels_counts=[0,0]
    for series in values.values():
        for (t,a),(t2,b) in zip(delayed_features(series,0),delayed_features(series,24),strict=True):
            if t!=t2: raise AssertionError('Grid mismatch')
            label=series.get(t); valid_labels+=label is not None
            for i,x in enumerate((a,b)):
                pred_counts[i]+=x is not None; labels_counts[i]+=x is not None and label is not None
            if label is not None and a is not None and b is not None:
                features[0].append(a); features[1].append(b); truths.append(label)
    n=len(truths); truth=np.asarray(truths); out={}
    if not n: raise ValueError('Empty intersection')
    for d,rows in zip((0,24),features):
        x=np.asarray(rows)
        with threadpool_limits(limits=1): p=np.clip(est.predict(x),0,100)
        out[str(d)]={m:score(n,float(np.abs(e).sum()),float(np.square(e).sum())) for m,e in [('persistence',x[:,0]-truth),('weekly_168h',x[:,1]-truth),('hist_gradient_boosting',p-truth)]}
    ref=json.loads((Path(__file__).resolve().parents[1]/REPORT).read_text())
    if n!=ref['common_support_n'] or labels_counts!=[n,n]: raise ValueError('Support differs from original; do not interpret this run')
    for model,metrics in out['0'].items():
        for k in ('mae_pp','rmse_pp'):
            if not math.isclose(metrics[k],ref['common_support_metrics'][model][k],rel_tol=0,abs_tol=1e-10): raise ValueError('Zero-delay parity failure')
    if sha256_file(history)!=f['history_sha256']: raise ValueError('History changed')
    verify_freeze(freeze_path,DIGEST)
    return {'status':'validation_only_simulated_uniform_delay_fixed_training_model','freeze_sha256':DIGEST,'history_sha256':f['history_sha256'],'training_examples':len(y),'expected_arc_hours':len(values)*int((VAL_END-FIRST_TARGET)/HOUR),'valid_labels':valid_labels,'common_predictions':dict(zip(('0','24'),pred_counts)),'intersection_n':n,'metrics':out,'zero_delay_parity_abs_tolerance':1e-10,'november_used':False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('history','freeze','output'): p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args()
    if a.output.exists(): raise FileExistsError(a.output)
    result=run(a.history,a.freeze)
    with a.output.open('x') as h: json.dump(result,h,indent=2,allow_nan=False)

if __name__=='__main__': main()
