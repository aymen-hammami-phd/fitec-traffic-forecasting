"""Pre-registered November holdout, separate from the validation runner.

Freeze before acquiring the test. The CLI requires an independently recorded
freeze digest; it never alters training/validation artifacts or tunes a model.
"""
import argparse
import csv
import json
from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
import platform
from urllib.parse import urlencode
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits
from src.acquire_pilot import FIELDS, iso
from src.baselines import VAL_END, POLICY, HOUR, load_values, score
from src.compare_models import CONFIG, FEATURES, FIRST_TARGET, examples, training_arrays
from src.select_arcs import PARIS, parse, usable, sha256_file
from src.training_eda import BASE, FROZEN
from src.verify_lineage import verify_lineage, csv_reader

ROOT = Path(__file__).resolve().parents[1]
TEST_END = datetime(2026,12,1,tzinfo=PARIS).astimezone(timezone.utc)
SELECTION = 'evidence/training_selection_real_v1.json'
REPORT = 'evidence/validation_real_v1/validation_report.json'
BATCH = 'evidence/validation_real_v1/batch_manifest.json'
REPORT_SHA = '725896bd18823b6c7e92fc12828b31be1de313e83e753b7418a968a0eea65e48'
CODE = ('src/holdout.py','src/compare_models.py','src/baselines.py','src/select_arcs.py',
        'src/acquire_pilot.py','src/verify_lineage.py','src/training_eda.py','requirements-models-tested.txt')
MODELS = ('persistence','weekly_168h','hist_gradient_boosting')
ENV = {'python':'3.13.5','numpy':'2.3.5','scipy':'1.17.0','scikit-learn':'1.8.0','joblib':'1.5.3','threadpoolctl':'3.6.0'}


def plan(arcs):
    if len(arcs)!=42 or len(set(arcs))!=42 or any(not isinstance(a,str) or not a.isascii() or not a.isdigit() or str(int(a))!=a for a in arcs):
        raise ValueError('Expected frozen 42-arc cohort')
    where=f"t_1h >= date'{iso(VAL_END)}' AND t_1h < date'{iso(TEST_END)}' AND iu_ac IN ("+','.join("'"+a+"'" for a in arcs)+')'
    return {'month':11,'start_utc':iso(VAL_END),'end_utc_exclusive':iso(TEST_END),
            'expected_arc_hours':len(arcs)*int((TEST_END-VAL_END)/HOUR),
            'csv':'ParisData_42arcs_2026-11.csv','count':'count_11.json',
            'export_url':BASE+'exports/csv/?'+urlencode({'delimiter':';','lang':'fr','timezone':'UTC','use_labels':'false','where':where,'select':','.join(FIELDS)}),
            'count_url':BASE+'records/?'+urlencode({'where':where,'select':'iu_ac','limit':1,'timezone':'UTC'})}


def freeze():
    if sha256_file(ROOT/SELECTION)!=FROZEN or sha256_file(ROOT/REPORT)!=REPORT_SHA:
        raise ValueError('Archived validation or selection evidence changed')
    r=json.loads((ROOT/REPORT).read_text()); b=json.loads((ROOT/BATCH).read_text())
    arcs=json.loads((ROOT/SELECTION).read_text())['selected_arcs']
    if b['selected_arcs']!=arcs or b['november_evaluated'] is not False or r['selection_sha256']!=FROZEN:
        raise ValueError('Inconsistent archived cohort')
    metrics=r['common_support_metrics']; winner=min(metrics,key=lambda m:metrics[m]['mae_pp'])
    if winner!='hist_gradient_boosting' or r['fixed_config']!=CONFIG or r['features']!=list(FEATURES) or r['policy']!=POLICY:
        raise ValueError('Validation choice or protocol changed')
    if r['input_sha256']!=b['files']['selected_train_validation.csv']['sha256'] or r['training_input_sha256']!=b['files']['train/sorted.csv']['sha256']:
        raise ValueError('Archived projection hashes differ')
    return {'status':'frozen_before_test_acquisition','date':'2026-12-16','parent_archive_v13_sha256':'42541295e23a492fbda3e9a4478aa3ed2599a06be47362b48672d1339a30d15c',
            'selection_sha256':FROZEN,'validation_report_sha256':REPORT_SHA,'batch_manifest_sha256':sha256_file(ROOT/BATCH),
            'training_source_sha256':r['training_input_sha256'],'history_sha256':r['input_sha256'],
            'arcs':arcs,'plan':plan(arcs),'selected_model':winner,'baselines':list(MODELS[:2]),
            'config':CONFIG[winner],'features':list(FEATURES),'policy':POLICY,'fit_issue_utc':iso(FIRST_TARGET-HOUR),
            'training_examples_expected':r['training_examples'],'refit_on_validation':False,'horizon_hours':1,
            'primary_metric':'MAE_pp_common_support','secondary_metric':'RMSE_pp_common_support',
            'success_rule':'strictly_lower_MAE_than_weekly_and_persistence_on_nonempty_common_support; descriptive_not_significance',
            'coverage_rule':'report all expected, valid-label, common-prediction and common-label counts; no post-hoc filtering',
            'code_sha256':{p:sha256_file(ROOT/p) for p in CODE},'environment':ENV,
            'limitations':['Assumed D+2 availability, no actual receipt/revision history.','Restricted cohort, external source provenance not independently certified.','No inferential or production claim; no model selection on test.']}


