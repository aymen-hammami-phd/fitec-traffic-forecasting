# FITEC — V57 : clôture définitive (corrections de l'audit indépendant de la V56)
**1er janvier 2027 — Aymen Hammami — exécution technique Muse.**

## Verdict
Les trois corrections demandées par ChatGPT après son audit indépendant de la V56 sont **apportées et vérifiées** : manifeste principal complété et revérifié, collecte quotidienne rendue paramétrable et éprouvée en réel sur une journée distincte (28 décembre 2026), mémoire corrigé en version **V6.1** (PDF 17 pages et DOCX). Aucune expérience antérieure n'a été répétée ; RC6, le holdout de novembre (ni ouvert ni réexécuté) et toutes les versions antérieures sont intacts. Le **streaming continu reste non démontré**, comme écrit depuis la V56.

## Tableau des corrections
| # | Correction demandée | Traitement | Preuve |
|---|---|---|---|
| 1 | Manifeste principal complété (les deux manifestes secondaires exclus en V56) | Manifeste principal V57 régénéré : **127/127 entrées vérifiées**, couvrant `campagne_v57/SHA256SUMS` et `code_v51/SHA256SUMS` | §1 ci-dessous ; vérification `sha256sum -c` consignée |
| 2 | Collecte quotidienne paramétrable + test réel sur une journée distincte | `collecte_v57.py` (paramètres `--dates`, `--arcs`, `--dossier`) ; test réel le **2026-12-28 UTC** : 3/3 HTTP 200, 24/24 h par arc, idempotence revérifiée | §2 ; dossier `v57_2026-12-28/`, journaux V57 |
| 3a | Mémoire : précision Airbnb du notebook du 7 juin 2024 rétablie | Paragraphe explicite en section 1 de la V6.1, reprenant la formulation d'origine du mémoire V5 (« exercice KNN sur Airbnb, hors périmètre du trafic ») | Mémoire V6.1, §1 |
| 3b | Mémoire : répertoires exacts d'exécution des tests documentés | Nouvelle **annexe G** : 27 tests V51 depuis `code_v51` ; passe RC6 186/186 depuis la racine du dépôt sous l'environnement V46 | Mémoire V6.1, annexe G |

## 1. Manifeste principal complété
Constat d'audit, revérifié dans les faits : l'archive V56 contient 114 fichiers ; son manifeste principal compte 111 entrées et exclut exactement trois fichiers — les deux manifestes secondaires `campagne_v56/SHA256SUMS` (58 entrées, 58/58 OK) et `code_v51/SHA256SUMS` (42 entrées, 42/42 OK) — et le manifeste principal lui-même.
Pour la V57 : le manifeste secondaire de campagne a été régénéré sur la copie `campagne_v57` complétée (**68 entrées, 68/68 OK** au `sha256sum -c`) ; celui de `code_v51` est inchangé (**42/42 OK**). Le manifeste principal V57 couvre alors **127 fichiers sur 127 vérifiés** (`sha256sum -c` : 127 OK, 0 échec), soit la totalité des 128 fichiers de l'archive **à la seule exception du manifeste principal lui-même**, qui ne peut pas contenir sa propre empreinte — c'est l'unique fichier hors manifeste, et il est nommé ici explicitement. Les deux manifestes secondaires y figurent comme entrées ordinaires, avec leurs empreintes.

## 2. Collecte paramétrable et journée distincte du 28 décembre 2026
**Programme.** `collecte_v57.py` généralise `capture.py` (V51) sans modifier les originaux : journées et arcs deviennent des paramètres (`--dates`, `--arcs`, `--dossier`) ; URL, validations (`validate` de `persistent_pilot_v50`), registre SQLite, épreuve de reprise après interruption, contrôles d'idempotence et de visibilité sont repris à l'identique. La porte de 24 h n'est pas appliquée : elle ne vaut qu'entre deux vagues sur les mêmes cellules. `controle_v57.py` rejoue la réingestion et l'intégrité. Livrés dans `collecte_parametree/` et dans `campagne_v57/`.

**Choix de la journée (justification).** Le 23 décembre 2026, suggéré à titre d'exemple, est **vide** : le sondage du 1er janvier 2027 (requêtes identiques au pilote, journal conservé) donne `total_count = 0` pour les journées des **23, 24, 25, 26 et 27 décembre** sur l'arc 1, et 0 également pour les arcs 4636 et 4640 le 23 ; une fenêtre élargie autour du 23 ne contient que les deux dernières heures du 22. La première journée complète disponible après le 22 décembre est donc le **28 décembre 2026 UTC** (24/24 heures pour chacun des trois arcs au sondage) : c'est elle qui a été collectée. Cette lacune de publication de cinq jours est cohérente avec le constat de fraîcheur V54.

