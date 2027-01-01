"""Collecte FITEC paramétrée (V57) — généralisation de capture.py (V51).

Différences avec capture.py, et seulement celles-ci :
- les journées collectées sont des paramètres (--dates AAAA-MM-JJ,...) au lieu
  des 21 et 22 décembre 2026 codés en dur ;
- les arcs sont paramétrables (--arcs 1,4636,4640 par défaut) ;
- le dossier de la passe est paramétrable (--dossier) ;
- aucune porte de 24 h : elle ne s'applique qu'entre deux vagues portant sur
  les mêmes cellules ; une journée nouvelle et distincte n'y est pas soumise.
Tout le reste est repris de capture.py : mêmes URL figées (API Explore v2.1,
mêmes select/where/order_by), mêmes validations (persistent_pilot_v50.validate :
fenêtre décembre 2026, 24 heures, schéma strict), même registre SQLite, même
épreuve de reprise après interruption sur la première capture (stage-stop,
code 73), mêmes contrôles d'idempotence et de visibilité dans commit().
Les originaux V51 ne sont pas modifiés : ce fichier vit dans la copie de
travail V57 et écrit uniquement dans son propre dossier et pilote.sqlite
de cette copie.
"""
import os, sys, json, time, subprocess, argparse, urllib.request, urllib.parse, urllib.error
from pathlib import Path
from datetime import date, timedelta
from persistent_pilot_v50 import Store, EPOCH, micros, clock, digest, validate
from capture import PROTO, check, stamp, save

BASE = 'https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/comptages-routiers-permanents/records?'
DB = 'pilote.sqlite'
DAY_US = 86_400_000_000

def parse_args(argv):
    p = argparse.ArgumentParser(prog='collecte_v57.py')
    p.add_argument('--dates', required=True, help='journées UTC, format AAAA-MM-JJ, séparées par des virgules')
    p.add_argument('--arcs', default='1,4636,4640')
    p.add_argument('--dossier', required=True)
    a = p.parse_args(argv)
    days = [date.fromisoformat(x) for x in a.dates.split(',')]
    arcs = [x.strip() for x in a.arcs.split(',')]
    check(all(x.year == 2026 and x.month == 12 for x in days), 'périmètre du pilote : décembre 2026 uniquement (validate)')
    return days, arcs, a.dossier

def cells(days, arcs):
    return [(arc, d) for d in days for arc in arcs]

def query(arc, d):
    lo = f'{d.isoformat()}T00:00:00Z'
    hi = f'{(d + timedelta(days=1)).isoformat()}T00:00:00Z'
    q = dict(select='iu_ac,t_1h,q,k,etat_trafic,etat_barre',
             where=f"iu_ac = '{arc}' AND t_1h >= date'{lo}' AND t_1h < date'{hi}'",
             order_by='t_1h ASC', limit=100, timezone='UTC')
    return lo, hi, BASE + urllib.parse.urlencode(q)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a): return None

def receive(folder, arc, d):
    lo, hi, url = query(arc, d)
    name = f'{folder}_{d.isoformat()}_{arc}'
    p = Path(folder)
    req = urllib.request.Request(url, headers={'Accept': 'application/json', 'Cache-Control': 'no-cache',
                                               'Accept-Encoding': 'identity', 'User-Agent': 'FITEC-Research/57'})
    entry = dict(id=name, arc=arc, date_utc=d.isoformat(), begin=lo, end=hi, url=url,
                 request_start=clock(), qualified=False)
    monotonic = time.monotonic_ns()
    try:
        try: r = urllib.request.build_opener(NoRedirect()).open(req, timeout=18)
        except urllib.error.HTTPError as ex: r = ex
        with r:
            entry.update(status=r.status, date_header=r.headers.get('Date'), age=r.headers.get('Age'),
                         content_type=r.headers.get('Content-Type'), content_encoding=r.headers.get('Content-Encoding'))
            b = r.read(1_000_001)
            entry.update(receipt=clock(), length=len(b), sha256=digest(b), raw=f'{folder}/{name}.bin')
            with Path(entry['raw']).open('xb') as f:
                f.write(b); f.flush(); os.fsync(f.fileno())
            check(len(b) <= 1_000_000, 'payload exceeds limit, only prefix preserved')
            check(micros(entry['receipt']) >= micros(entry['request_start']), 'clock')
            check(r.status == 200, 'HTTP status')
            check(r.headers.get_content_type() == 'application/json', 'content type')
            if r.headers.get('Content-Length'): check(len(b) == int(r.headers['Content-Length']), 'length')
            records = validate(b, arc, lo, hi, entry['receipt'])
            entry.update(count=len(records),
                         null_q=sum(json.loads(s)['q'] is None for a, t, s in records),
                         null_k=sum(json.loads(s)['k'] is None for a, t, s in records))
            check(len(records) == 24, 'incomplete UTC day')
            check([t for a, t, s in records] == list(range(micros(lo), micros(hi), 3600000000)), 'coverage or order')
            entry['qualified'] = True
    except Exception as exc:
        entry.update(error=f'{type(exc).__name__} {exc}', error_time=clock())
    entry['elapsed_ns'] = time.monotonic_ns() - monotonic
    save(p / (name + '.json'), entry)
    return entry

