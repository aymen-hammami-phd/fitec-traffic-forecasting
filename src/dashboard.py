"""Render a private, offline HTML dashboard from a completed validation batch.

Checks report bytes against the batch manifest; this is consistency, not source
certification. No fitting, November scoring, external assets or network calls.
"""
import argparse
import csv
from html import escape
import hashlib
import json
import math
from pathlib import Path
from src.select_arcs import sha256_file

MODELS = {'persistence':'Persistence', 'weekly_168h':'Weekly naive (168 h)',
          'ridge':'Ridge', 'hist_gradient_boosting':'Histogram gradient boosting'}
SPLITS = {'train':range(1,9),'validation':range(9,11)}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def integer(x):
    require(type(x) is int and x >= 0, 'Invalid count')
    return x


def read_verified(root, manifest, name):
    p = root / name
    meta = manifest['files'][name]
    require(p.is_file() and not p.is_symlink() and p.stat().st_size == meta['bytes']
            and sha256_file(p) == meta['sha256'], 'Report integrity mismatch: '+name)
    data = p.read_bytes()
    require(hashlib.sha256(data).hexdigest() == meta['sha256'], 'Report changed: '+name)
    return data.decode('utf-8')


def collect(root):
    root = Path(root)
    manifest_path = root/'batch_manifest.json'
    manifest_bytes=manifest_path.read_bytes()
    digest=hashlib.sha256(manifest_bytes).hexdigest()
    manifest = json.loads(manifest_bytes)
    require(manifest['policy']=='integrated_validation_batch_v1', 'Unsupported batch policy')
    origin = manifest['input_origin']
    require(origin in ('synthetic','external_unverified'), 'Unsupported origin')
    for flag in ('november_evaluated','source_authenticity_verified','source_completeness_verified'):
        require(manifest.get(flag) is False, 'Unsupported certification or test status: '+flag)
    report = json.loads(read_verified(root,manifest,'validation_report.json'))
    selection = json.loads(read_verified(root,manifest,'selection.json'))
    require(report['input_origin']==origin and report.get('real_performance_certified') is False
            and report['status']=='validation_only_assumed_availability_not_live_verified', 'Inconsistent report status')
    arcs = selection['selected_arcs']
    require(arcs==manifest['selected_arcs'] and len(arcs)==len(set(arcs)) and len(arcs)>0, 'Inconsistent selected arcs')
    require(selection['shortfall']==manifest['selection_shortfall']==integer(selection['requested_arcs'])-len(arcs)>=0, 'Inconsistent selection shortfall')
    expected = integer(report['expected_arc_hours']); labels = integer(report['valid_labels'])
    predicted = integer(report['common_prediction_hours']); common = integer(report['common_support_n'])
    require(expected==1440*len(arcs) and 0<=common<=min(labels,predicted)<=expected and max(labels,predicted)<=expected, 'Invalid validation support')
    require(report['initial_validation_hours_excluded']==25 and report['horizon_elapsed_hours']==1, 'Unsupported validation horizon')
    require(report['first_validation_target_utc']=='2026-09-01T23:00:00Z' and report['validation_end_exclusive_utc']=='2026-10-31T23:00:00Z', 'Unsupported validation dates')
    metrics = report['common_support_metrics']
    require(set(metrics)==set(MODELS), 'Unexpected models')
    for m in metrics.values():
        require(integer(m['n'])==common, 'Models use different support')
        for k in ('mae_pp','rmse_pp'):
            x=m[k]
            require((common==0 and x is None) or (common>0 and type(x) in (int,float) and math.isfinite(x) and 0<=x<=100+1e-8), 'Invalid error metric')
        if common:
            require(m['rmse_pp']+1e-8>=m['mae_pp'], 'RMSE below MAE')
    monthly=[]; stages={}
    for split, months in SPLITS.items():
        stage=json.loads(read_verified(root,manifest,split+'/manifest.json'))
        require(stage['split']==split, 'Wrong stage split')
        data=read_verified(root,manifest,split+'/quality_by_arc_month.csv')
        agg={f'2026-{m:02d}':dict(expected=0,usable=0,missing=0,duplicates=0,rows=0) for m in months}
        seen=set(); observed=set()
        for row in csv.DictReader(data.splitlines()):
            arc,month=row['iu_ac'],row['local_month']; key=(arc,month)
            require(month in agg and key not in seen,'Unexpected or duplicate quality row')
            seen.add(key);observed.add(arc)
            a=agg[month]
            exp,usable,missing,dup,rows,unique,extra,unusable=(integer(int(row[k])) for k in ('expected_hours','usable_hours','missing_hours','duplicate_hours','rows','unique_hours','duplicate_extra_rows','unusable_singleton_hours'))
            require(exp==stage['partitions'][month]['expected_hours_per_observed_arc'] and exp==unique+missing and unique==usable+dup+unusable and rows==unique+extra,'Inconsistent quality counts')
            for k,v in zip(a,(exp,usable,missing,dup,rows)): a[k]+=v
        require(len(observed)==stage['quality']['observed_arcs'] and len(seen)==len(observed)*len(agg),'Incomplete quality grid')
        q=stage['quality']
        for k,field in [('expected','expected_hours_observed_arcs'),('usable','usable_hours'),('missing','missing_hours_observed_arcs'),('duplicates','duplicate_hours'),('rows','rows')]:
            require(sum(a[k] for a in agg.values())==q[field], 'Quality total mismatch: '+field)
        monthly.extend(dict(month=m,split=split,**a) for m,a in agg.items())
        stages[split]=q
    require(sha256_file(manifest_path)==digest,'Batch manifest changed during report rendering')
    return dict(origin=origin,manifest_sha256=digest,selection=selection,
                expected=expected,labels=labels,predicted=predicted,common=common,metrics=metrics,monthly=monthly,stages=stages)


