"""Local delayed-delivery replay, not live streaming or a source authenticity check."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import sqlite3
from src.acquire_pilot import FIELDS, iso, utc
from src.baselines import VAL_END, available_at
from src.select_arcs import START, END, parse

SCHEMA = '''
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS deliveries (
 id TEXT PRIMARY KEY, digest TEXT NOT NULL, received TEXT NOT NULL, n INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS observations (
 delivery TEXT NOT NULL REFERENCES deliveries(id), ordinal INTEGER NOT NULL,
 iu_ac TEXT NOT NULL, t_1h TEXT NOT NULL, q TEXT NOT NULL, k TEXT NOT NULL,
 etat_trafic TEXT NOT NULL, etat_barre TEXT NOT NULL, PRIMARY KEY(delivery,ordinal));
CREATE INDEX IF NOT EXISTS by_hour ON observations(iu_ac,t_1h);
'''


def connect(path, origin):
    if origin not in ('synthetic','external_unverified'):
        raise ValueError('Explicit origin required')
    c=sqlite3.connect(path)
    try:
        c.execute('PRAGMA foreign_keys=ON')
        c.executescript(SCHEMA)
        with c:
            c.execute('INSERT OR IGNORE INTO metadata VALUES (?,?)',('origin',origin))
            if c.execute("SELECT value FROM metadata WHERE key='origin'").fetchone()!=(origin,):
                raise ValueError('Cannot mix origins')
        return c
    except BaseException:
        c.close(); raise


def ingest(c, source, delivery, received):
    """One immutable delivery; same ID+bytes+arrival is a no-op on retry.

    Cross-delivery arc-hour duplicates remain visible to the batch quality policy.
    Caller must reuse the stable delivery ID on retry; no upstream event IDs exist.
    """
    if not isinstance(delivery,str) or not delivery.strip():
        raise ValueError('Nonempty stable delivery ID required')
    receipt=utc(received)
    stamp=receipt.isoformat(timespec="microseconds").replace("+00:00","Z")
    raw=Path(source).read_bytes()
    digest=hashlib.sha256(raw).hexdigest()
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig'),newline=''),strict=True)
    if len(reader.fieldnames or [])!=len(FIELDS) or set(reader.fieldnames or [])!=set(FIELDS):
        raise ValueError('Invalid input schema')
    with c:
        c.execute('BEGIN IMMEDIATE')
        old=c.execute('SELECT digest,received,n FROM deliveries WHERE id=?',(delivery,)).fetchone()
        if old is not None:
            if old[:2]!=(digest,stamp): raise ValueError('Delivery ID conflict')
            return {'status':'retry_noop','rows':old[2],'sha256':digest}
        # Preserve event-time disorder but require monotone simulated receipt order.
        last=c.execute('SELECT MAX(received) FROM deliveries').fetchone()[0]
        if last is not None and receipt < utc(last): raise ValueError('Receipt clock regressed')
        c.execute('INSERT INTO deliveries VALUES (?,?,?,0)',(delivery,digest,stamp))
        n=0
        for row in reader:
            if None in row or any(v is None for v in row.values()): raise ValueError('Malformed row')
            arc,event=parse(row)
            if not START <= event < VAL_END: raise ValueError('Outside authorized period; November sealed')
            if receipt < available_at(event): raise ValueError('Premature simulated arrival')
            n+=1
            c.execute('INSERT INTO observations VALUES (?,?,?,?,?,?,?,?)',
                      (delivery,n,arc,iso(event),*(row[f] for f in FIELDS[2:])))
        if not n: raise ValueError('Empty delivery')
        c.execute('UPDATE deliveries SET n=? WHERE id=?',(n,delivery))
        return {'status':'committed','rows':n,'sha256':digest}


def snapshot(c, path, split, as_of):
    """Export only deliveries received by the cutoff, retaining duplicate groups."""
    start,end={'train':(START,END),'validation':(END,VAL_END)}[split]
    cutoff=utc(as_of)
    # Event stamps are aligned to hours; receipt timestamps may include fractions.
    q='''SELECT o.iu_ac,o.t_1h,o.q,o.k,o.etat_trafic,o.etat_barre,d.received
         FROM observations o JOIN deliveries d ON d.id=o.delivery
         WHERE o.t_1h>=? AND o.t_1h<?
         ORDER BY o.iu_ac COLLATE BINARY,o.t_1h,o.delivery,o.ordinal'''
    with Path(path).open('x',encoding='utf-8',newline='') as f:
        w=csv.writer(f); w.writerow(FIELDS)
        n=0
        for *row,arrival in c.execute(q,(iso(start),iso(end))):
            if utc(arrival)<=cutoff:
                w.writerow(row); n+=1
    return {'rows':n,'split':split,'as_of':iso(cutoff),'sha256':hashlib.sha256(Path(path).read_bytes()).hexdigest()}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',required=True,type=Path); p.add_argument('--origin',required=True,choices=('synthetic','external_unverified'))
    s=p.add_subparsers(dest='command',required=True)
    a=s.add_parser('ingest'); a.add_argument('--input',required=True,type=Path); a.add_argument('--delivery',required=True); a.add_argument('--received',required=True)
    a=s.add_parser('snapshot'); a.add_argument('--output',required=True,type=Path); a.add_argument('--split',required=True,choices=('train','validation')); a.add_argument('--as-of',required=True)
    args=p.parse_args(); c=connect(args.db,args.origin)
    try:
        result=ingest(c,args.input,args.delivery,args.received) if args.command=='ingest' else snapshot(c,args.output,args.split,args.as_of)
        print(json.dumps(result,indent=2))
    finally: c.close()

if __name__=='__main__': main()
