# FITEC — V56 : audit cumulatif et clôture du projet
**1er janvier 2027 — Aymen Hammami — exécution technique Muse (mission de clôture validée par Aymen le 1er janvier 2027).**

## Verdict de clôture
Le projet FITEC est **clos en V56**. L'objectif opérationnel final retenu par Aymen est la **collecte incrémentale quotidienne** adaptée au rythme de publication J-1 de Paris Data : elle est **qualifiée** par deux campagnes réelles complètes (V51 vague 1, V55 vague 2) et par une troisième exécution incrémentale de clôture (V56), toutes idempotentes et sans conflit. Le **streaming continu n'est pas démontré** et est inscrit comme limite explicite : Paris Data publie en différé (cadence déclarée J-1), aucun flux temps réel garanti n'existe côté source. Les tests de non-régression sont au niveau de référence : **RC6 186/186 (sortie 0)**, tests V51 **27/27 (sortie 0)**. Avancement final : **12/12** — étape 10 prononcée « collecte incrémentale quotidienne qualifiée ; streaming continu non démontré », étape 12 « clôture » prononcée par le présent rapport et le mémoire V6.

## 1. Audit cumulatif (V35 → V55) — ce qui est démontré
| Élément | Résultat vérifié | Preuve |
|---|---|---|
| Transfert privé GitHub RC6 | 45 fichiers, dépôt privé, commit 6b785578… | V35/V36 |
| Holdout de novembre 2026 (gelé, jamais réexécuté depuis) | HGB MAE 3,0539 pp / RMSE 5,8520 pp (n = 13 993) contre hebdomadaire 3,1244 / 6,5178 ; gains descriptifs 2,25 % / 10,21 % | V32/V33, mémoire V5 §13 |
| Validation sept.–oct. 2026 | HGB MAE 4,288 pp sur 51 342 observations communes | mémoire V5 |
| Installation indépendante (V46) | 10/10 wheels vérifiés contre PyPI, installation hors ligne verrouillée, imports 10/10 | V46 |
| Tests RC6 | 186/186, sortie 0 (V46, CPython 3.13.5) | V46 |
| Pilote réel V49 | arc 1 / 22 déc. 2026, 2 captures octet-identiques, q null 24/24 | V49 |
| Campagne V51 vague 1 | 144/144 lignes, 143/144 occupations exploitables, tests 27/27, reprise après interruption réussie, charge synthétique 5 760 lignes | V51 |
| Audit de disponibilité V54 | 270/270 décisions concordantes ; persistance 267/270 (98,89 %) ; hebdomadaire 96/270 (35,56 %) | V54 |
| Campagne V55 vague 2 | 6/6 HTTP 200, réponses octet-identiques à la vague 1, 0 conflit, idempotence 6/6, SQLite ok, projections 288/288, visibilité 24/24 | V55 |
| Exécution incrémentale V56 | 3ᵉ exécution complète, sortie 0, réponses toujours octet-identiques (mêmes SHA-256), intervalle 364 457,9 s, conflits 0, manifeste 58/58 | présent rapport |
Ce qui n'est **pas** démontré : le streaming continu ; le score historique 2024 (281 609 observations, 0,887 annoncé) n'a jamais été reproduit et reste séparé ; aucune significativité statistique des écarts de modèles n'est établie (écarts descriptifs).

## 2. Les deux campagnes réelles et le garde-fou de fraîcheur
Les vagues 1 (28 décembre 2026) et 2 (1er janvier 2027, V55) portent sur les mêmes six cellules (arcs 1, 4636, 4640 ; journées UTC des 21 et 22 décembre 2026). Comparaison : `same_bytes = true` pour 6/6 cellules, `changed = []`, **conflits = 0**, aucune révision de la source. L'exécution V56 du 1er janvier 2027 à 19:21 UTC a reproduit une troisième fois les six réponses, **avec des empreintes SHA-256 identiques à celles de la vague 2**. Garde-fou de fraîcheur (constats V54/V55, écrits sans imputation) : à l'origine courante du 1er janvier, la persistance repose sur la dernière heure du 22 décembre 23:00 UTC, âgée d'environ **236 h** ; l'entrée hebdomadaire (168 h) est **absente** pour les trois arcs ; le **q de l'arc 1 est nul sur 48/48 heures** (et k nul 1 fois) — fait de la source publiée, inexpliqué côté source, jamais corrigé ni imputé. Conséquence opérationnelle inscrite au mémoire V6 : toute exploitation doit appliquer une politique d'âge maximal des entrées et une alerte de fraîcheur, sans modifier RC6.

