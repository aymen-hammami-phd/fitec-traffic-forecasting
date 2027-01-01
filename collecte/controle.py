"""Audit offline. Distinguish publication witness from confirmed read-back."""
from collections import defaultdict
from contextlib import contextmanager, closing
import sqlite3, json, os, tempfile, sys
from pathlib import Path
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from capture import (CELL,DB,DAY,PROTO,clock,micros,stamp,check,digest,query,threshold,
                     validate,Store,gate,save)
from persistent_pilot_v50 import canonical,EPOCH
from src.select_arcs import usable
from src.baselines import predictions, available_at, HOUR, WEEK

ARCS=['1','4636','4640']
def dt(t): return EPOCH+timedelta(microseconds=t)
def read(p): return json.loads(Path(p).read_text())
def enforce(path):
    for line in Path(path).read_text().splitlines():
        sha,name=line.split('  ',1)
        check(digest(Path(name).read_bytes())==sha,'hash mismatch '+name)
class Reader(Store):
    """Reuse Store.asof without executing CREATE, INSERT or update statements."""
    def __init__(self,path):
        self.path,self.now,self.mode=path,clock,'observed'
    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(Path(self.path).resolve().as_uri()+'?mode=ro',uri=True)) as c:
            c.execute('PRAGMA query_only=ON')
            c.execute('BEGIN')
            try: yield c
            finally: c.rollback()
def groups(entries,cutoff,field):
    # Independent reference, conservative on revisions even if only q changes.
    slots=defaultdict(set)
    for e,pub,data in entries:
        if max(micros(e['receipt']),micros(pub[field]))<=cutoff:
            for a,t,v in data:
                if t<=cutoff: slots[(a,t)].add(v)
    return dict(mode='observed',
                rows=[json.loads(next(iter(v))) for k,v in sorted(slots.items()) if len(v)==1],
                conflicts=[k for k,v in sorted(slots.items()) if len(v)>1])
def view(entries,cutoff):
    # Delay all use up to the independently observed durable certificate read.
    return groups(entries,cutoff,'read_after_commit')
def payload(e,folder,arc,day):
    lo,hi,url=query(arc,day)
    name=f'{folder}_{day}_{arc}'
    check((e['begin'],e['end'],e['url'],e['id'],e['arc'],e['day_utc'])==(lo,hi,url,name,arc,day),'wrong request')
    check(e['raw']==folder+'/'+name+'.bin' and read(folder+'/'+name+'.json')==e,'wrong records')
    check(e['qualified'] is True and e['status']==200 and e['content_type'].split(';')[0]=='application/json','bad http')
    raw=Path(e['raw']).read_bytes()
    check(len(raw)==e['length'] and digest(raw)==e['sha256'],'raw damage')
    rows=validate(raw,arc,lo,hi,e['receipt'])
    check([t for a,t,v in rows]==list(range(micros(lo),micros(hi),3600000000)),'UTC day order/coverage')
    check(e['count']==len(rows)==24,'size')
    for f in ('k','q'):
        check(sum(json.loads(v)[f] is None for a,t,v in rows)==e['null_'+f],'null count')
    return raw,rows
