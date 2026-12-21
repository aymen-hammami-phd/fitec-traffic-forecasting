"""Paired validation error diagnostics by arc and local day; no test data or tuning."""
import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits
from src.baselines import load_values, VAL_END
from src.compare_models import FIRST_TARGET, examples, training_arrays
from src.delay_sensitivity import DIGEST
from src.holdout import REPORT, verify_freeze
from src.select_arcs import PARIS, sha256_file


def summarize(rows):
    """Rows: arc, local ISO date, absolute error HGB, absolute error weekly."""
    groups = {'arc': defaultdict(list), 'day': defaultdict(list)}
    for arc, day, hgb, weekly in rows:
        if not (math.isfinite(hgb) and math.isfinite(weekly) and hgb >= 0 and weekly >= 0):
            raise ValueError('Invalid error')
        for kind, key in [('arc', arc), ('day', day)]:
            groups[kind][key].append((hgb, weekly))
    if not groups['arc']:
        raise ValueError('Empty support')
    def stats(x):
        a=np.asarray(x); h,w=a.mean(axis=0)
        return {'n':len(x),'hgb_mae_pp':float(h),'weekly_mae_pp':float(w),'gain_pp':float(w-h)}
    out={kind:{key:stats(x) for key,x in sorted(g.items())} for kind,g in groups.items()}
    for kind,g in list(out.items()):
        s=list(g.values())
        out[kind+'_summary']={'groups':len(s),'hgb_better':sum(x['gain_pp']>0 for x in s),'weekly_better':sum(x['gain_pp']<0 for x in s),'ties':sum(x['gain_pp']==0 for x in s),'equal_group_mean_gain_pp':float(np.mean([x['gain_pp'] for x in s]))}
    return out


def run(history, freeze_path):
    f=verify_freeze(freeze_path,DIGEST)
    if sha256_file(history)!=f['history_sha256']: raise ValueError('History digest mismatch')
    with history.open(encoding='utf-8-sig',newline='') as h:
        values=load_values(csv.DictReader(h),f['arcs'])
    if any(t>=VAL_END for s in values.values() for t in s): raise ValueError('Test forbidden')
    X,y=training_arrays(values)
    if len(y)!=f['training_examples_expected']: raise ValueError('Training support mismatch')
    est=HistGradientBoostingRegressor(**f['config'])
    features=[]; truth=[]; keys=[]
    for arc,series in values.items():
        for t,x,label in examples(series,FIRST_TARGET,VAL_END):
            if label is not None:
                features.append(x); truth.append(label); keys.append((arc,t.astimezone(PARIS).date().isoformat()))
    x=np.asarray(features); yv=np.asarray(truth)
    if not len(yv): raise ValueError('Empty support')
    with threadpool_limits(limits=1):
        est.fit(X,y); p=np.clip(est.predict(x),0,100)
    h=np.abs(p-yv); w=np.abs(x[:,1]-yv)
    ref=json.loads((Path(__file__).resolve().parents[1]/REPORT).read_text())
    if len(yv)!=ref['common_support_n']: raise ValueError('Support mismatch')
    for name,e in [('hist_gradient_boosting',h),('weekly_168h',w)]:
        if not math.isclose(float(e.mean()),ref['common_support_metrics'][name]['mae_pp'],rel_tol=0,abs_tol=1e-10): raise ValueError('Validation parity failure')
    out=summarize((a,d,float(e),float(b)) for (a,d),e,b in zip(keys,h,w,strict=True))
    if sha256_file(history)!=f['history_sha256']: raise ValueError('History changed')
    verify_freeze(freeze_path,DIGEST)
    return {'status':'descriptive_paired_validation_only','november_used':False,'freeze_sha256':DIGEST,'history_sha256':f['history_sha256'],'n':len(yv),'training_n':len(y),'frozen_arcs':len(f['arcs']),'arcs_without_paired_labels':sorted(set(f['arcs'])-set(out['arc'])),'hgb_mae_pp':float(h.mean()),'weekly_mae_pp':float(w.mean()),**out}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('history','freeze','output'): p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args()
    if a.output.exists(): raise FileExistsError(a.output)
    r=run(a.history,a.freeze)
    with a.output.open('x') as h: json.dump(r,h,indent=2,allow_nan=False)

if __name__=='__main__': main()
