"""Local synthetic micro-batch load exercise. No network or observed input."""
import tempfile, queue, threading, time, json, statistics, resource, sys, platform
from pathlib import Path
from persistent_pilot_v50 import Store, canonical, digest, clock
from capture import check
PAGE=24
N=240
MAXQ=8
MIB=1024**2
BEGIN='2026-12-21T00:00:00Z'
END='2026-12-22T00:00:00Z'
REC='2026-12-23T12:00:00Z'
def item(i):
    arc=str(9_000_000+i)
    data=[dict(iu_ac=arc,t_1h=f'2026-12-21T{h:02d}:00:00Z',q=h,k=(h+i)%90,etat_trafic='synthetic',etat_barre='Ouvert') for h in range(PAGE)]
    return ('SYN-'+arc,canonical(dict(total_count=PAGE,results=data)).encode(),arc,BEGIN,END,REC)
def report():
    check(sys.platform.startswith('linux'),'Linux only: ru_maxrss reported in KiB')
    old,hard=resource.getrlimit(resource.RLIMIT_AS)
    lim=384*MIB
    resource.setrlimit(resource.RLIMIT_AS,(lim if old==-1 else min(lim,old),hard))
    started=clock()
    with tempfile.TemporaryDirectory() as d:
        db=Store(Path(d)/'s.sqlite',mode='synthetic',now=lambda:REC)
        q=queue.Queue(MAXQ)
        stop=threading.Event()
        begin=threading.Event()
        log=[]; failures=[]
        def consumer():
            try:
                check(begin.wait(10),'producer did not start')
                while True:
                    entry=q.get(timeout=20)
                    if entry is None: return
                    idx,b,emit=entry
                    t0=time.monotonic_ns()
                    check(db.stage(*b),'lost write')
                    db.publish(b[0]);db.attest(b[0])
                    end=time.monotonic_ns()
                    log.append(dict(id=idx,process_ms=(end-t0)/1e6,enqueue_to_finish_ms=(end-emit)/1e6))
            except BaseException as e:
                failures.append(repr(e))
                stop.set()
        th=threading.Thread(target=consumer,daemon=True)
        th.start()
        wait_count=peak=0; wait_ns=0
        start=time.monotonic_ns()
        for i in range(N):
            check(not stop.is_set(),failures)
            b=item(i)
            unit=(i,b,time.monotonic_ns())
            try: q.put_nowait(unit)
            except queue.Full:
                wait_count+=1
                begin.set()
                before=time.monotonic_ns()
                q.put(unit,timeout=20)
                wait_ns+=time.monotonic_ns()-before
            peak=max(peak,q.qsize())
        q.put(None,timeout=20)
        th.join(20)
        elapsed=(time.monotonic_ns()-start)/1e9
        check(not th.is_alive() and not failures and len(log)==N,'incomplete')
        final=db.asof(REC)
        check(not final['conflicts'] and len(final['rows'])==PAGE*N,'lost rows')
        with db.connect() as c:
            check(c.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'integrity')
            check(c.execute('SELECT count(*) FROM captures WHERE witness IS NOT NULL').fetchone()[0]==N,'captures')
        peak_rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
        check(peak_rss<128 and peak==MAXQ and wait_count>0,'synthetic thresholds')
        times=[r['process_ms'] for r in log]
        return dict(start=started,end=clock(),mode='synthetic',protocol_hash=digest(Path('protocole_charge.md').read_bytes()),
            python=platform.python_version(),batches=N,events=PAGE*N,seconds=elapsed,events_per_second=(PAGE*N)/elapsed,
            rss_mib=peak_rss,address_limit_mib=resource.getrlimit(resource.RLIMIT_AS)[0]/MIB,queue_max=peak,put_waits=wait_count,
            put_wait_s=wait_ns/1e9,process_median_ms=statistics.median(times),process_p95_ms=sorted(times)[227],
            integrity='ok',failures=failures,per_batch=log)
if __name__=='__main__': print(json.dumps(report(),indent=2))