**Résultats du test réel** (1er janvier 2027, à partir de 19:31:15 UTC ; copie de campagne partie de l'état qualifié 12 captures / 288 lignes / 144 heures uniques, empreinte de la base avant ajout consignée) :

| Arc | HTTP | Heures | Réception (UTC) | SHA-256 de la réponse brute | q nuls | k nuls |
|---|---|---|---|---|---|---|
| 1 | 200 | 24/24 | 19:31:16.494125 | `f9bf93ad7b0c7c53…` | 24 | 0 |
| 4636 | 200 | 24/24 | 19:31:17.937901 | `3eac1a2115e8e8f0…` | 0 | 0 |
| 4640 | 200 | 24/24 | 19:31:19.173489 | `49138e6576e7ae91…` | 0 | 0 |

- Reprise après interruption réussie sur la première capture (sous-processus `--stage-stop`, code 73, capture récupérée puis attestée) ; visibilité par paliers 144 → 168 → 192 → **216 heures uniques**, 0 conflit.
- **Idempotence** : réingestion séparée des trois captures (`controle_v57.py`, sortie 0) — `retry_added = False` pour 3/3, compteurs inchangés (15 captures, 360 lignes avant et après le contrôle).
- **Intégrité SQLite après ajout** : `PRAGMA integrity_check = ok`, `foreign_key_check` vide, 15/15 captures publiées avec témoin.
- Le débit q de l'arc 1 est nul sur 24/24 heures le 28 décembre également : le constat « q nul systématique de l'arc 1 » vaut désormais sur **trois journées distinctes** (21, 22 et 28 décembre), toujours sans imputation.
- La journée du 28 décembre s'ajoute au dossier de campagne V57 (`campagne_v57/v57_2026-12-28/`) ; les vagues 1 et 2 et l'exécution incrémentale V56 ne sont ni modifiées ni réexécutées. DNS résolu sans erreur dans cet environnement ; interpréteur Python système 3.12.3, comme les campagnes V51/V55/V56 (écart consigné dès la V55 par rapport au 3.13.5 du protocole initial).

## 3. Mémoire corrigé V6.1
Régénéré depuis le générateur corrigé (`build_memoire_v61.py`, dérivé du générateur V6) : DOCX puis PDF via LibreOffice — **PDF de 17 pages** (V6 : 15 pages ; fourchette demandée 15–20 pages respectée).
- **(a) Airbnb** — section 1 : « le notebook daté du 7 juin 2024 figurant dans les pièces de la formation concerne Airbnb — le mémoire V5 (section 2) le décrivait comme un "exercice KNN sur Airbnb, hors périmètre du trafic", et l'audit des pièces 2024 l'identifie de la même façon (certificat professionnel Data Analyst du 25 juin 2024 ; courriel du 7 juin 2024, notebook Airbnb) ». La mention a été retrouvée dans le mémoire V5 (section 2 et référence [3]) et dans les suivis V51/V54/V55, qui la portaient tous ; la V6 l'avait perdue.
- **(b) Répertoires d'exécution** — nouvelle annexe G : les **27 tests V51 se lancent depuis le répertoire `code_v51`** (copie intacte du code V51, manifeste 42/42 ; commande `python -B test_v51.py`), dont la base `pilote.sqlite` contient la seule première vague (6 captures, 144 lignes) — et **non depuis `campagne_v56`**, dont la base contient déjà deux vagues (12 captures, 288 lignes) et où le contrôle de comptage de l'inspection échouerait sans que ce soit un échec des tests ; la passe RC6 **186/186** se lance depuis la **racine du dépôt RC6** (`fitec-traffic-forecasting`, `python -m unittest discover -s tests`) sous l'**environnement V46** (CPython 3.13.5, venv d'installation `venv-install313`, dépendances verrouillées) — passe originale V46 depuis `fitec-v46/work/rc6/fitec-traffic-forecasting`, passe de clôture V56 depuis la copie `rc6-v56`, même environnement.
- La section 6 reçoit en outre le complément factuel V57 (collecte du 28 décembre) et l'annexe C une ligne V57 ; **aucun résultat chiffré antérieur n'est modifié**.

## 4. Livrables V57 (Drive privé FITEC, sans écrasement)
- `Rapport_FITEC_V57_2027-01-01.md` (le présent rapport)
- `FITEC_Memoire_V6_1.pdf` (17 pages) et `FITEC_Memoire_V6_1.docx`
- `collecte_v57.py`, `controle_v57.py`, `README_collecte_v57.md` (code de collecte paramétré)
- `FITEC_Preuve_Journee_2026-12-28_V57.zip` — réponses brutes et journaux de la journée distincte, bilan et contrôle d'idempotence, journal du sondage
- `FITEC_Archive_Reproductible_V57.zip` — archive complète (128 fichiers, manifeste principal 127/127)

## 5. Limites et contraintes
Streaming continu **non démontré** (source en publication différée quotidienne J-1) — inchangé. Fraîcheur des entrées et politique d'âge maximal : limite d'exploitation inchangée. Score historique 2024 non reproduit, conservé séparé. Contraintes respectées : holdout de novembre ni ouvert ni réexécuté ; RC6 non modifié ; versions antérieures toutes conservées ; aucun réentraînement ; aucun coût, aucune publication, aucun e-mail, aucun push GitHub.
