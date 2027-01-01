# 🚦 Paris Traffic Forecasting

**Prévision du trafic routier · Data Science & Data Engineering**

Anticiper le trafic urbain à partir de données réelles, grâce à une chaîne de traitement reproductible et à des modèles d'apprentissage automatique.

[![Statut](https://img.shields.io/badge/statut-terminé-brightgreen)] [![Tests](https://img.shields.io/badge/tests-213%20réussis-brightgreen)] [![Python](https://img.shields.io/badge/python-3.13.5-blue)] [![Données](https://img.shields.io/badge/données-Paris%20Data-blue)] [![Licence](https://img.shields.io/badge/licence-ODbL-lightgrey)]

**Auteur : Aymen Hammami**
Docteur en mathématiques · Data Scientist

Présentation · Résultats · Architecture · Reproductibilité

---

## Paris Traffic Intelligence · Démo interactive

### [Ouvrir l’application en ligne ↗](https://aymen-hammami-phd.github.io/fitec-traffic-forecasting/)

**À quelle heure le quai du Louvre était-il le moins occupé ?** Choisissez votre heure de passage et deux créneaux voisins. Comparez les mesures des lundis 21 et 28 décembre 2026, puis explorez chaque journée séparément.

L’application s’ouvre directement dans le navigateur, sans installation. Elle présente des observations historiques de Paris Data, sans prévision en direct.

[Version hors ligne (.zip)](https://github.com/aymen-hammami-phd/fitec-traffic-forecasting/raw/refs/heads/main/docs/Paris-Traffic-Intelligence.zip) · [Code source de la démo](docs/index.html)

<details>
<summary>Aperçu des mesures de 16 h à 19 h</summary>

| Taux d’occupation du capteur | 16 h – 17 h | 17 h – 18 h | 18 h – 19 h |
|---|---:|---:|---:|
| Lundi 21 décembre | 33,8 % | 11,7 % | 11,8 % |
| Lundi 28 décembre | 11,8 % | 11,8 % | 26,3 % |

Le 21 décembre, le capteur était moins occupé à 18 h qu’à 16 h. Le 28, c’était l’inverse. Deux lundis ne suffisent pas à recommander une heure de passage pour les semaines suivantes.

[Comptages routiers permanents de la Ville de Paris](https://opendata.paris.fr/explore/dataset/comptages-routiers-permanents/information/) · Tronçon 1 · Heure de Paris · Licence ODbL

</details>

---

## 🎯 Présentation

Comment exploiter les données de circulation d'une grande métropole pour anticiper les conditions de trafic ?

Ce projet développe une chaîne complète de prévision horaire du taux d'occupation des axes routiers parisiens, depuis l'acquisition des données publiques jusqu'à l'évaluation des modèles prédictifs.

Il combine trois dimensions complémentaires :

- **Data Science** — modélisation prédictive, séries temporelles et évaluation comparative.
- **Data Engineering** — acquisition automatisable, stockage SQL, contrôle qualité et ingestion incrémentale.
- **Statistique appliquée** — validation chronologique, comparaison sur support commun et prévention des fuites temporelles.

L'objectif est de construire une solution rigoureuse, interprétable et reproductible, adaptée aux contraintes des données urbaines réelles.

---

## 📊 Résultats

### Performances prédictives

| Indicateur | Valeur |
|---|---|
| Exemples d'entraînement | 215 156 |
| Observations communes de test | 13 993 |
| Réduction de la RMSE* | 10,21 % |
| Tests réussis | 213 |

\* Par rapport à la référence hebdomadaire.

Les modèles sont évalués sur les données de novembre 2026, indépendamment de la période d'entraînement et de validation.

| Modèle | MAE ↓ | RMSE ↓ |
|---|---|---|
| Persistance | 5,7837 | 10,2303 |
| Référence hebdomadaire | 3,1244 | 6,5178 |
| **HistGradientBoosting** | **3,0539** | **5,8520** |

Erreurs exprimées en points de pourcentage du taux d'occupation. Support commun : 13 993 observations.

### Amélioration par rapport à la référence hebdomadaire

```
MAE    ██                    2,25 %
RMSE   ██████████           10,21 %
```

Le modèle HistGradientBoosting obtient les erreurs les plus faibles parmi les trois approches comparées, avec une amélioration particulièrement visible sur la RMSE, plus sensible aux grandes erreurs de prévision.

Ces gains sont descriptifs ; leur significativité statistique n'est pas établie.

---

## 🏗 Architecture

```mermaid
flowchart TD
    A["Paris Data — API Open Data"] --> B["Acquisition et ingestion incrémentale"]
    B --> C["Validation et contrôle qualité"]
    C --> D[("Stockage SQLite")]
    D --> E["Préparation des séries temporelles"]
    E --> F["Construction des variables"]
    F --> G["Modèles de référence"]
    F --> H["HistGradientBoosting"]
    G --> I["Évaluation comparative"]
    H --> I
    I --> J["Indicateurs et visualisation"]
```

L'architecture sépare l'acquisition, la préparation des données, la modélisation et l'évaluation afin de faciliter la maintenance, les tests et la reproductibilité.

### Technologies

| Domaine | Technologies et méthodes |
|---|---|
| Programmation | Python |
| Machine Learning | Scikit-learn, HistGradientBoosting |
| Ingénierie des données | API REST, pipelines batch et incrémentaux |
| Stockage | SQL, SQLite |
| Statistique | Séries temporelles, MAE, RMSE |
| Qualité logicielle | Tests automatisés, contrôle d'intégrité |
| Gestion de versions | Git, GitHub |

---

## 🗺 Données

Le projet exploite les comptages routiers permanents de la Ville de Paris, accessibles sur le portail Paris Data.

Les données décrivent notamment :

- le débit horaire des véhicules ;
- le taux d'occupation de la chaussée ;
- les tronçons routiers instrumentés ;
- les horodatages et l'état du trafic.

Variable cible : le taux d'occupation horaire, exprimé en pourcentage.

Source : Comptages routiers permanents.
Licence des données : ODbL.

---

## 🧠 Méthodologie

### Validation chronologique

La séparation temporelle des données reproduit les conditions d'une prévision fondée sur le passé, sans utiliser les observations futures pour sélectionner ou ajuster les modèles.

```mermaid
flowchart LR
    A["Janvier – Août 2026<br/>Entraînement"] --> B["Septembre – Octobre 2026<br/>Validation"]
    B --> C["Novembre 2026<br/>Test indépendant"]
```

| Période | Utilisation |
|---|---|
| Janvier – août 2026 | Entraînement |
| Septembre – octobre 2026 | Sélection des modèles et des paramètres |
| Novembre 2026 | Évaluation finale |

### Construction des variables

La modélisation exploite les dépendances temporelles et les caractéristiques du réseau routier :

- observations retardées ;
- périodicité hebdomadaire ;
- variables calendaires ;
- profils propres aux tronçons routiers.

### Modèles comparés

- **Persistance** — utilise la dernière observation disponible.
- **Référence hebdomadaire** — exploite la valeur observée 168 heures auparavant.
- **HistGradientBoosting** — apprend les relations non linéaires entre les variables temporelles et le taux d'occupation.

La comparaison est réalisée sur un support commun afin de garantir que chaque modèle est évalué sur les mêmes observations.

---

## ⚙️ Data Engineering

Au-delà de la performance prédictive, le projet intègre un pipeline de collecte incrémentale adapté à la publication quotidienne des données parisiennes.

| Fonctionnalité | Qualification |
|---|---|
| Acquisition réelle via API | Validée |
| Collecte paramétrable | Validée |
| Stockage transactionnel SQLite | Validé |
| Réingestion sans doublon | Validée |
| Reprise après interruption | Validée |
| Contrôle de disponibilité temporelle | Validé |

Le pilote opérationnel a été testé sur trois tronçons et trois journées distinctes, représentant 216 observations horaires uniques.

Les données manquantes sont identifiées explicitement, sans imputation arbitraire.

---

## 📂 Structure du dépôt

```
fitec-traffic-forecasting/
│
├── src/                    # Traitement et modélisation
├── collecte/               # Pipeline d'acquisition incrémentale
├── sql/                    # Requêtes et traitements SQL
├── tests/                  # Tests automatisés
├── tools/                  # Utilitaires techniques
├── rapports/               # Documentation des résultats
│
├── README.md               # Présentation du projet
├── README_RC6.md           # Documentation technique
└── README_FITEC_V56.md     # Documentation en anglais
```

---

## 🚀 Reproductibilité

### 1. Récupérer le projet

```bash
git clone https://github.com/aymen-hammami-phd/fitec-traffic-forecasting.git
cd fitec-traffic-forecasting
```

### 2. Créer un environnement Python

Python 3.13.5 est recommandé pour reproduire l'environnement scientifique de référence.

```bash
python3.13 -m venv .venv
source .venv/bin/activate
```

Consulter la documentation technique pour l'installation des dépendances verrouillées et la préparation des fichiers nécessaires.

### 3. Exécuter les tests scientifiques

Une fois les dépendances et les fichiers de référence disponibles :

```bash
python -m unittest discover -s tests
```

Résultat de référence : 186 tests réussis.

### 4. Explorer le pipeline de collecte

```bash
cd collecte
python collecte_v57.py --help
```

La documentation du pipeline présente les paramètres d'acquisition et les contrôles associés.

Le pipeline paramétré a été qualifié sur les données de décembre 2026. La reproduction intégrale des expériences historiques nécessite les données et fichiers de référence correspondants, qui ne sont pas distribués dans ce dépôt public.

---

## 🧪 Qualité et fiabilité

La validation technique comprend :

- 186 tests sur la chaîne scientifique ;
- 27 tests sur le pipeline de collecte ;
- des contrôles d'intégrité des données ;
- des vérifications d'idempotence ;
- des contrôles de disponibilité temporelle ;
- des essais de reprise après interruption.

L'ensemble représente 213 tests automatisés réussis dans les environnements de référence.

---

## 🔭 Limites et perspectives

La collecte est adaptée à une publication quotidienne différée, et non à un streaming continu en temps réel.

Les performances prédictives concernent le support effectivement observé en novembre 2026. La reproduction indépendante complète des prévisions, l'évaluation de leur significativité et la généralisation à d'autres périodes constituent des perspectives d'approfondissement.

Avant un déploiement opérationnel, une politique de fraîcheur des données et des alertes de disponibilité devront être intégrées.

---

## 👨‍💻 Auteur

**Aymen Hammami**

Docteur en mathématiques | Data Scientist

Domaines d'expertise :

- Machine Learning et intelligence artificielle ;
- statistique mathématique et appliquée ;
- modélisation des séries temporelles ;
- Data Engineering et reproductibilité scientifique.

Site professionnel · GitHub

> Des données réelles aux modèles prédictifs : une approche où la qualité des données, la rigueur statistique et la fiabilité logicielle sont au cœur de la performance.