def verify_freeze(path,digest):
    if sha256_file(path)!=digest: raise ValueError('Freeze hash differs from independently recorded digest')
    actual=json.loads(path.read_text())
    if actual!=freeze(): raise ValueError('Freeze does not match pinned code/evidence')
    env={'python':platform.python_version(),**{k:version(k) for k in ENV if k!='python'}}
    if env!=ENV: raise ValueError(f'Environment differs from registered versions: {env}')
    return actual


def audit_test(directory, f, freeze_sha):
    """Verify recorded acquisition evidence and preserve duplicates until quality exclusion."""
    p=f['plan']; directory=Path(directory); mp=directory/'manifest.json'; mh=sha256_file(mp)
    m=json.loads(mp.read_text()); names=(p['csv'],p['count'])
    if m['freeze_sha256']!=freeze_sha or m['license']!='ODbL' or m['plan']!=p or set(m['files'])!=set(names):
        raise ValueError('Test manifest identity mismatch')
    for name,url in zip(names,(p['export_url'],p['count_url'])):
        meta=m['files'][name]; file=directory/name
        if meta['http']!=200 or meta['url']!=url or meta['sha256']!=sha256_file(file) or meta['bytes']!=file.stat().st_size:
            raise ValueError('Test file evidence mismatch')
    n=json.loads((directory/p['count']).read_text())['total_count']
    if type(n) is not int or n<=0: raise ValueError('Missing or invalid source count')
    rows=[]; keys=Counter(); good=Counter(); arcs=set(f['arcs'])
    with (directory/p['csv']).open(encoding='utf-8-sig',newline='') as h:
        r=csv.DictReader(h,delimiter=';',strict=True)
        if len(r.fieldnames or [])!=len(FIELDS) or set(r.fieldnames)!=set(FIELDS): raise ValueError('Wrong test schema')
        for row in r:
            if None in row or any(v is None for v in row.values()): raise ValueError('Malformed test row')
            a,t=parse(row)
            if a not in arcs or not VAL_END<=t<TEST_END: raise ValueError('Unexpected test arc/time')
            keys[a,t]+=1; good[a,t]+=usable(row); rows.append(row)
    if len(rows)!=n: raise ValueError('Test count differs from recorded API count')
    if sha256_file(mp)!=mh or any(sha256_file(directory/k)!=m['files'][k]['sha256'] for k in names): raise ValueError('Acquisition evidence changed')
    rows.sort(key=parse)
    values=load_values(rows,f['arcs'],history_start=VAL_END,evaluation_end=TEST_END)
    return values, {'manifest_sha256':mh,'files':m['files'],'rows':n,'present_keys':len(keys),'missing_keys':p['expected_arc_hours']-len(keys),'duplicate_extra_rows':n-len(keys),'usable_labels':sum(c==1 and good[k]==1 for k,c in keys.items()),'absent_arcs':sorted(arcs-{a for a,t in keys}), 'source_authenticity_independently_verified':False}


