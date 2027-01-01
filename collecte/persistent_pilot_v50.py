"""Candidate December pilot; no RC6 imports. Python standard library only.
A publication witness is a conservative observation of committed publication,
not the exact commit time. No witness is inferred from historical event times.
"""
import hashlib, json, math, re, sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

EPOCH = datetime(1970,1,1,tzinfo=timezone.utc)
START = datetime(2026,12,1,tzinfo=timezone.utc)
END = datetime(2027,1,1,tzinfo=timezone.utc)
STAMP = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})', re.ASCII)
FIELDS = {'iu_ac','t_1h','q','k','etat_trafic','etat_barre'}

def micros(s):
    if not isinstance(s,str) or not STAMP.fullmatch(s) or s.endswith('-00:00'):
        raise ValueError('explicit offset required')
    if not s.endswith('Z') and (int(s[-5:-3])>23 or int(s[-2:])>59):
        raise ValueError('invalid offset')
    d=datetime.fromisoformat(s.replace('Z','+00:00')).astimezone(timezone.utc)-EPOCH
    return (d.days*86400+d.seconds)*1000000+d.microseconds

def clock(): return datetime.now(timezone.utc).isoformat(timespec='microseconds')
def digest(b): return hashlib.sha256(b).hexdigest()
def canonical(o): return json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)

def validate(body,arc,begin,end,receipt):
    lo,hi,r=map(micros,(begin,end,receipt))
    if not (micros(START.isoformat())<=lo<hi<=micros(END.isoformat())) or hi-lo>24*3600*10**6:
        raise ValueError('December pilot only; at most 24 hours')
    if not isinstance(arc,str) or not re.fullmatch(r'0|[1-9][0-9]*',arc,re.ASCII): raise ValueError('arc')
    if not isinstance(body,bytes) or len(body)>1000000: raise ValueError('body bounds')
    def no_dupes(pairs):
        d={}
        for k,v in pairs:
            if k in d: raise ValueError('duplicate JSON key')
            d[k]=v
        return d
    p=json.loads(body,object_pairs_hook=no_dupes)
    rows=p['results']
    if type(p['total_count']) is not int or not isinstance(rows,list) or p['total_count']!=len(rows) or not 1<=len(rows)<=24:
        raise ValueError('empty, truncated or oversized payload')
    out=[]; seen=set()
    for row in rows:
        if set(row)!=FIELDS or str(row['iu_ac'])!=arc or isinstance(row['iu_ac'],bool): raise ValueError('schema/scope')
        t=micros(row['t_1h'])
        if not lo<=t<hi or t>r or t%(3600*10**6) or t in seen: raise ValueError('event window/order/duplicate')
        seen.add(t)
        for f in ('q','k'):
            v=row[f]
            if v is not None and (type(v) not in (int,float) or not math.isfinite(v) or v<0 or (f=='k' and v>100)):
                raise ValueError('invalid measurement')
        for f in ('etat_trafic','etat_barre'):
            if row[f] is not None and not isinstance(row[f],str): raise ValueError('invalid category')
        normalized={**row,'iu_ac':arc,'t_1h':t,**{f:float(row[f]) if row[f] is not None else None for f in ('q','k')}}
        out.append((arc,t,canonical(normalized)))
    return out