def pct(n,d):
    return f'{100*n/d:.2f}%' if d else 'N/A'


def fmt(x):
    return 'N/A' if x is None else f'{x:.3f}' if isinstance(x,float) else str(x)


def table(headers, rows, label):
    return f'<div class="table-scroll" role="region" aria-label="{escape(label, quote=True)}" tabindex="0"><table><thead><tr>'+''.join(f'<th scope="col">{escape(str(h))}</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{escape(fmt(v))}</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table></div>'


def render(d):
    s=d['selection']; n=d['common']; exp=d['expected']
    origin='SYNTHETIC DATA — DEMONSTRATION ONLY' if d['origin']=='synthetic' else 'EXTERNAL DATA — AUTHENTICITY AND COMPLETENESS NOT VERIFIED'
    monthly=table(['Month','Split','Rows','Expected hours¹','Usable hours','Missing hours','Duplicate hours','Usable coverage¹'],
       [[a['month'],a['split'],a['rows'],a['expected'],a['usable'],a['missing'],a['duplicates'],pct(a['usable'],a['expected'])] for a in d['monthly']], 'Monthly quality table')
    scores=table(['Model','Common n','MAE (pp)','RMSE (pp)'],[[label,d['metrics'][m]['n'],d['metrics'][m]['mae_pp'],d['metrics'][m]['rmse_pp']] for m,label in MODELS.items()], 'Model comparison table')
    candidates=table(['Training candidates','Selected','Target','Shortfall','Minimum usable coverage'],[[s['candidates'],len(s['selected_arcs']),s['requested_arcs'],s['shortfall'],pct(s['min_usable_coverage'],1)]], 'Training selection table')
    bars=''.join(f'<div class="barrow"><span>{escape(a["month"])}</span><meter aria-label="Usable coverage {escape(a["month"], quote=True)}" min="0" max="100" value="{100*a["usable"]/a["expected"] if a["expected"] else 0:.6f}"></meter><span>{pct(a["usable"],a["expected"])}</span></div>' for a in d['monthly'])
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>FITEC | Validation dashboard</title><style>
    *{{box-sizing:border-box}}body{{font:16px/1.5 system-ui,sans-serif;margin:0;background:#f4f6f9;color:#152338}}main{{max-width:1100px;margin:auto;padding:28px}}h1{{font-size:30px;margin:0}}h2{{font-size:21px;margin:0 0 12px}}.eyebrow{{font-size:13px;font-weight:bold;letter-spacing:1px;color:#526477}}.warning{{padding:14px 18px;border-left:5px solid #a34a10;background:#fff2df;font-weight:bold;margin:20px 0}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}}.tile,section{{background:white;border:1px solid #d5dce5;border-radius:10px;padding:18px}}.tile strong{{display:block;font-size:26px}}section{{margin-top:18px;min-width:0}}.table-scroll{{overflow-x:auto;max-width:100%}}.table-scroll:focus-visible{{outline:2px solid #2563eb;outline-offset:3px}}table{{border-collapse:collapse;width:100%;font-size:14px}}th,td{{text-align:right;padding:8px 10px;border-bottom:1px solid #dce3eb;white-space:nowrap}}th:first-child,td:first-child{{text-align:left}}th{{background:#edf1f7}}.barrow{{display:grid;grid-template-columns:minmax(58px,auto) minmax(0,1fr) minmax(52px,auto);gap:8px;align-items:center;font-size:14px}}meter{{width:100%;height:18px}}footer{{color:#526477;font-size:13px;margin:20px 0;overflow-wrap:anywhere}}@media print{{body{{background:white}}main{{padding:0}}section{{break-inside:avoid}}}}
    </style></head><body><main><p class="eyebrow">FITEC / TRAFFIC FORECASTING &amp; DATA ENGINEERING</p><h1>2026 validation dashboard</h1><p>Offline report · training January–August · validation September–October · November not evaluated</p><div class="warning">{origin}</div>
    <div class="grid"><div class="tile">Selected arcs<strong>{len(s['selected_arcs'])} / {s['requested_arcs']}</strong></div><div class="tile">Common evaluation support<strong>{n:,}</strong>{pct(n,exp)} of expected</div><div class="tile">Valid labels<strong>{pct(d['labels'],exp)}</strong>{d['labels']:,} / {exp:,}</div><div class="tile">Common predictions<strong>{pct(d['predicted'],exp)}</strong>{d['predicted']:,} / {exp:,} before label filter</div></div>
    <section><h2>Training-only selection</h2>{candidates}<p>Arc IDs are not a representative sample of Paris. The selection criteria use training data only.</p></section>
    <section><h2>Monthly usable coverage¹</h2>{bars}<p>¹ Denominator: expected hours for arcs observed in each split, including their missing months. Entirely absent arcs are not counted. The populations may differ across splits.</p>{monthly}</section>
    <section><h2>Model comparison — identical support</h2>{scores}<p>Errors are percentage points of road occupancy, not classification accuracy. No score when common support is empty. Validation omits the first 25 hours under assumed D+2 availability; actual publication timing is unverified. No November score.</p></section>
    <section><h2>Historical evidence</h2><p>2024 presentation: 281,609 observations; reported score 0.887, not reproduced. Historical score is not comparable to the 2026 occupancy errors.</p></section>
    <footer>Source: batch reports with checked file hashes; manifest itself is not an authenticity certificate. Batch manifest SHA-256: {escape(d['manifest_sha256'])}. No real performance certified.</footer></main></body></html>'''


def dashboard(batch, output):
    output=Path(output)
    if output.exists(): raise FileExistsError(output)
    d=collect(batch)
    html=render(d)
    with output.open('x',encoding='utf-8') as f: f.write(html)
    return d


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--batch',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();d=dashboard(a.batch,a.output)
    print(f"Dashboard written: {a.output} ({d['origin']}, common n={d['common']})")

if __name__=='__main__':main()
