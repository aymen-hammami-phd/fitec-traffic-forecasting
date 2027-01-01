# FITEC V51 — December pilot and handoff

The archive contains private evidence. Keep it separate from RC6 and from the public web. The source observations are from Ville de Paris, Direction de la Voirie et des Déplacements, [Comptage routier – données trafic issues des capteurs permanents](https://opendata.paris.fr/explore/assets/comptages-routiers-permanents/), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). The three Python modules in src/ are unchanged copies from the private RC6 archive. The empty package initializer is local. persistent_pilot_v50.py is the unchanged V50 candidate. No training records, frozen test files or model parameters are required. No training or scoring command runs here.

## Reproduce the first sweep offline

Use a fresh extraction directory on Linux with CPython 3.13.5, standard library and IANA Europe/Paris time zone data. Start in the directory containing this file. Check the original ZIP against the external digest in the private V51 follow-up before running any code.

```sh
sha256sum --check SHA256SUMS
python3.13 -B suite.py --check
python3.13 -B -W error::ResourceWarning -m unittest -v test_v51
```

The check reads the six logged responses and the existing SQLite file in read-only mode. Expected output includes 144 distinct observations, 143 accepted occupancies and 48 absent flows. The 27 tests include seven in-memory artificial cases and twenty checks on evidence or isolated copies. Rebuilding the canonical snapshot must match audit.json. The two archived V49 responses match one cell of this first sweep only. File sources.sha256 records the original Drive inputs and is separate from the ZIP inventory.

## Run the second sweep only when due

The last full first-sweep response arrived at 2026-12-28T14:07:17.800140Z. The next measurement can start at 2026-12-29T14:07:17.800140Z or later. Check the system UTC clock independently before collecting. A stale local clock cannot be corrected by changing a timestamp in the evidence. Use the command below once, from the checked V51 directory.

```sh
python3.13 -B suite.py --collect
```

An early call exits 3 before creating a working directory or accessing the network. A due call creates a new sibling directory named FITEC_V52_travail. The runner never overwrites that directory or changes the V51 source. The copy keeps the first database state and adds six requests. Inspect sortie.log, vague2/bilan.json, comparaison.json and SHA256SUMS in the new directory. Check for HTTP errors, date-header anomalies, missing values, changed fields and conflicting keys. Compare raw SHA-256 separately from normalized observations. Record any revision before adjudicating it. Identical observations are counted once. Conflicting arc-hours are excluded after the revision becomes visible. A clean process exit alone cannot establish production readiness. An incomplete sweep must retain its logs for diagnosis. Do not retry by deleting a failed attempt or silently substituting another day or arc. Do not run capture.py --first or --second directly on the source.

## Evidence model

- protocole.md and protocole.utc record the fixed scope before collection. Each of six cells requires total_count equal to 24 and 24 ordered, distinct UTC hours. Response bodies are stored byte for byte as .bin. Clock readings are from the local machine. The response Date headers provide a sanity check only.
- An intentional exit 73 of the first staging subprocess occurs after the database commit. Recovery in the parent creates a fresh store connection, confirms invisibility, publishes, obtains a witness, retries the original capture ID and checks it adds no rows. The local witness is later than the publication transaction. It can precede the commit of its own record. The consumer waits for a new read of that committed record as well.
- audit.json checks raw content, every stored projection, 12 witness cutoffs and the history comparison. The first snapshot is encoded as canonical JSON with integer microseconds since the UTC epoch. The reader also compares the snapshot hash after backup and restore. The log refus_anticipe.log records an early low-level guard check. The public wrapper has a distinct exit code.
- entrees.json uses only confirmed measurements with valid occupancy on open roads and the additional D+2 restriction. The diagnostic at the preceding aligned UTC hour has no eligible data. The current diagnostic obtains persistence from the RC6 implementation and separately looks up the lagged weekly feature for the next aligned hour. There is no live forecast or label evaluation. The latest measurement is over 135 hours old because the selected interval is historical.
- charge.json is separate synthetic evidence. On a comparable Linux environment, run `python3.13 -B charge.py` from this folder to print a fresh result without overwriting the archived run. The queue is deliberately filled before releasing the consumer. Its upper limit, acceptable memory, count checks and workload were specified in protocole_charge.md. Timings and waiting counts vary with hardware.
- The first wave establishes local ingestion. Even two successful sweeps would measure only stability of these six responses at two collection times. They cannot establish continuous monitoring, source refresh frequency, power-loss recovery or distributed delivery guarantees. Logs and hashes are locally controlled and do not provide independent tamper-proof timestamps.
