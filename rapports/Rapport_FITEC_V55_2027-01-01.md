# FITEC — V55 : seconde campagne V51 exécutée, réponses stables, pilote local qualifié
**1er janvier 2027 — Aymen Hammami — exécution technique Muse (mission transmise le 1er janvier 2027).**

## Verdict
Le blocage DNS constaté le matin du 1er janvier (V52, V53, V54) est **levé dans l'environnement d'exécution de Muse** : les deux hôtes Paris Data se résolvent et répondent. La seconde campagne prévue par le protocole V51 a été exécutée **une fois, exactement selon le protocole**, sur une copie fraîche vérifiée de l'archive V51. **Les six requêtes réelles ont réussi (6/6 HTTP 200, 24/24 heures par cellule) et les réponses sont octet-identiques à la première vague : aucune révision, aucun conflit.** Le contrôle originel `controle.py --second` passe intégralement (sortie 0). Qualification prononcée, et seulement celle-ci : **pilote local de collecte différée en deux vagues — démontré et stable**. Conformément au protocole V51, deux vagues réussies mesurent la stabilité de six réponses à deux instants ; elles ne qualifient **ni un streaming continu, ni une fréquence de rafraîchissement de la source, ni un SLA**. L'avancement du suivi reste donc **10/12** : la qualification du pilote streaming et la clôture demeurent ouvertes.

## Pièces et intégrité avant exécution
- Archive V51 récupérée dans le dossier Drive privé : SHA-256 **924a30d43d08d3667d23fc4c98d40a44d0ed7f1f3535b409bd619d2cbe1fbda8**, identique à la référence du suivi V54. Manifeste interne vérifié sur copie isolée : **42/42 empreintes conformes** (`sha256sum -c`, sortie 0). La copie source est restée à 42/42 après l'exécution : le lanceur ne modifie pas la source.
- Preuves V54 récupérées : SHA-256 **d697577d9ae5851e190ca5544a7ec1de8d1a2e4c5db2d16b1933a3e7e344506c**, identique à la valeur annoncée dans le suivi V54.
- Contrôle hors ligne préalable sur la copie : `python -B suite.py --check` → sortie 0, `OK 144 143 48 66eabe520a513a6f42b2b5e71e11333452df0c7cbaebdf548a8391d38a0d815e` (144 observations distinctes, 143 occupations acceptées, 48 flux absents), seuil de départ `not_before = 2026-12-29T14:07:17.800140Z`, délai de 24 h très largement écoulé.

## Accès réseau le 1er janvier 2027 au soir
Pré-vérification à **19:04:21 UTC** (20:04 Paris) : `socket.getaddrinfo` résout **opendata.paris.fr** et **parisdata.opendatasoft.com** (une adresse chacun). Aucune erreur -3 dans cet environnement. Le blocage du matin n'est donc pas reproduit ici ; il n'est ni confirmé ni infirmé pour le terminal utilisé par les campagnes V52–V54.

## Seconde campagne — exécution
Commande unique, depuis la racine de la copie vérifiée, le 1er janvier 2027 à **19:04:30 UTC** :
`python -B suite.py --collect` — sortie **0**. (Environnement : CPython **3.12.3** ; l'exécutable `python` est absent, `python3` a été utilisé ; le protocole V51 visait CPython 3.13.5 — écart d'environnement consigné, aucun effet observé sur les contrôles, tous passés.) Le lanceur a créé le dossier frère **FITEC_V52_travail** (nom imposé par le code V51), y a copié les 42 fichiers vérifiés, puis a exécuté en son sein `capture.py --second` (sortie 0) et `controle.py --second` (sortie 0). Manifeste du dossier de travail après campagne : **58/58 fichiers conformes**.

### Les six requêtes (vague 2, hôte opendata.paris.fr, arcs 1/4636/4640, journées UTC des 21 et 22 décembre 2026)
| Cellule | Statut | Enregistrements | q nuls | k nuls | Réception (UTC) | SHA-256 de la réponse brute (début) |
|---|---|---|---|---|---|---|
| vague2_21_1 | 200 | 24 | 24 | 1 | 2027-01-01T19:04:32.067010Z | 307ba22b919c2e13… |
| vague2_21_4636 | 200 | 24 | 0 | 0 | 2027-01-01T19:04:33.937490Z | 9e3ffceddec7b8f7… |
| vague2_21_4640 | 200 | 24 | 0 | 0 | 2027-01-01T19:04:35.471412Z | fcff559364b2b960… |
| vague2_22_1 | 200 | 24 | 24 | 0 | 2027-01-01T19:04:36.594507Z | a663f7a4b7a0719d… |
| vague2_22_4636 | 200 | 24 | 0 | 0 | 2027-01-01T19:04:38.146821Z | 65fb0940f8abd096… |
| vague2_22_4640 | 200 | 24 | 0 | 0 | 2027-01-01T19:04:39.448840Z | b8fdfcb17df265e6… |