## 3. Qualification du pipeline de collecte incrémentale quotidienne
Le pipeline V51 (`suite.py` → `capture.py` → `controle.py`, registre SQLite, témoins de publication, contrôle de visibilité anti-fuite) fonctionne en mode incrémental : chaque exécution n'ajoute que ce qui manque, la réingestion d'une capture existante n'ajoute aucune ligne (`retry_added = False`, 6/6 à chaque vague), et le contrôle originel tranche l'intégrité (SQLite `ok`, projections 288/288, visibilité 24/24). Démonstration V56 : sur une copie fraîche vérifiée (manifeste 42/42), `python -B suite.py --collect` → **sortie 0**, `controle.py --second` réexécuté séparément → **sortie 0**, manifeste du dossier de travail **58/58**. Ce mode est adapté au rythme réel de la source (publication quotidienne J-1, 13 mois glissants, licence ODbL) : une passe quotidienne suffit. **Cette qualification vaut pour la collecte différée/incrémentale ; elle ne vaut pas pour un streaming continu**, qui exigerait un flux source qui n'existe pas.

## 4. Tests d'intégration et de non-régression (V56, sur copies)
| Suite | Avant (référence) | Après (V56) | Sortie |
|---|---|---|---|
| RC6 `python -m unittest discover -s tests` (CPython 3.13.5, venv V46) | 186/186 OK (V46) | **186/186 OK** (6,7 s) | 0 |
| V51 `test_v51.py` | 27/27 OK (V51) | **27/27 OK** | 0 |
| `suite.py --check` | OK 144 143 48, snapshot 66eabe52… | identique | 0 |
| `controle.py --second` (campagne V56) | sortie 0 (V55) | **sortie 0**, comparaison identique | 0 |
Aucune régression. Deux tentatives initiales de lancement des tests RC6 ont échoué pour des raisons d'environnement (mauvais répertoire de travail, puis venv sans numpy) ; elles sont consignées dans les journaux et ne correspondent à aucun échec de test : la passe de référence, dans l'environnement exact de V46, est 186/186.

## 5. Tableau des objectifs atteints et des limites résiduelles
| Objectif | Statut |
|---|---|
| Reconstruction expérimentale et comparaison de modèles (validation + holdout gelé) | **Atteint** — HGB supérieur aux deux références sur novembre, sans réglage après test |
| Pipeline batch/SQL traçable et reproductible | **Atteint** — RC6, 186/186 tests, installation indépendante V46 |
| Collecte réelle Paris Data reproductible | **Atteint** — deux campagnes + une exécution incrémentale, octet-identiques, idempotentes |
| Disponibilité temporelle sans fuite | **Atteint** — 24/24 contrôles de visibilité, 270/270 décisions V54 |
| Collecte incrémentale quotidienne (objectif opérationnel final) | **Qualifiée** |
| Streaming continu temps réel | **Non démontré — limite explicite** (la source publie en J-1) |
| Fraîcheur des entrées en exploitation | **Limite** — persistance âgée d'environ 236 h au 1er janvier ; politique d'âge maximal et alerte à appliquer avant tout déploiement |
| q nul systématique de l'arc 1 | **Limite** — fait source inexpliqué, aucune imputation |
| Score historique 2024 (0,887) | **Non reproduit** — conservé séparé, non comparable |
| Significativité statistique des écarts | **Non établie** — écarts descriptifs |

## 6. Livrables V56 (Drive privé FITEC, sans écrasement)
- `Rapport_FITEC_V56_2027-01-01.md` (le présent rapport)
- `FITEC_Memoire_V6.pdf` et `FITEC_Memoire_V6.docx` — mémoire final, français
- `README_FITEC_V56.md` — README anglais final
- `FITEC_Archive_Reproductible_V56.zip` — code V51, scripts des campagnes, rapports V55 et V56, mémoire V6, README, journaux V56, manifeste SHA256SUMS vérifié
Contraintes respectées : RC6, holdout de novembre (ni ouvert ni réexécuté), mémoire V5 et toutes les versions antérieures préservés ; aucun réentraînement ; aucun coût, aucune publication, aucun e-mail, aucun push.
