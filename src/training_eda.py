"""Training-only descriptive audit and validation acquisition plan (no model fit)."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
import pandas as pd
from src.select_arcs import PARIS, sha256_file
from src.acquire_pilot import FIELDS, iso

BASE='https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/comptages-routiers-permanents/'
FROZEN='5305101807515d92325560fe12b923360bf13525c2d28653d12863e10d90499c'

def validation_plan(selection_path):
    if sha256_file(selection_path)!=FROZEN: raise ValueError('Frozen selection changed')
    arcs=json.loads(selection_path.read_text())['selected_arcs']
    if len(arcs)!=42 or len(set(arcs))!=42 or any(not a.isascii() or not a.isdigit() or str(int(a))!=a for a in arcs): raise ValueError('Invalid cohort')
    parts=[]
    for month in (9,10):
        start=datetime(2026,month,1,tzinfo=PARIS).astimezone(timezone.utc)
        end=datetime(2026,month+1,1,tzinfo=PARIS).astimezone(timezone.utc)
        where=f"t_1h >= date'{iso(start)}' AND t_1h < date'{iso(end)}' AND iu_ac IN ("+','.join("'"+a+"'" for a in arcs)+')'
        parts.append({'month':month,'file':f'ParisData_42arcs_2026-{month:02}.csv','start_utc':iso(start),'end_utc_exclusive':iso(end),'expected_arc_hours':int((end-start).total_seconds()/3600)*len(arcs),'export_url':BASE+'exports/csv/?'+urlencode({'delimiter':';','lang':'fr','timezone':'UTC','use_labels':'false','where':where,'select':','.join(FIELDS)}),'count_url':BASE+'records/?'+urlencode({'where':where,'select':'iu_ac','limit':1,'timezone':'UTC'})})
    return {'status':'planned_not_downloaded','selection_sha256':FROZEN,'arcs':arcs,'partitions':parts}

def summarize(data, selection, out):
    data,selection,out=map(Path,(data,selection,out))
    plan=validation_plan(selection)
    selected=set(plan['arcs']); frozen=json.loads(selection.read_text())
    manifest=json.loads((data/'export_manifest.json').read_text())
    if [p['month'] for p in manifest['partitions']]!=list(range(1,9)):raise ValueError('Training months only')
    if sha256_file(data/'inventory.csv')!=manifest['inventory_sha256']:raise ValueError('Inventory hash mismatch')
    frames=[]
    for p in manifest['partitions']:
        month=p['month']; name=f'ParisData_120arcs_2026-{month:02}.csv'
        start=datetime(2026,month,1,tzinfo=PARIS).astimezone(timezone.utc)
        end=datetime(2026,month+1,1,tzinfo=PARIS).astimezone(timezone.utc)
        if p['file']!=name or (p['start_utc'],p['end_utc_exclusive'])!=(iso(start),iso(end)):raise ValueError('Wrong partition identity')
        f=data/name
        if sha256_file(f)!=p['sha256'] or f.stat().st_size!=p['bytes']:raise ValueError('Hash/size mismatch')
        df=pd.read_csv(f,sep=';',encoding='utf-8-sig',dtype=str,keep_default_na=False)
        if set(df.columns)!=set(FIELDS) or len(df)!=p['api_total_count']:raise ValueError('Schema/count mismatch')
        if not df.iu_ac.str.fullmatch(r'0|[1-9][0-9]*').all():raise ValueError('Invalid arc')
        t=pd.to_datetime(df.t_1h,utc=True,format='ISO8601')
        if not ((t>=pd.Timestamp(p['start_utc'])) & (t<pd.Timestamp(p['end_utc_exclusive'])) & (t==t.dt.floor('h'))).all():raise ValueError('Wrong time')
        df['stamp']=t; frames.append(df)
    df=pd.concat(frames,ignore_index=True)
    df['k_num']=pd.to_numeric(df.k,errors='coerce'); df['q_num']=pd.to_numeric(df.q,errors='coerce')
    df['usable']=~df.duplicated(['iu_ac','stamp'],keep=False)&df.etat_barre.eq('Ouvert')&df.k_num.between(0,100)
    actual=df.groupby('iu_ac').usable.sum().to_dict(); expected={m['arc']:m['usable_hours'] for m in frozen['metrics']}
    if actual!=expected:raise ValueError('Frozen usable counts differ')
    sub=df[df.iu_ac.isin(selected)].copy(); good=sub[sub.usable].copy()
    local=good.stamp.dt.tz_convert('Europe/Paris'); good['hour']=local.dt.hour;good['weekday']=local.dt.dayofweek;good['month']=local.dt.month
    out.mkdir(parents=True,exist_ok=False)
    for col in ('hour','weekday','month'):
        good.groupby(col).k_num.agg(n='count',mean='mean',median='median',std='std',p10=lambda x:x.quantile(.1),p90=lambda x:x.quantile(.9)).to_csv(out/f'occupancy_by_{col}.csv',float_format='%.8f')
    rows=[]
    for a,g in sub.groupby('iu_ac'):
        v=g[g.usable].k_num
        rows.append({'arc':a,'rows':len(g),'usable':len(v),'coverage':len(v)/5831,'mean_k':v.mean(),'median_k':v.median(),'p90_k':v.quantile(.9),'missing_q':int(g.q.eq('').sum())})
    pd.DataFrame(rows).to_csv(out/'selected_arc_profiles.csv',index=False,float_format='%.8f')
    valid_q=good.q_num.notna() & good.q_num.ge(0) & good.q_num.lt(float('inf'))
    report={'scope':'training_only_descriptive_not_forecast','selection_sha256':FROZEN,'source_archive_partitions_verified':8,'source_counts_match_recorded_manifest':True,'rows':len(df),'selected_arcs':len(selected),'selected_rows':len(sub),'usable_selected_hours':len(good),'expected_selected_hours':len(selected)*5831,'mean_occupancy_pct':float(good.k_num.mean()),'median_occupancy_pct':float(good.k_num.median()),'p90_occupancy_pct':float(good.k_num.quantile(.9)),'valid_flow_on_usable_occupancy_n':int(valid_q.sum()),'mean_flow_on_valid_pairs':float(good.loc[valid_q,'q_num'].mean()),'pandas_version':pd.__version__,'limitations':['Descriptive statistics weighted by observed usable arc-hours; not representative of Paris.','Hash checks and recorded counts do not independently certify the upstream source.','No validation or test labels accessed; no forecast metrics.']}
    (out/'training_eda.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n'); (out/'validation_acquisition_plan.json').write_text(json.dumps(plan,indent=2)+'\n')
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('data','selection','out'):p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args();print(json.dumps(summarize(a.data,a.selection,a.out),indent=2))