def inspect(folders,path):
    check(folders in (['vague1'],['vague1','vague2']),'invalid mode')
    enforce('empreintes_code.sha256')
    check(digest(Path('protocole.md').read_bytes())==PROTO,'protocol')
    last=micros(Path('protocole.utc').read_text().strip())
    store=Reader(path)
    entries=[]
    with store.connect() as c:
        check(c.execute('PRAGMA integrity_check').fetchall()==[('ok',)] and not c.execute('PRAGMA foreign_key_check').fetchall(),'sqlite')
        check(c.execute('SELECT mode FROM meta').fetchall()==[('observed',)],'mode')
        check(c.execute('SELECT count(*) FROM captures').fetchone()[0]==len(folders)*6,'delivery count')
        check(c.execute('SELECT count(*) FROM rows').fetchone()[0]==len(folders)*144,'row count')
        for folder in folders:
            meta=read(folder+'/bilan.json')
            check(micros(meta['start'])>=last,'start chronology')
            last=micros(meta['start'])
            if folder=='vague1':
                first=meta['requests']
                check(micros(meta['not_before'])==threshold(first),'wrong threshold')
            else: gate(first,meta['start'])
            for (a,d),e,pub in zip(CELL,meta['requests'],meta['ingested'],strict=True):
                raw,rows=payload(e,folder,a,d)
                name=e['id']
                check(pub['id']==name and pub['retry_added'] is False and pub['recovered']==[name],'commit identity')
                check(pub['staged_exit']==(73 if not entries else None),'interruption')
                req,receipt,w,readback=map(micros,(e['request_start'],e['receipt'],pub['witness'],pub['read_after_commit']))
                check(last<=req<=receipt<=w<=readback<=micros(clock()),'clock order')
                last=readback
                record=(name,digest(raw),raw,a,micros(e['begin']),micros(e['end']),receipt,1,w)
                check(c.execute('SELECT id,sha,raw,arc,lo,hi,receipt,published,witness FROM captures WHERE id=?',(name,)).fetchall()==[record],'sqlite metadata')
                check(c.execute('SELECT arc,event,content FROM rows WHERE id=? ORDER BY event',(name,)).fetchall()==rows,'sqlite projection')
                entries.append((e,pub,rows))
                for t,k in [(w-1,'n_before'),(w,'n_at')]:
                    actual=store.asof(stamp(t))
                    check(actual==groups(entries,t,'witness') and len(actual['rows'])==pub[k],'asof '+name)
                check(len(actual['conflicts'])==pub['n_conflicts'],'conflict tally')
            check(last<=micros(meta['end'])<=micros(clock()),'finish chronology')
            last=micros(meta['end'])
    return entries
def history(entries):
    e=entries[3][0]
    b=Path(e['raw']).read_bytes()
    check(e['arc']=='1' and e['day_utc']==22,'V49 scope')
    old=[json.loads(x) for x in Path('v49/delivery_ledger.jsonl').read_text().splitlines()]
    check(len(old)==2,'V49 count')
    results=[]
    for prev in old:
        raw=(Path('v49/raw')/Path(prev['raw_file']).name).read_bytes()
        check(prev['url']==e['url'] and prev['status']==200 and digest(raw)==prev['sha256'] and len(raw)==prev['bytes'],'V49 ledger')
        records=validate(raw,'1',e['begin'],e['end'],prev['receipt_complete_utc'])
        results.append(dict(label=prev['label'],same_bytes=raw==b,matching_records=len(set(records)&set(entries[3][2])),
                            interval_h=(micros(e['receipt'])-micros(prev['receipt_complete_utc']))/3_600_000_000))
    return results
def diff(entries):
    result=[]
    for (a,_,old),(b,_,new) in zip(entries[:6],entries[6:],strict=True):
        changed=[]
        for (arc,t,v),(arc2,t2,v2) in zip(old,new,strict=True):
            check((arc,t)==(arc2,t2),'unaligned comparison')
            if v!=v2:
                x,y=json.loads(v),json.loads(v2)
                changed.append(dict(arc=arc,hour=stamp(t),changes={k:[x[k],y[k]] for k in x if x[k]!=y[k]}))
        result.append(dict(first=a['id'],second=b['id'],same_bytes=a['sha256']==b['sha256'],changed=changed))
    return result
def audit(folders,path=DB):
    records=inspect(folders,path)
    cut=micros(records[-1][1]['read_after_commit'])
    final=view(records,cut)
    check(final==Reader(path).asof(stamp(cut)),'final visibility')
    rows=final['rows']
    per_arc=[]
    for arc in ARCS:
        data=[r for r in rows if r['iu_ac']==arc]
        per_arc.append(dict(arc=arc,hours=len(data),open_k=sum(usable(r) for r in data),
            missing_q=sum(r['q'] is None for r in data),missing_k=sum(r['k'] is None for r in data)))
    reports=[]
    for e,pub,rr in records:
        receipt=micros(e['receipt'])
        server_delta=None
        if e['date_header']:
            try: server_delta=(dt(receipt)-parsedate_to_datetime(e['date_header'])).total_seconds()
            except (TypeError,ValueError,OverflowError): pass
        reports.append(dict(id=e['id'],count=len(rr),null_q=e['null_q'],null_k=e['null_k'],
            http_elapsed_s=e['elapsed_ns']/1e9,receipt_to_read_s=(micros(pub['read_after_commit'])-receipt)/1e6,
            receipt_minus_date_header_s=server_delta))
    result=dict(waves=len(folders),sqlite='ok',raw_checked=len(records),projections_checked=24*len(records),
             visibility_checks=2*len(records),hours_unique=len(rows),open_k=sum(usable(r) for r in rows),
             null_q=sum(r['q'] is None for r in rows),null_k=sum(r['k'] is None for r in rows),
             conflicts=[(a,stamp(t)) for a,t in final['conflicts']],arcs=per_arc,
             history_v49=history(records),timings=reports,cutoff=stamp(cut),snapshot_sha=digest(canonical(final).encode()),
             earliest_second=stamp(threshold([e for e,p,r in records[:6]])))
    if len(folders)>1:
        result['gap_seconds']=(micros(records[6][0]['request_start'])-max(micros(e['receipt']) for e,p,r in records[:6]))/1e6
        result['comparison']=diff(records)
        check(result['gap_seconds']>=86400 and sum(len(x['changed']) for x in result['comparison'])==len(final['conflicts']),'wave gap/revisions')
        result['consumer']=consume(records,cut)
    return result