Chaque réponse : 24 heures UTC distinctes et ordonnées, `total_count` conforme, type `application/json`, en-têtes `Date` cohérents avec les réceptions locales (écart réception − en-tête Date entre −0,55 s et +0,15 s sur la vague 2 : aucune anomalie d'horloge). La réponse vague2_22_1 a l'empreinte **a663f7a4…**, identique aux deux captures V49 de l'arc 1 du 22 décembre (comparaison historique : octets identiques, 24/24 enregistrements concordants, intervalle ≈ 39,2 h).

### Comparaison des vagues et révisions
- Intervalle entre vagues : **gap_seconds = 363 433,335392 s** (≈ 4 j 4 h 57 min), supérieur au minimum de 24 h.
- Comparaison cellule par cellule : **same_bytes = true pour les 6/6 cellules, changed = [] partout**. Aucune révision de valeur, aucun champ modifié, aucune valeur manquante nouvelle : **conflits = 0**.
- Qualité, sans imputation : sur les 144 heures uniques, **q nul 48** (arc 1 : 48/48 heures sur les deux journées ; arcs 4636 et 4640 : 0), **k nul 1** (arc 1, 21 décembre), occupations exploitables **143/144**. Le q nul de l'arc 1 reste un fait de la source publiée, toujours inexpliqué côté source ; il n'est pas corrigé.

### Idempotence, intégrité SQLite, disponibilité temporelle
- **Idempotence** : pour chacune des 6 captures de la vague 2, la réingestion du même identifiant n'ajoute aucune ligne (`retry_added = False`, 6/6), la récupération ne signale que la capture attendue, et le témoin de publication est stable. Heures uniques après les deux vagues : **144** (les lignes stockées sont 288, soit 2 × 144, rattachées à leurs captures respectives).
- **Intégrité SQLite** : `PRAGMA integrity_check` = **ok** (contrôle direct indépendant et contrôle interne de l'audit), `PRAGMA foreign_key_check` vide, 12 captures toutes publiées, projections vérifiées **288/288**.
- **Disponibilité temporelle** : l'audit vérifie pour les 12 captures que l'état visible une microseconde avant le témoin de publication est identique à l'état antérieur (aucune visibilité anticipée) et que l'état au témoin inclut la capture : **24/24 contrôles de visibilité**. La vue finale au dernier témoin (2027-01-01T19:04:39.585919Z) est identique à la relecture indépendante, et son empreinte de snapshot **66eabe520a513a6f42b2b5e71e11333452df0c7cbaebdf548a8391d38a0d815e** est inchangée par rapport à la vague 1 seule : la seconde vague n'a rien ajouté ni altéré au contenu visible.

### Contrôle originel
`controle.py --second` réexécuté séparément dans le dossier de travail : **sortie 0**, résultat identique à `comparaison.json` (cohérence vérifiée par le programme lui-même). Chiffres de l'audit : waves 2, sqlite ok, raw_checked 12, projections_checked 288, visibility_checks 24, hours_unique 144, open_k 143, null_q 48, null_k 1, conflicts [].

## Conservation et contraintes
RC6, le holdout de novembre (ni ouvert, ni réexécuté, aucune acquisition répétée), le mémoire V5 et toutes les versions antérieures sont **inchangés** ; aucun réentraînement ; aucun coût, aucune publication, aucun e-mail, aucun push. Les campagnes V52/V53/V54 et leurs journaux d'échec sont conservés tels quels : le présent résultat ne les écrase pas et ne réécrit pas leur constat, valable pour leur environnement et leur heure.

## Ce qui reste ouvert
1. Qualification du streaming continu : non démontrée par construction du protocole (captures par lots différées) — étape 10.
2. Clôture du projet — étape 12 ; avancement inchangé **10/12**.
3. Fraîcheur des entrées (constat V54, inchangé) : à l'origine courante, la persistance repose sur la dernière heure du 22 décembre 23:00 UTC, âgée de ≈ 236 h ; l'entrée hebdomadaire 168 h est absente (null) pour les trois arcs. Une politique d'âge maximal et une alerte de fraîcheur restent à décider avant tout déploiement, sans modifier RC6.
4. Le q nul systématique de l'arc 1 reste à expliquer côté source.

## Preuves
Archive `FITEC_Preuve_Seconde_Campagne_V55.zip` — SHA-256 **a27f5654fc71bb2ec3c9d159d6d56a62b6480139c8f71a39e1a5f014f5df4cd8** (74 fichiers, 90 512 octets) : dossier FITEC_V52_travail complet tel que produit par la campagne (réponses brutes des deux vagues, journaux de réception, `vague2/bilan.json`, `comparaison.json`, base `pilote.sqlite`, manifeste 58 entrées) et journaux externes de la présente exécution (test DNS, `--check`, `--collect`, `controle.py --second`, vérifications d'empreintes, contrôle SQLite direct, détail des six requêtes). Rapport et preuves déposés dans le dossier Drive privé FITEC, sans écraser les versions existantes.
