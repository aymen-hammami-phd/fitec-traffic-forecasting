"""Fixed Ridge/tree comparison, validation only, with delayed observation policy.

Train exclusively on verified training observations. Evaluate on common
support with both baselines. Do not load November. No tuning or test scoring.
"""
import argparse
import json
import math
from pathlib import Path
import platform
import numpy as np
import sklearn
from sklearn.linear_model import Ridge
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
from src.acquire_pilot import iso
from src.select_arcs import START, END, PARIS, sha256_file
from src.baselines import HOUR, VAL_END, POLICY, available_at, predictions, load_values, evaluate, score
from src.verify_lineage import verify_lineage, csv_reader

# Full training selection depends on the last training hour. Do not evaluate
# earlier than its assumed availability plus the one-hour forecast horizon.
FIRST_TARGET = available_at(END-HOUR) + HOUR
FEATURES = ('last_k','weekly_k','last_age_h','hour_sin','hour_cos','weekday_sin','weekday_cos','weekend')
CONFIG = {'ridge':{'alpha':10.0}, 'hist_gradient_boosting':{'learning_rate':.1,'max_iter':100,'max_leaf_nodes':31,'min_samples_leaf':20,'l2_regularization':1.,'early_stopping':False,'random_state':42}}


def examples(series, start, end):
    for target,issue,p,s in predictions(series,start,end):
        if any(p[m] is None for m in ('persistence','weekly_168h')):
            continue
        if any(stamp >= target or available_at(stamp)>issue for stamp in s.values()):
            raise AssertionError('Feature not causally available')
        local = target.astimezone(PARIS)
        h,w = 2*math.pi*local.hour/24, 2*math.pi*local.weekday()/7
        features = (p['persistence'],p['weekly_168h'],(issue-s['persistence']).total_seconds()/3600,
                    math.sin(h),math.cos(h),math.sin(w),math.cos(w),float(local.weekday()>=5))
        yield target,features,series.get(target)


def training_arrays(values, fit_issue=FIRST_TARGET-HOUR):
    X,y = [],[]
    for full in values.values():
        series = {t:v for t,v in full.items() if START<=t<END and available_at(t)<=fit_issue}
        for target,features,truth in examples(series,START,END):
            if truth is not None and available_at(target)<=fit_issue:
                X.append(features); y.append(truth)
    if not X:
        raise ValueError('No eligible training labels on common support')
    return np.asarray(X,dtype=np.float64),np.asarray(y,dtype=np.float64)


def compare(values):
    # This function is also guarded against an accidental test data call.
    if not values or any(t<START or t>=VAL_END for s in values.values() for t in s):
        raise ValueError('Only training and validation observations allowed')
    X,y = training_arrays(values)
    estimators = {'ridge':make_pipeline(StandardScaler(),Ridge(**CONFIG['ridge'])),
                  'hist_gradient_boosting':HistGradientBoostingRegressor(**CONFIG['hist_gradient_boosting'])}
    with threadpool_limits(limits=1):
        for estimator in estimators.values():
            estimator.fit(X,y)
        Xv,yv = [],[]
        prediction_count = 0
        for series in values.values():
            for target,features,truth in examples(series,FIRST_TARGET,VAL_END):
                prediction_count+=1
                if truth is not None:
                    Xv.append(features); yv.append(truth)
        baseline = evaluate(values,FIRST_TARGET,VAL_END)
        if len(yv)!=baseline['common_support_n']:
            raise AssertionError('Inconsistent comparison support')
        results = {m:baseline['models'][m]['common_support'] for m in ('persistence','weekly_168h')}
        for name,est in estimators.items():
            if yv:
                err = np.clip(est.predict(np.asarray(Xv)),0,100)-np.asarray(yv)
                results[name] = score(len(err),float(np.abs(err).sum()),float(np.square(err).sum()))
            else:
                results[name] = score(0,0.,0.)
    return {'status':'validation_only_assumed_availability_not_live_verified', 'policy':POLICY,
            'fit_issue_utc':iso(FIRST_TARGET-HOUR),'first_validation_target_utc':iso(FIRST_TARGET),
            'validation_end_exclusive_utc':iso(VAL_END), 'initial_validation_hours_excluded':int((FIRST_TARGET-END)/HOUR),
            'horizon_elapsed_hours':1,'training_examples':len(y),'features':list(FEATURES),'fixed_config':CONFIG,
            'expected_arc_hours':baseline['expected_arc_hours'],'valid_labels':baseline['valid_labels'],
            'common_prediction_hours':prediction_count,'common_prediction_coverage':prediction_count/baseline['expected_arc_hours'],
            'common_support_n':len(yv),'common_label_coverage':baseline['common_label_coverage'],
            'common_support_metrics':results,'baseline_details':baseline,'model_predictions_clipped_to':[0,100],
            'python_version':platform.python_version(),'numpy_version':np.__version__,'sklearn_version':sklearn.__version__}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('input','selection','training-source','output'):
        p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args()
    if a.output.exists(): raise FileExistsError(a.output)
    arcs,proof=verify_lineage(a.training_source,a.input,a.selection)
    with a.input.open(encoding='utf-8-sig',newline='') as f:
        values=load_values(csv_reader(f),arcs)
    report=compare(values)
    if any(sha256_file(path)!=proof[key] for path,key in ((a.input,'input_sha256'),(a.training_source,'training_input_sha256'),(a.selection,'selection_sha256'))):
        raise ValueError('Input changed during experiment')
    report.update(proof)
    with a.output.open('x',encoding='utf-8') as f:
        json.dump(report,f,indent=2,allow_nan=False)
    print(f"Validation common support={report['common_support_n']}; train examples={report['training_examples']}")

if __name__=='__main__': main()