def evaluate_holdout(history, test, estimator):
    """Fixed estimator. Later test observations may be features only after assumed release."""
    if set(history)!=set(test) or not history: raise ValueError('Cohort mismatch')
    if any(t>=VAL_END for s in history.values() for t in s) or any(not VAL_END<=t<TEST_END for s in test.values() for t in s): raise ValueError('Split violation')
    labels=common_predictions=0; features=[]; truths=[]; arc_ids=[]
    for arc, old in history.items():
        series={**old,**test[arc]}; labels+=len(test[arc])
        for _,x,y in examples(series,VAL_END,TEST_END):
            common_predictions+=1
            if y is not None: features.append(x); truths.append(y); arc_ids.append(arc)
    expected=len(history)*int((TEST_END-VAL_END)/HOUR); n=len(truths)
    metrics={m:score(0,0.,0.) for m in MODELS}; by_arc={}
    if n:
        X=np.asarray(features); y=np.asarray(truths)
        with threadpool_limits(limits=1): pred=np.clip(estimator.predict(X),0,100)
        errors={'persistence':X[:,0]-y,'weekly_168h':X[:,1]-y,'hist_gradient_boosting':pred-y}
        metrics={m:score(n,float(np.abs(e).sum()),float(np.square(e).sum())) for m,e in errors.items()}
        for arc in history:
            idx=np.asarray(arc_ids)==arc
            by_arc[arc]={m:score(int(idx.sum()),float(np.abs(e[idx]).sum()),float(np.square(e[idx]).sum())) for m,e in errors.items()}
    win=bool(n and all(metrics[MODELS[2]]['mae_pp']<metrics[m]['mae_pp'] for m in MODELS[:2]))
    return {'expected_arc_hours':expected,'valid_labels':labels,'common_prediction_hours':common_predictions,'common_support_n':n,
            'common_prediction_coverage':common_predictions/expected,'common_support_fraction':n/expected,'common_label_coverage':n/labels if labels else None,
            'metrics':metrics,'by_arc':by_arc,'strict_mae_improvement_over_both_baselines':win,'inferential_claim':False}


def run(freeze_path,digest,training,history_path,test_dir,out):
    if out.exists(): raise FileExistsError(out)
    f=verify_freeze(freeze_path,digest)
    if sha256_file(training)!=f['training_source_sha256'] or sha256_file(history_path)!=f['history_sha256']: raise ValueError('Historical input hash mismatch')
    arcs,_=verify_lineage(training,history_path,ROOT/SELECTION)
    with history_path.open(encoding='utf-8-sig',newline='') as h: history=load_values(csv_reader(h),arcs)
    X,y=training_arrays(history)
    if len(y)!=f['training_examples_expected']: raise ValueError('Training support differs from validation')
    # Fit before opening test bytes; no validation refit, no tuning.
    est=HistGradientBoostingRegressor(**f['config'])
    with threadpool_limits(limits=1): est.fit(X,y)
    test,audit=audit_test(test_dir,f,digest)
    result=evaluate_holdout(history,test,est)
    if result['valid_labels']!=audit['usable_labels']: raise AssertionError('Label accounting mismatch')
    verify_freeze(freeze_path,digest)
    if sha256_file(training)!=f['training_source_sha256'] or sha256_file(history_path)!=f['history_sha256']: raise ValueError('History changed')
    result.update(status='november_holdout_assumed_availability_not_live_verified',freeze_sha256=digest,audit=audit,training_examples=len(y),policy=POLICY)
    with out.open('x',encoding='utf-8') as h: json.dump(result,h,indent=2,allow_nan=False)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='command',required=True)
    g=sub.add_parser('freeze');g.add_argument('--output',type=Path,required=True)
    g=sub.add_parser('evaluate');g.add_argument('--freeze-sha',required=True)
    for name in ('freeze','training','history','test-dir','output'): g.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args()
    if a.command=='freeze':
        with a.output.open('x',encoding='utf-8') as h: json.dump(freeze(),h,indent=2,allow_nan=False);h.write('\n')
        print(sha256_file(a.output))
    else: run(a.freeze,a.freeze_sha,a.training,a.history,a.test_dir,a.output)
