# Paris road traffic forecasting — FITEC

Private release candidate RC6 (20 December 2026), derived from technical archive V15. This is a new implementation of a 2024 group training project, not the recovered original team code. The historical claim of 281,609 observations and classification score 0.887 was not reproduced; the 7 June 2024 notebook concerns Airbnb. Neither is comparable to the 2026 occupancy regression.

## Setup and reproducibility

Use Python 3.13.5 with IANA timezone data. The dependencies below reflect the tested environment; a clean installation on another system has not yet been verified.

```sh
python -m pip install -r requirements.txt
python tools/provision_evidence.py /path/to/FITEC_GitHub_V15.zip
python -m unittest discover -s tests -v
```

Provisioning copies only four hash-pinned experimental JSON files from the private V15 archive to the ignored `evidence/` directory. They are necessary for the complete test suite and the frozen holdout runner. Obtain V15 separately from the project owner. Do not commit the evidence, raw data, private audit or historical documents. Without this overlay, the complete suite is not expected to pass. The original model requirements file and every frozen source file remain byte-identical to V15.

## Pipeline

- `src.acquire_pilot`: bounded official API acquisition and audit.
- `src.stage_partitions`: SQLite staging and quality checks; preserve duplicates.
- `src.select_arcs`, `src.verify_lineage`: training-only selection and exact projection verification.
- `src.training_eda`: descriptive analysis; `src.compare_models`: fixed retrospective validation against persistence and weekly naive baselines.
- `src.run_batch`: integrated batch; `src.dashboard`: offline HTML output; `src.replay`: transactional delayed-delivery simulation, not live streaming.
- `src.holdout`: independently frozen November evaluation; do not tune on test results.

```sh
python -m src.run_batch --train data/raw/train.csv --validation data/raw/validation.csv --origin external_unverified --output data/processed/batch_v1
python -m src.dashboard --batch data/processed/batch_v1 --output data/processed/dashboard_v1.html
```

The 2026 experiment uses January–August training, September–October validation and a reserved November test. 42 of 120 candidate arcs meet the pre-existing 90% training coverage rule. The previous validation report records 51,342 common labels, HGB MAE 4.287942 pp versus weekly naive 4.563309 pp. This is a restricted cohort, with assumed D+2 availability and externally documented, not independently authenticated, provenance. No November score or production claim is made. The freeze, exact commands and archived evidence remain in the private V15 package; no refit on validation or tuning on November is allowed.

## Data attribution and release boundaries

Source: Ville de Paris, Direction de la Voirie et des Déplacements, *Comptage routier – Données trafic issues des capteurs permanents*, [Paris Data](https://opendata.paris.fr/explore/dataset/comptages-routiers-permanents/), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Consult the [source export terms](https://opendata.paris.fr/explore/dataset/comptages-routiers-permanents/export/) before redistribution. The archive contains no real observation files, derived database, personal documents or original team materials. Test fixtures generate artificial values. No open-source licence for the new code is asserted; rights and historical individual contributions require review before any public release. Keep the GitHub repository private; do not add collaborators or change visibility without approval.

## Receipt-aware baseline stress test (validation only)

`src.replay_evaluation` replays the hash-pinned January–October selected history in simulated receipt order. It compares the two existing baselines under assumed D+2 receipt and an additional fixed 24-hour delay, on the same final labels and intersection of prediction supports. It invalidates duplicate arc-hours only when the duplicate arrives. It does not fit or modify HGB, evaluate November, measure actual arrival times, or demonstrate live streaming. The private historical CSV is supplied separately and must not enter Git.

```sh
python -m src.replay_evaluation --history /path/to/selected_train_validation.csv --freeze evidence/november_freeze_v1.json --output data/processed/replay_validation.json
```

### Fixed-model receipt-delay sensitivity (RC4)

With the privately provisioned V15 evidence and the exact frozen selected history,
run `python -m src.delay_sensitivity --history PATH/selected_train_validation.csv --freeze evidence/november_freeze_v1.json --output PATH/delay_results.json`.
The original training-only HGB configuration is refitted once, then evaluated on
September–October under D+2 and D+2 plus 24 elapsed hours, on the same label
intersection. The zero-extra-delay run must match the archived validation report.
This is retrospective simulation, not observed ingestion latency; it does not
alter the November freeze or establish production readiness. Keep the output private.

### Paired error diagnostics (RC5)

Run `python -m src.validation_diagnostics --history PATH/selected_train_validation.csv --freeze evidence/november_freeze_v1.json --output PATH/validation_diagnostics.json` to compare HGB and weekly naive MAE on the same validation labels by road arc and Paris calendar day. The training-only configuration and validation metrics must match the frozen evidence. Group counts exclude groups without paired labels; missing arcs are explicitly reported. Equal-group means differ from the observation-weighted mean. This is descriptive only: groups and errors are dependent, and the same validation set selected HGB. No inference, per-arc model selection, or holdout tuning is permitted. Keep outputs private.

### Group influence audit (RC6)

`python -m src.validation_influence --diagnostic PATH/validation_diagnostics.json --output PATH/influence.json` reads the exact SHA-256-pinned RC5 private diagnostic. It reconstructs observation-weighted MAE from arc and day aggregates, checks parity, and measures the remaining HGB–weekly-naive gain after deleting each observed ISO week or each observed road arc in turn. It also reports monthly metrics and observed days per week. This is a fixed-model descriptive influence check, not cross-validation, an uncertainty interval, refitting, or a new selection rule. November remains unopened; do not use these results to change the frozen model or cohort. Keep input and output private.
