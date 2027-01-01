# FITEC — Paris Road Traffic Forecasting

**Final README — Version V56, 1 January 2027 — Aymen Hammami**
Project status: **closed**. This repository package documents a full reconstruction of a 2024 training project on Paris permanent road-traffic counts (Paris Data open data, ODbL licence), a frozen independent evaluation, and a qualified real-world data-collection pipeline.

## What the project demonstrates

- **Forecasting, honestly evaluated.** A HistGradientBoosting model trained only on January–August 2026, with hyperparameters fixed on September–October validation, was evaluated **once** on a frozen November 2026 holdout (never re-opened, never re-run): MAE **3.0539 pp** / RMSE **5.8520 pp** vs. weekly-naive 3.1244 / 6.5178 and persistence 5.7837 / 10.2303, on a common support of 13,993 arc-hours (46.27% of the theoretical grid). Gains are descriptive; no statistical significance is claimed.
- **Reproducibility.** The RC6 code base passes **186/186 unit tests** (CPython 3.13.5, hash-locked offline installation verified wheel-by-wheel against official PyPI digests — V46, re-verified at closure V56 with zero regression). Campaign code passes **27/27 tests**.
- **Real collection, twice plus once.** Two full collection campaigns against the live Paris Data API (wave 1: 28 Dec 2026; wave 2: 1 Jan 2027), over 6 fixed cells (arcs 1, 4636, 4640 × UTC days 21–22 Dec 2026), returned **byte-identical responses** (0 revisions, 0 conflicts). A third incremental run at closure reproduced the same SHA-256 hashes again. Re-ingestion is idempotent (6/6), SQLite integrity is `ok`, projections check out 288/288, and 24/24 visibility controls confirm no data is visible before its publication witness timestamp.
- **Qualified objective: daily incremental collection.** The pipeline is qualified for a **daily incremental** regime, matching the source's actual publication cadence (daily, D-1, 13 rolling months).

## What it does NOT demonstrate — explicit limits

- **Continuous streaming is NOT demonstrated.** Paris Data publishes delayed daily batches; no real-time feed exists on the source side. Any claim of streaming on this source would be false.
- **Freshness.** At closure (1 Jan 2027), the persistence input rested on a last observation ≈ **236 hours** old, and the 168 h weekly input was absent for all three pilot arcs. Deployments must enforce a maximum-age policy with a freshness alert; this guardrail is specified, not implemented in RC6.
- **Arc 1 flow is systematically null** in the published source (q null on 48/48 hours, k null once). Unexplained on the source side; never imputed or corrected.
- **The 2024 historical score (0.887, 281,609 observations) was not reproduced** and is kept strictly separate from all 2026 results.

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

1. **Scientific code (RC6).** Install CPython 3.13.5; create a fresh venv; install the ten locked dependencies offline from verified wheels (`requirements-lock` with `--hash=sha256:` entries, see the V46 proof); provision the four private V15 JSON evidence files; run `python -m unittest discover -s tests` → expected: `Ran 186 tests … OK`.
2. **Collection campaigns.** From a verified copy of the V51 archive (manifest 42/42), run `python -B suite.py --check` (offline control; expected snapshot hash `66eabe52…`), then `python -B suite.py --collect` (performs the second-wave collection once the 24 h minimum delay has elapsed), then `python -B controle.py --second` → expected exit 0 with `conflicts: []`, `hours_unique: 144`, `null_q: 48`, `null_k: 1`.
3. **Closure package.** The V56 reproducible archive contains the campaign code, the V55 and V56 reports, the final report (V6, French, PDF + DOCX), this README, the V56 run logs, and a verified `SHA256SUMS` manifest.

## Key numbers

| Item | Value |
|---|---|
| Validation (Sep–Oct 2026) HGB MAE | 4.288 pp on 51,342 common observations |
| Holdout (Nov 2026) HGB MAE / RMSE | 3.0539 / 5.8520 pp (n = 13,993) |
| RC6 tests | 186/186 (V46 and V56) |
| Campaign tests | 27/27 |
| Campaign responses wave 2 vs wave 1 | 6/6 byte-identical, 0 conflicts |
| Visibility controls | 24/24 |
| Availability audit (V54) | 270/270 decisions; persistence 98.89%; weekly input 35.56% |

## Provenance

All work products are versioned (V32–V56) and stored in a private Drive folder; the GitHub repository is private. Nothing in this project has been published. The November holdout was acquired once (21 Dec 2026), evaluated once, and has never been re-executed or re-acquired.
