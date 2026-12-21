"""Download a single arc over a bounded UTC interval; never overwrite a snapshot."""
import argparse
import csv
import hashlib
import json
import math
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

BASE = 'https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/comptages-routiers-permanents/records'
FIELDS = ('iu_ac', 't_1h', 'q', 'k', 'etat_trafic', 'etat_barre')
PAGE = 100


def utc(s):
    t = datetime.fromisoformat(s.replace('Z', '+00:00'))
    if t.tzinfo is None:
        raise ValueError('Timezone offset required')
    return t.astimezone(timezone.utc)


def iso(t):
    return t.isoformat().replace('+00:00', 'Z')


def params_for(arc, start, end, offset=0):
    if not arc.isascii() or not arc.isdigit():
        raise ValueError('Arc must be an ASCII numeric identifier')
    if not start < end or end - start > timedelta(days=31):
        raise ValueError('Use a nonempty interval of at most 31 days')
    if any((t.minute or t.second or t.microsecond) for t in (start, end)):
        raise ValueError('Bounds must be aligned to UTC hours')
    return {'select': ','.join(FIELDS), 'where': f"iu_ac = '{arc}' AND t_1h >= date'{iso(start)}' AND t_1h < date'{iso(end)}'", 'order_by': 't_1h ASC', 'limit': PAGE, 'offset': offset, 'timezone': 'UTC'}


def fetch(params):
    with urlopen(BASE + '?' + urlencode(params), timeout=30) as r:
        return json.load(r)


def collect(arc, start, end, get=fetch):
    rows, requests = [], []
    expected = None
    while True:
        p = params_for(arc, start, end, len(rows))
        payload = get(p)
        n, page = payload['total_count'], payload['results']
        if type(n) is not int or n < 0 or n > 10000 or not isinstance(page, list) or len(page) > PAGE:
            raise ValueError('Unexpected response shape or count')
        if expected is None:
            expected = n
        if n != expected:
            raise ValueError('Source count changed during pagination')
        requests.append(p)
        if len(rows) + len(page) > n:
            raise ValueError('Page exceeds reported total')
        rows.extend(page)
        if len(rows) == n:
            return rows, requests
        if not page:
            raise ValueError('Premature empty page')


def audit(rows, arc, start, end):
    keys = set()
    counts = dict(rows=len(rows), expected_hours=int((end-start).total_seconds()/3600), duplicate_rows=0, missing_q=0, missing_k=0, invalid_q=0, invalid_k=0, unknown_state=0, invalid_arc_state=0)
    for r in rows:
        if not set(FIELDS).issubset(r):
            raise ValueError('Required field missing')
        t = utc(r['t_1h'])
        if str(r['iu_ac']) != arc or not start <= t < end or t.minute or t.second or t.microsecond:
            raise ValueError('Unexpected arc or timestamp')
        key = (arc, t)
        counts['duplicate_rows'] += int(key in keys)
        keys.add(key)
        for field in ('q','k'):
            v = r[field]
            if v is None:
                counts['missing_'+field] += 1
            elif type(v) not in (int,float) or not math.isfinite(v) or v < 0 or (field == 'k' and v > 100):
                counts['invalid_'+field] += 1
        counts['unknown_state'] += int(r['etat_trafic'] in ('Inconnu', None))
        counts['invalid_arc_state'] += int(r['etat_barre'] == 'Invalide')
    counts['unique_hours'] = len(keys)
    counts['missing_hours'] = counts['expected_hours'] - len(keys)
    counts['coverage'] = len(keys)/counts['expected_hours']
    return counts


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--arc', required=True)
    p.add_argument('--start', required=True)
    p.add_argument('--end', required=True, help='Exclusive UTC bound')
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    start,end=utc(a.start),utc(a.end)
    if a.output.exists():
        raise FileExistsError(a.output)
    rows, queries = collect(a.arc,start,end)
    report = audit(rows,a.arc,start,end)
    a.output.mkdir(parents=True,exist_ok=False)
    raw=a.output/'records.json'
    raw.write_text(json.dumps(rows,ensure_ascii=False,allow_nan=False,indent=2),encoding='utf-8')
    with (a.output/'records.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS,extrasaction='ignore'); w.writeheader(); w.writerows(rows)
    manifest={'source':BASE,'retrieved_at_utc':iso(datetime.now(timezone.utc)),'start_utc':iso(start),'end_utc_exclusive':iso(end),'arc':a.arc,'queries':queries,'sha256_records_json':hashlib.sha256(raw.read_bytes()).hexdigest(),'audit':report,'licence':'ODbL (verify source terms before redistribution)'}
    (a.output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__ == '__main__':
    main()
