"""Contrôle V57 — réingestion et intégrité après ajout d'une journée distincte.

Pour chaque capture du dossier V57 indiqué : rejoue Store.stage avec les
octets bruts archivés (la réingestion doit retourner False, donc n'ajouter
aucune ligne), vérifie les compteurs avant/après, l'intégrité SQLite
(PRAGMA integrity_check + foreign_key_check), et la visibilité à témoin-1 /
à témoin (aucune ligne de la capture visible avant son témoin de
publication, 24 lignes visibles à partir du témoin).
Écrit controle_v57.json dans le dossier et termine à 0 si tout est conforme.
"""
import json, sqlite3, sys
from pathlib import Path
from persistent_pilot_v50 import Store, digest
from capture import check, stamp

DB = 'pilote.sqlite'

def main(folder):
    meta = json.loads(Path(folder, 'bilan.json').read_text())
    store = Store(DB)
    with store.connect() as c:
        cap0 = c.execute('SELECT count(*) FROM captures').fetchone()[0]
        row0 = c.execute('SELECT count(*) FROM rows').fetchone()[0]
    result = {'dossier': folder, 'captures_avant': cap0, 'lignes_avant': row0, 'par_capture': []}
    ok = True
    for e, pub in zip(meta['requests'], meta['ingested'], strict=True):
        b = Path(e['raw']).read_bytes()
        check(digest(b) == e['sha256'], 'raw damage ' + e['id'])
        added = store.stage(e['id'], b, e['arc'], e['begin'], e['end'], e['receipt'])
        w = pub['witness']
        from persistent_pilot_v50 import micros
        a = store.asof(stamp(micros(w) - 1))
        bb = store.asof(stamp(micros(w)))
        ids_a = {(r['iu_ac'], r['t_1h']) for r in a['rows']}
        ids_b = {(r['iu_ac'], r['t_1h']) for r in bb['rows']}
        new_at_witness = len([k for k in ids_b - ids_a if k[0] == e['arc']])
        rec = {'id': e['id'], 'retry_added': added, 'nouvelles_lignes_au_temoin': new_at_witness,
               'conflits_au_temoin': len(bb['conflicts'])}
        result['par_capture'].append(rec)
        ok = ok and (added is False) and new_at_witness == 24 and len(bb['conflicts']) == 0
    with store.connect() as c:
        cap1 = c.execute('SELECT count(*) FROM captures').fetchone()[0]
        row1 = c.execute('SELECT count(*) FROM rows').fetchone()[0]
        integ = c.execute('PRAGMA integrity_check').fetchall()
        fk = c.execute('PRAGMA foreign_key_check').fetchall()
        unpub = c.execute('SELECT count(*) FROM captures WHERE published!=1 OR witness IS NULL').fetchone()[0]
    result.update({'captures_apres': cap1, 'lignes_apres': row1, 'integrity_check': [r[0] for r in integ],
                   'foreign_key_check': fk, 'captures_non_publiees_ou_sans_temoin': unpub})
    ok = ok and cap1 == cap0 and row1 == row0 and integ == [('ok',)] and fk == [] and unpub == 0
    result['conforme'] = ok
    Path(folder, 'controle_v57.json').write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if not ok: raise SystemExit(1)

if __name__ == '__main__':
    main(sys.argv[1])