class Store:
    def __init__(self,path,*,mode='observed',now=clock):
        if mode not in ('observed','archive_replay','synthetic'): raise ValueError('mode')
        self.path,self.now,self.mode=path,now,mode
        with self.connect() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS meta(mode TEXT NOT NULL PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS captures(id TEXT PRIMARY KEY, sha TEXT NOT NULL, raw BLOB NOT NULL,
              arc TEXT NOT NULL, lo INTEGER NOT NULL, hi INTEGER NOT NULL, receipt INTEGER NOT NULL,
              published INTEGER NOT NULL DEFAULT 0 CHECK(published IN (0,1)), witness INTEGER,
              CHECK(witness IS NULL OR (published=1 AND witness>=receipt)));
            CREATE TABLE IF NOT EXISTS rows(id TEXT REFERENCES captures(id), arc TEXT, event INTEGER, content TEXT,
              PRIMARY KEY(id,arc,event));''')
            c.execute('INSERT OR IGNORE INTO meta VALUES (?)',(mode,))
            if c.execute('SELECT mode FROM meta').fetchall()!=[(mode,)]: raise ValueError('mixed evidence modes')
    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.path,timeout=10)
        try:
            c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA synchronous=FULL')
            with c: yield c
        finally: c.close()
    def stage(self,id,body,arc,begin,end,receipt):
        if not isinstance(id,str) or not id: raise ValueError('capture ID')
        if micros(receipt)>micros(self.now()): raise ValueError('future receipt')
        rows=validate(body,arc,begin,end,receipt)
        values=(digest(body),body,arc,micros(begin),micros(end),micros(receipt))
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            old=c.execute('SELECT sha,raw,arc,lo,hi,receipt FROM captures WHERE id=?',(id,)).fetchone()
            if old is not None:
                if old!=values: raise ValueError('capture ID collision')
                return False
            c.execute('INSERT INTO captures(id,sha,raw,arc,lo,hi,receipt) VALUES (?,?,?,?,?,?,?)',(id,*values))
            c.executemany('INSERT INTO rows VALUES (?,?,?,?)',[(id,*row) for row in rows])
        return True
    def publish(self,id):
        # Atomic publication gate; verifies stored payload and row projection before commit.
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            r=c.execute('SELECT sha,raw,arc,lo,hi,receipt,published FROM captures WHERE id=?',(id,)).fetchone()
            if not r: raise KeyError(id)
            sha,body,arc,lo,hi,receipt,published=r
            if digest(body)!=sha: raise ValueError('stored payload corruption')
            from datetime import timedelta
            fmt=lambda us:(EPOCH+timedelta(microseconds=us)).isoformat()
            expected=sorted(validate(body,arc,fmt(lo),fmt(hi),fmt(receipt)))
            if c.execute('SELECT arc,event,content FROM rows WHERE id=? ORDER BY arc,event',(id,)).fetchall()!=expected:
                raise ValueError('stored projection corruption')
            if not published: c.execute('UPDATE captures SET published=1 WHERE id=?',(id,))
    def attest(self,id):
        # Fresh connection sees publication committed; witness is conservative.
        with self.connect() as c:
            r=c.execute('SELECT published,receipt,witness FROM captures WHERE id=?',(id,)).fetchone()
            if not r or not r[0]: raise ValueError('not published')
            if r[2] is not None: return r[2]
            w=micros(self.now())
            if w<r[1]: raise ValueError('clock before receipt')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            c.execute('UPDATE captures SET witness=? WHERE id=? AND published=1 AND witness IS NULL',(w,id))
            return c.execute('SELECT witness FROM captures WHERE id=?',(id,)).fetchone()[0]
    def recover(self):
        with self.connect() as c: pending=[r[0] for r in c.execute('SELECT id FROM captures WHERE witness IS NULL ORDER BY id')]
        for id in pending: self.publish(id);self.attest(id)
        return pending
    def asof(self,decision):
        d=micros(decision)
        if d>micros(self.now()): raise ValueError('future decision')
        with self.connect() as c:
            rows=c.execute('''SELECT DISTINCT r.arc,r.event,r.content FROM rows r JOIN captures c ON r.id=c.id
                WHERE c.published=1 AND c.receipt<=? AND c.witness<=? AND r.event<=? ORDER BY r.arc,r.event,r.content''',(d,d,d)).fetchall()
        groups={}
        for a,t,v in rows: groups.setdefault((a,t),[]).append(v)
        return {'mode':self.mode,'rows':[json.loads(v[0]) for v in groups.values() if len(v)==1],
                'conflicts':[k for k,v in groups.items() if len(v)>1]}
