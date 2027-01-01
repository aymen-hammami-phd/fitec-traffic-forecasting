# Collecte FITEC paramétrée — V57

`collecte_v57.py` est la version paramétrée du programme de collecte V51
(`capture.py`), produite pour la clôture définitive V57 (1er janvier 2027)
à la demande de l'audit indépendant de la V56. Les originaux V51 ne sont
pas modifiés : ce programme vit dans la copie de travail V57 et n'écrit
que dans son propre dossier de passe et dans le `pilote.sqlite` de cette
copie.

## Paramètres

```
python3 -B collecte_v57.py --dates AAAA-MM-JJ[,AAAA-MM-JJ...] \
    [--arcs 1,4636,4640] --dossier NOM_DOSSIER
```

- `--dates` : journées UTC à collecter (décembre 2026 uniquement — borne
  imposée par `persistent_pilot_v50.validate`, inchangée).
- `--arcs` : arcs à collecter (défaut : `1,4636,4640`, les arcs du pilote).
- `--dossier` : dossier créé pour la passe (refus si déjà existant) ;
  chaque capture y est archivée brute (`.bin`) avec son journal (`.json`),
  et la passe se termine par `bilan.json`.

## Ce qui est repris à l'identique de capture.py (V51)

- URL figées de l'API Paris Data Explore v2.1 (mêmes `select`, `where`,
  `order_by`, `limit`, `timezone`) ;
- validation stricte des réponses (`validate` : schéma, fenêtre de 24 h,
  couverture horaire complète et ordonnée) ;
- registre SQLite (`Store`) avec staging, épreuve de reprise après
  interruption sur la première capture (sous-processus `--stage-stop`,
  code de sortie 73), récupération, témoin de publication ;
- contrôles d'idempotence et de visibilité dans `commit()` (réingestion
  sans ajout, aucune ligne visible avant le témoin) ;
- vérification de l'empreinte du protocole (`protocole.md`, constante
  `PROTO` de capture.py).

## Ce qui change

- les journées et les arcs sont des paramètres au lieu des constantes
  21/22 décembre 2026 ;
- la porte de 24 h entre vagues n'est pas appliquée : elle ne vaut
  qu'entre deux vagues portant sur les mêmes cellules ; une journée
  nouvelle et distincte n'y est pas soumise.

## Contrôle associé

```
python3 -B controle_v57.py NOM_DOSSIER
```

Rejoue la réingestion de chaque capture du dossier (aucun ajout attendu),
vérifie compteurs, intégrité SQLite (`integrity_check`,
`foreign_key_check`) et visibilité à témoin − 1 / témoin ; écrit
`controle_v57.json` dans le dossier et termine à 0 si tout est conforme.

## Épreuve réelle V57 (1er janvier 2027)

Journée distincte retenue : **2026-12-28 UTC** — première journée complète
disponible après le 22 décembre (les journées des 23 au 27 décembre 2026
sont vides pour les trois arcs dans la source publiée ; sondage conservé
dans les preuves V57). Résultat : 3/3 requêtes HTTP 200, 24/24 heures par
arc, registre porté de 144 à 216 heures uniques, réingestion sans ajout
(3/3), intégrité SQLite `ok`. Voir le rapport de clôture V57.