def args_for(e):
    b = Path(e['raw']).read_bytes()
    check(e['qualified'] and digest(b) == e['sha256'], 'raw/ledger')
    return (e['id'], b, e['arc'], e['begin'], e['end'], e['receipt'])

def stage_stop(e):
    check(Store(DB).stage(*args_for(e)), 'staging')
    os._exit(73)

def commit(e, crash):
    name = e['id']
    arg = args_for(e)
    sub = None
    if crash:
        sub = subprocess.run([sys.executable, '-B', __file__, '--stage-stop', str(Path(e['raw']).with_suffix('.json'))])
        check(sub.returncode == 73, 'interruption')
    store = Store(DB)
    if not crash: check(store.stage(*arg), 'duplicate')
    with store.connect() as c:
        check(c.execute('SELECT published,witness FROM captures WHERE id=?', (name,)).fetchall() == [(0, None)], 'stage not pending')
    before = store.asof(clock())
    recovered = store.recover()
    check(recovered == [name], 'unexpected pending deliveries')
    w = store.attest(name)
    check(not store.stage(*arg) and not store.recover() and store.attest(name) == w, 'non-idempotent')
    a = store.asof(stamp(w - 1))
    b = store.asof(stamp(w))
    check(a == before, 'early visibility')
    with store.connect() as c:
        check(c.execute('SELECT published,witness FROM captures WHERE id=?', (name,)).fetchall() == [(1, w)], 'not durably attested')
        check(c.execute('PRAGMA integrity_check').fetchall() == [('ok',)], 'database damaged')
    return dict(id=name, staged_exit=sub.returncode if sub else None, recovered=recovered, witness=stamp(w),
                read_after_commit=clock(), n_before=len(a['rows']), n_at=len(b['rows']),
                n_conflicts=len(b['conflicts']), retry_added=False)

def run(days, arcs, folder):
    check(digest(Path('protocole.md').read_bytes()) == PROTO, 'protocol changed')
    check(not Path(folder).exists(), 'refuse overwrite of folder')
    Path(folder).mkdir()
    out = {'start': clock(), 'python': sys.version, 'programme': 'collecte_v57.py',
           'dates': [d.isoformat() for d in days], 'arcs': arcs, 'requests': [], 'ingested': []}
    for arc, d in cells(days, arcs):
        e = receive(folder, arc, d)
        out['requests'].append(e)
        print(e['id'], e.get('status'), e.get('count'), e.get('error'), e.get('receipt'), flush=True)
        if e['qualified']:
            pub = commit(e, len(out['ingested']) == 0)
            out['ingested'].append(pub)
            print(pub, flush=True)
        time.sleep(0.35)
    out['end'] = clock()
    save(Path(folder) / 'bilan.json', out)
    if len(out['ingested']) != len(days) * len(arcs): raise SystemExit(2)

if __name__ == '__main__':
    os.chdir(Path(__file__).resolve().parent)
    if len(sys.argv) == 3 and sys.argv[1] == '--stage-stop':
        stage_stop(json.loads(Path(sys.argv[2]).read_text()))
    else:
        d, a, f = parse_args(sys.argv[1:])
        run(d, a, f)
