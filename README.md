# FITEC — Prévision du trafic routier à Paris

*English version: [README_FITEC_V56.md](README_FITEC_V56.md)*

**README final — Version V56, 1er janvier 2027 — Aymen Hammami**
Statut du projet : **clôturé**. Ce package de dépôt documente une reconstruction complète d'un projet de formation de 2024 sur les comptages routiers permanents parisiens (données ouvertes Paris Data, licence ODbL), une évaluation indépendante gelée, et un pipeline de collecte de données réelles qualifié.

## Ce que le projet démontre

- **Prévision, évaluée honnêtement.** Un modèle HistGradientBoosting entraîné uniquement sur janvier–août 2026, avec des hyperparamètres fixés sur la validation de septembre–octobre, a été évalué **une seule fois** sur un holdout de novembre 2026 gelé (jamais rouvert, jamais réexécuté) : MAE **3,0539 pp** / RMSE **5,8520 pp** contre 3,1244 / 6,5178 pour le naïf hebdomadaire et 5,7837 / 10,2303 pour la persistance, sur un support commun de 13 993 heures-arc (46,27 % de la grille théorique). Les gains sont descriptifs ; aucune significativité statistique n'est revendiquée.
- **Reproductibilité.** La base de code RC6 réussit **186/186 tests unitaires** (CPython 3.13.5, installation hors ligne verrouillée par empreintes, vérifiée roue par roue par rapport aux empreintes officielles de PyPI — V46, revérifiée à la clôture V56 avec zéro régression). Le code de campagne réussit **27/27 tests**.
- **Collecte réelle, deux fois plus une.** Deux campagnes complètes de collecte contre l'API Paris Data en production (vague 1 : 28 déc. 2026 ; vague 2 : 1er janv. 2027), sur 6 cellules fixes (arcs 1, 4636, 4640 × jours UTC des 21–22 déc. 2026), ont renvoyé des **réponses identiques à l'octet** (0 révision, 0 conflit). Une troisième exécution incrémentale à la clôture a reproduit à nouveau les mêmes empreintes SHA-256. La réingestion est idempotente (6/6), l'intégrité SQLite est `ok`, les projections sont conformes à 288/288, et 24/24 contrôles de visibilité confirment qu'aucune donnée n'est visible avant son horodatage témoin de publication.
- **Objectif qualifié : collecte incrémentale quotidienne.** Le pipeline est qualifié pour un régime **incrémental quotidien**, en accord avec la cadence réelle de publication de la source (quotidienne, J-1, 13 mois glissants).

## Ce que le projet ne démontre PAS — limites explicites

- **Le streaming continu n'est PAS démontré.** Paris Data publie des lots quotidiens différés ; aucun flux temps réel n'existe côté source. Toute affirmation de streaming sur cette source serait fausse.
- **Fraîcheur.** À la clôture (1er janv. 2027), l'entrée de persistance reposait sur une dernière observation vieille d'environ **236 heures**, et l'entrée hebdomadaire de 168 h était absente pour les trois arcs pilotes. Les déploiements doivent appliquer une politique d'âge maximal avec une alerte de fraîcheur ; ce garde-fou est spécifié, non implémenté dans RC6.
- **Le débit de l'arc 1 est systématiquement nul** dans la source publiée (q nul sur 48/48 heures, k nul une fois). Inexpliqué côté source ; jamais imputé ni corrigé.
- **Le score historique de 2024 (0,887, 281 609 observations) n'a pas été reproduit** et est conservé strictement séparé de tous les résultats 2026.

## Architecture

```
raw exports (immutable, SHA-256 registered)
  → reconciliation → SQLite staging (one row per source record, raw text + UTC hour)
  → quality table (hourly counts, duplicates, missing values)
  → arc/example selection (frozen cohorts; November can never enter the validation runner)
  → model comparison on common support (persistence, weekly naive, HistGradientBoosting)
collection pipeline (V51 code, standard library only):
  suite.py → capture.py (frozen URLs, raw archiving, receipts, durable read-back witnesses)
           → controle.py (SQLite integrity, projections, pre-publication visibility checks)
```

## Reproduction

1. **Code scientifique (RC6).** Installer CPython 3.13.5 ; créer un venv neuf ; installer hors ligne les dix dépendances verrouillées à partir de roues vérifiées (`requirements-lock` avec des entrées `--hash=sha256:`, voir la preuve V46) ; provisionner les quatre fichiers de preuves JSON privés V15 ; lancer `python -m unittest discover -s tests` → attendu : `Ran 186 tests … OK`.
2. **Campagnes de collecte.** À partir d'une copie vérifiée de l'archive V51 (manifeste 42/42), lancer `python -B suite.py --check` (contrôle hors ligne ; empreinte d'instantané attendue `66eabe52…`), puis `python -B suite.py --collect` (effectue la collecte de la deuxième vague une fois le délai minimal de 24 h écoulé), puis `python -B controle.py --second` → code de sortie 0 attendu avec `conflicts: []`, `hours_unique: 144`, `null_q: 48`, `null_k: 1`.
3. **Package de clôture.** L'archive reproductible V56 contient le code de campagne, les rapports V55 et V56, le rapport final (V6, français, PDF + DOCX), ce README, les journaux d'exécution V56, et un manifeste `SHA256SUMS` vérifié.

## Chiffres clés

| Élément | Valeur |
|---|---|
| Validation (sept.–oct. 2026) MAE HGB | 4,288 pp sur 51 342 observations communes |
| Holdout (nov. 2026) MAE / RMSE HGB | 3,0539 / 5,8520 pp (n = 13 993) |
| Tests RC6 | 186/186 (V46 et V56) |
| Tests de campagne | 27/27 |
| Réponses de campagne vague 2 contre vague 1 | 6/6 identiques à l'octet, 0 conflit |
| Contrôles de visibilité | 24/24 |
| Audit de disponibilité (V54) | 270/270 décisions ; persistance 98,89 % ; entrée hebdomadaire 35,56 % |

## Provenance

Tous les produits du travail sont versionnés (V32–V56) et conservés dans un dossier Drive privé ; le dépôt GitHub est privé. Rien dans ce projet n'a été publié. Le holdout de novembre a été acquis une fois (21 déc. 2026), évalué une fois, et n'a jamais été réexécuté ni réacquis.
