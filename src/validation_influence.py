"""Descriptive influence of validation groups, using the pinned RC5 diagnostic."""
import argparse
import hashlib
import json
import math
from collections import defaultdict
from datetime import date
from pathlib import Path

INPUT_SHA = 'e9c9f3e077ea0f3ae728975ae40443ce80e21f38aca746ebd75d80cccba3e4bd'
FREEZE_SHA = '41ad7dbd6cb53bf3e44c89dade263f088138a6dd400faf73b3a1b19a6f549513'


def pool(groups):
    n = sum(g['n'] for g in groups)
    if n <= 0:
        raise ValueError('Empty support')
    h = math.fsum(g['n'] * g['hgb_mae_pp'] for g in groups) / n
    w = math.fsum(g['n'] * g['weekly_mae_pp'] for g in groups) / n
    return {'n': n, 'hgb_mae_pp': h, 'weekly_mae_pp': w, 'gain_pp': w-h}


def validated_groups(groups):
    if len(groups) < 2:
        raise ValueError('Need at least two groups')
    for key, g in groups.items():
        if type(g['n']) is not int or g['n'] <= 0:
            raise ValueError(f'Invalid support: {key}')
        h,w = g['hgb_mae_pp'],g['weekly_mae_pp']
        if not all(math.isfinite(x) and 0 <= x <= 100 for x in (h,w)):
            raise ValueError(f'Invalid error: {key}')
        if not math.isclose(g['gain_pp'],w-h,abs_tol=1e-10,rel_tol=0):
            raise ValueError(f'Inconsistent gain: {key}')
    return groups


def influence(groups):
    validated_groups(groups)
    result = {k:{'excluded':g,'remaining':pool([v for j,v in groups.items() if j!=k])}
              for k,g in sorted(groups.items())}
    gains = [v['remaining']['gain_pp'] for v in result.values()]
    return {'groups':result,'min_remaining_gain_pp':min(gains),'max_remaining_gain_pp':max(gains),
            'positive_remaining_groups':sum(g>0 for g in gains),'n_groups':len(gains)}


def summarize(report):
    if (report['status']!='descriptive_paired_validation_only' or report['november_used'] is not False
            or report['freeze_sha256']!=FREEZE_SHA):
        raise ValueError('Wrong validation identity')
    days = validated_groups(report['day']); arcs = validated_groups(report['arc'])
    full = pool(list(days.values()))
    for g in (full,pool(list(arcs.values()))):
        if g['n']!=report['n'] or any(not math.isclose(g[k],report[k],abs_tol=1e-10,rel_tol=0)
                                     for k in ('hgb_mae_pp','weekly_mae_pp')):
            raise ValueError('Aggregation parity failure')
    weeks=defaultdict(list); months=defaultdict(list)
    for key,g in sorted(days.items()):
        d=date.fromisoformat(key)
        if key!=d.isoformat() or not date(2026,9,1)<=d<date(2026,11,1):
            raise ValueError('Day outside validation')
        y,w,_=d.isocalendar()
        weeks[f'{y}-W{w:02d}'].append(g); months[key[:7]].append(g)
    week_stats={k:pool(v) for k,v in sorted(weeks.items())}
    month_stats={k:pool(v) for k,v in sorted(months.items())}
    return {'status':'descriptive_fixed_validation_influence_only','november_used':False,
            'new_fit':False,'inference':False,'full':full,
            'iso_week_days':{k:len(v) for k,v in sorted(weeks.items())},
            'leave_one_iso_week_out':influence(week_stats),
            'leave_one_arc_out':influence(arcs),
            'month_metrics':month_stats,
            'limitations':['Same validation set selected HGB; no independent inference.',
                           'Deletion is a descriptive reweighting, not cross-validation or refitting.',
                           'First/last ISO weeks may be partial; missing labels are not imputed.']}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--diagnostic',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    a=p.parse_args(); raw=a.diagnostic.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=INPUT_SHA:
        raise ValueError('RC5 diagnostic digest mismatch')
    out=summarize(json.loads(raw)); out['input_sha256']=INPUT_SHA
    with a.output.open('x') as h: json.dump(out,h,indent=2,allow_nan=False)


if __name__=='__main__': main()