def eligible(records,at):
    check(at<=micros(clock()),'future cutoff')
    seen=view(records,at)
    good={a:{} for a in ARCS}
    for r in seen['rows']:
        t=dt(r['t_1h'])
        if usable(r) and available_at(t)<=dt(at):
            good[r['iu_ac']][t]=float(r['k'])
    return good
def consume(records,at):
    # For exact-hour evaluation only use a past origin. Current data also
    # feed a separate diagnostic for the weekly feature of the next full hour.
    now=dt(at)
    hour=now.replace(minute=0,second=0,microsecond=0)
    old=eligible(records,micros(hour.isoformat()))
    values=eligible(records,at)
    items=[]
    for arc in ARCS:
        start=hour+HOUR
        target,issue,past,src=next(predictions(old[arc],start,start+HOUR))
        check(issue==hour and target==start and all(t is None or t<=issue for t in src.values()),'alignment')
        series=values[arc]
        # At current cutoff, persistence has no need for a rounded target.
        # The weekly lookup is done separately, with an aligned key. No score.
        _,origin,raw,sources=next(predictions(series,now+HOUR,now+2*HOUR))
        t=sources['persistence']
        check(origin==now and t==max(series,default=None) and (t is None or available_at(t)<=origin),'persistence source')
        weekly=start-WEEK
        items.append(dict(arc=arc,usable=len(series),last_event=t.isoformat() if t else None,
            age_hours=(now-t).total_seconds()/3600 if t else None,persistence_input=raw['persistence'],
            weekly_feature_hour=weekly.isoformat(),weekly_input=series.get(weekly),
            previous_aligned_origin=issue.isoformat(),available_at_previous_origin=len(old[arc]),
            previous_origin_features=past))
    return dict(cutoff=now.isoformat(),policy='durable read AND D+2 Paris AND open valid occupancy, conflicts removed',
                kind='features only / no score',arcs=items)
def export_atomic(path,data,interrupt=False):
    """All-or-nothing publication on a local filesystem supporting hard links."""
    path=Path(path)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.pending-')
    try:
        with os.fdopen(fd,'wb') as f:
            n=len(data)//2
            f.write(data[:n])
            if interrupt: raise InterruptedError('mid-write')
            f.write(data[n:])
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp,path)
        d=os.open(path.parent,os.O_RDONLY)
        try: os.fsync(d)
        finally: os.close(d)
    finally: os.unlink(tmp)
def offline():
    folders=['vague1']
    ar=audit(folders)
    check(read('audit.json')==ar,'report consistency')
    rec=inspect(folders,DB)
    consumer=read('entrees.json')
    check(consume(rec,micros(consumer['cutoff']))==consumer,'consumer consistency')
    check(digest(Path('snapshot.json').read_bytes())==ar['snapshot_sha'],'snapshot integrity')
    print('OK',ar['hours_unique'],ar['open_k'],ar['null_q'],ar['snapshot_sha'])
if __name__=='__main__':
    os.chdir(Path(__file__).resolve().parent)
    if sys.argv[1:]==['--second']:
        r=audit(['vague1','vague2'])
        check(json.loads(canonical(r))==read('comparaison.json'),'comparison mismatch')
        print(json.dumps(r,indent=2))
    elif not sys.argv[1:]: offline()
    else: raise SystemExit('controle.py [--second]')
