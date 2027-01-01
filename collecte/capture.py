"""Fixed December pilot. Writes to its own directory only. Never fetches any other periods."""
import os, sys, json, time, subprocess, urllib.request, urllib.parse, urllib.error
from pathlib import Path
from datetime import timedelta
from email.utils import parsedate_to_datetime
from persistent_pilot_v50 import Store, EPOCH, micros, clock, digest, validate

BASE='https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/comptages-routiers-permanents/records?'
DB='pilote.sqlite'
CELL=[(str(arc),day) for day in (21,22) for arc in (1,4636,4640)]
DAY=86_400_000_000
PROTO='0e2bd391623cc414705b8bfd71f162e79997434abf46f16b6b21650b4ef60dee'
def check(ok,msg):
    if not ok: raise ValueError(msg)
def stamp(us): return (EPOCH+timedelta(microseconds=us)).isoformat(timespec='microseconds')
def save(p,obj):
    data=json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False)+'\n'
    with Path(p).open('x') as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
def query(arc,d):
    check((arc,d) in CELL,'scope')
    lo,hi=(f'2026-12-{i}T00:00:00Z' for i in [d,d+1])
    q=dict(select='iu_ac,t_1h,q,k,etat_trafic,etat_barre',where=f"iu_ac = '{arc}' AND t_1h >= date'{lo}' AND t_1h < date'{hi}'",order_by='t_1h ASC',limit=100,timezone='UTC')
    return lo,hi,BASE+urllib.parse.urlencode(q)
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a): return None
def receive(folder,arc,day):
    lo,hi,url=query(arc,day)
    name=f'{folder}_{day}_{arc}'
    p=Path(folder)
    req=urllib.request.Request(url,headers={'Accept':'application/json','Cache-Control':'no-cache','Accept-Encoding':'identity','User-Agent':'FITEC-Research/51'})
    entry=dict(id=name,arc=arc,day_utc=day,begin=lo,end=hi,url=url,request_start=clock(),qualified=False)
    monotonic=time.monotonic_ns()
    try:
        try: r=urllib.request.build_opener(NoRedirect()).open(req,timeout=18)
        except urllib.error.HTTPError as ex: r=ex
        with r:
            entry.update(status=r.status,date_header=r.headers.get('Date'),age=r.headers.get('Age'),content_type=r.headers.get('Content-Type'),content_encoding=r.headers.get('Content-Encoding'))
            b=r.read(1_000_001)
            entry.update(receipt=clock(),length=len(b),sha256=digest(b),raw=f'{folder}/{name}.bin')
            with Path(entry['raw']).open('xb') as f:
                f.write(b)
                f.flush()
                os.fsync(f.fileno())
            check(len(b)<=1_000_000,'payload exceeds limit, only prefix preserved')
            check(micros(entry['receipt'])>=micros(entry['request_start']),'clock')
            check(r.status==200,'HTTP status')
            check(r.headers.get_content_type()=='application/json','content type')
            if r.headers.get('Content-Length'): check(len(b)==int(r.headers['Content-Length']),'length')
            records=validate(b,arc,lo,hi,entry['receipt'])
            entry.update(count=len(records),null_q=sum(json.loads(s)['q'] is None for a,t,s in records),null_k=sum(json.loads(s)['k'] is None for a,t,s in records))
            check(len(records)==24,'incomplete UTC day')
            check([t for a,t,s in records]==list(range(micros(lo),micros(hi),3600000000)),'coverage or order')
            entry['qualified']=True
    except Exception as exc:
        entry.update(error=f'{type(exc).__name__} {exc}',error_time=clock())
    entry['elapsed_ns']=time.monotonic_ns()-monotonic
    save(p/(name+'.json'),entry)
    return entry
def args_for(e):
    b=Path(e['raw']).read_bytes()
    check(e['qualified'] and digest(b)==e['sha256'],'raw/ledger')
    return (e['id'],b,e['arc'],e['begin'],e['end'],e['receipt'])
def stage_stop(e):
    check(Store(DB).stage(*args_for(e)),'staging')
    os._exit(73)
def commit(e,crash):
    name=e['id']
    arg=args_for(e)
    sub=None
    if crash:
        sub=subprocess.run([sys.executable,'-B',__file__,'--stage-stop',str(Path(e['raw']).with_suffix('.json'))])
        check(sub.returncode==73,'interruption')
    store=Store(DB)
    if not crash: check(store.stage(*arg),'duplicate')
    with store.connect() as c:
        check(c.execute('SELECT published,witness FROM captures WHERE id=?',(name,)).fetchall()==[(0,None)],'stage not pending')
    before=store.asof(clock())
    recovered=store.recover()
    check(recovered==[name],'unexpected pending deliveries')
    w=store.attest(name)
    check(not store.stage(*arg) and not store.recover() and store.attest(name)==w,'non-idempotent')
    a=store.asof(stamp(w-1))
    b=store.asof(stamp(w))
    check(a==before,'early visibility')
    with store.connect() as c:
        check(c.execute('SELECT published,witness FROM captures WHERE id=?',(name,)).fetchall()==[(1,w)],'not durably attested')
        check(c.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'database damaged')
    return dict(id=name,staged_exit=sub.returncode if sub else None,recovered=recovered,witness=stamp(w),read_after_commit=clock(),n_before=len(a['rows']),n_at=len(b['rows']),n_conflicts=len(b['conflicts']),retry_added=False)
def threshold(items):
    check([(e['arc'],e['day_utc']) for e in items]==CELL and all(e['qualified'] for e in items),'incomplete first sweep')
    return max(micros(e['receipt']) for e in items)+DAY
def gate(items,now):
    t=threshold(items)
    check(micros(now)>=t,'too early, earliest start '+stamp(t))
def run(folder):
    check(digest(Path('protocole.md').read_bytes())==PROTO,'protocol changed')
    if folder=='vague2':
        meta=json.loads(Path('vague1/bilan.json').read_text())
        gate(meta['requests'],clock())
        from controle import audit
        audit(['vague1'])
    else:
        check(folder=='vague1' and not Path(DB).exists(),'refuse overwrite')
    Path(folder).mkdir()
    out={'start':clock(),'python':sys.version,'requests':[],'ingested':[]}
    for arc,day in CELL:
        e=receive(folder,arc,day)
        out['requests'].append(e)
        print(e['id'],e.get('status'),e.get('count'),e.get('error'),e.get('receipt'),flush=True)
        if e['qualified']:
            pub=commit(e,folder=='vague1' and len(out['ingested'])==0)
            out['ingested'].append(pub)
            print(pub,flush=True)
        time.sleep(0.35)
    if folder=='vague1' and len(out['ingested'])==6: out['not_before']=stamp(threshold(out['requests']))
    out['end']=clock()
    save(Path(folder)/'bilan.json',out)
    if len(out['ingested'])!=6: raise SystemExit(2)
    if folder=='vague2':
        save('comparaison.json',audit(['vague1','vague2']))
if __name__=='__main__':
    os.chdir(Path(__file__).resolve().parent)
    if sys.argv[1:]==['--first']: run('vague1')
    elif sys.argv[1:]==['--second']: run('vague2')
    elif len(sys.argv)==3 and sys.argv[1]=='--stage-stop' and not Path(DB).exists():
        stage_stop(json.loads(Path(sys.argv[2]).read_text()))
    else: raise SystemExit('capture.py --first | --second')
