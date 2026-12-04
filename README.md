# patient-identity-resolution (Databricks)

Master data management for healthcare: resolving the same patient across multiple vendor
feeds, with no shared ID, into one `patient_global_id` — built entirely on Databricks
(Unity Catalog, Delta Lake, Lakeflow Declarative Pipelines, Databricks Jobs).

Healthcare data arrives from multiple vendors, under multiple schemas, describing
overlapping sets of people. This project resolves it to one stable identifier per real
person: blocking, Fellegi-Sunter probabilistic matching, clustering guards, crosswalk
resolution, golden-record survivorship, and a steward review loop — with a full audit
trail behind every merge.

This is a from-scratch Databricks rebuild of an earlier GCP/BigQuery version of the same
project. The GCP version lives in its own separate GitHub repository; nothing in this repo
runs on GCP, BigQuery, dbt, or Airflow. See [docs/migration-from-gcp.md](docs/migration-from-gcp.md)
for exactly what changed and why, piece by piece.

## Architecture

```mermaid
flowchart LR
    V(["Vendor feeds<br/>A · B · C · D"]) --> BZ[("bronze<br/>Auto Loader")]
    BZ --> SV[("silver<br/>patient_normalized")]
    SV --> BL["Blocking<br/>candidate pairs"]
    BL --> SC["Fellegi-Sunter scoring<br/>+ threshold triage"]
    SC --> CL["Clustering<br/>density / size guards"]
    CL --> CW["Crosswalk +<br/>golden-record survivorship"]
    CW --> GD[("gold<br/>member_demographics · member_360 · crosswalk")]
    SC --> RQ[("gold.review_queue")]
    RQ --> ST["Steward review<br/>merge / split / defer"]
    ST -.confirmed merge, applied next run.-> CL

    classDef store fill:#1a2233,stroke:#b8860a,color:#e7eaf2,stroke-width:1px;
    classDef compute fill:#141a26,stroke:#3987e5,color:#e7eaf2,stroke-width:1px;
    classDef io fill:#0d1119,stroke:#6c7690,color:#e7eaf2,stroke-width:1px;
    class BZ,SV,GD,RQ store;
    class BL,SC,CL,CW,ST compute;
    class V io;
```

`bronze`→`silver`→`matching` run as Lakeflow Declarative Pipeline materialized views
(`pipelines/mdm_conformance/`). `gold` (crosswalk, golden records, `member_360`) is built
by a Databricks Job task (`jobs/resolve_identities.py`) chained after the pipeline, because
crosswalk resolution is a stateful, order-dependent sequential algorithm that reads its own
prior output — not a fit for a materialized view's "recompute from current inputs" model.

The Fellegi-Sunter comparator/scoring/clustering code (`src/mdm/`) is plain PySpark,
imported unchanged inside Lakeflow Python dataset functions via a wheel landed on a Unity
Catalog Volume — not a SQL reimplementation.

## Results (dev tier, ~50K records, Databricks Free Edition)

Every number below is a live measurement against a real Databricks workspace run, not
estimated or rounded up — reproduce with the commands in [Quick start](#quick-start).

| | Value |
| --- | --- |
| Source records | 50,469 |
| Candidate pairs (post-blocking) | 113,741 |
| Scored pairs (distinct) | 60,803 |
| Auto-match / review / non-match | 27,431 / 478 / 32,894 |
| Golden records | 25,201 |
| Precision / recall (vs. ground truth) | 0.9995 / 0.9534 |
| F1 | 0.9759 |

The auto-match/review thresholds (`threshold_upper`/`threshold_lower` in `databricks.yml`)
were measured directly against this workspace's own score distribution, not copied from
the GCP version's dev-tier values — see
[docs/threshold-derivation.md](docs/threshold-derivation.md) for why and how.

## Steward review

`gold.review_queue` holds every gray-zone pair. A steward's `merge`/`split`/`defer`
decision (`gold.steward_decisions`, append-only) is new ground truth: a confirmed `merge`
is applied immediately on the next run, overriding the clustering size/density guard the
same way a human override should. See [docs/steward-review.md](docs/steward-review.md).

## Stages

Built and reviewed one stage at a time:

| # | Stage | Status |
| --- | --- | --- |
| 1 | Unity Catalog / Delta foundation | done |
| 2 | Bronze/silver conformance, all six domains | done |
| 3 | Matching: blocking, scoring, triage, clustering | done |
| 4 | Gold layer: crosswalk, survivorship, `member_360` | done |
| 5 | Steward review + decision logging | done |
| 5b | Threshold re-tuning from steward decisions | done |
| 6 | Databricks App steward workbench | done |
| 7 | Final docs / cleanup | in progress (this doc, `docs/migration-from-gcp.md`) |

## Quick start

Requires a Databricks workspace (Free Edition is enough) and the `databricks` CLI
authenticated with a profile (`databricks auth profiles`).

```bash
pip install -r requirements-dev.txt
pip install -e .

# One-time: create the catalog/schemas/volumes/PII masks (setup/*.sql), then
databricks bundle deploy --profile <profile>

# Generate dev-tier synthetic data and land it + the mdm wheel into the workspace
scripts/land_to_databricks.sh dev <profile>
scripts/land_code_to_databricks.sh <profile>

# Run the pipeline (bronze -> silver -> matching) and the gold-layer job
databricks bundle run mdm_matching --profile <profile>
```

Everything after that — querying results, logging a steward decision — goes through the
Databricks CLI / SQL warehouse directly:

```bash
databricks experimental aitools tools query \
  "SELECT * FROM mdm.gold.member_360 LIMIT 10" --profile <profile>

.venv/bin/python scripts/steward_decide.py --catalog mdm \
  --record-key-a <key_a> --record-key-b <key_b> --decision merge \
  --decided-by you@example.com --reason "..." --profile <profile>
```

Run the unit tests (pure comparator/scoring/clustering/crosswalk/survivorship logic, no
Databricks connection needed) with:

```bash
pytest
```

## Docs

- **[docs/migration-from-gcp.md](docs/migration-from-gcp.md)** — what the GCP version was,
  what replaced each piece, and what was removed outright vs. kept as build reference.
- **[docs/threshold-derivation.md](docs/threshold-derivation.md)** — how the auto-match/
  review thresholds were measured on this workspace.
- **[docs/steward-review.md](docs/steward-review.md)** — the steward decision schema and
  how a confirmed merge feeds back into matching.
- **[docs/threshold-retuning.md](docs/threshold-retuning.md)** — using accumulated steward
  decisions as real labels to recommend new thresholds, without auto-applying them.
- **[docs/steward-workbench.md](docs/steward-workbench.md)** — the Databricks App itself:
  pages, auth model, and what was actually verified vs. not.

## Repository map

```text
config/             Tunable pipeline behavior -- blocking passes, FS weights, thresholds
setup/              One-time Unity Catalog setup: catalog/schemas/volumes, PII masks
pipelines/          Lakeflow Declarative Pipeline: bronze/silver/matching (SQL + Python)
jobs/               Databricks Job task: gold-layer crosswalk/survivorship resolution
resources/          Databricks Asset Bundle resource definitions (pipeline, job, schemas)
src/mdm/            Comparator/scoring/clustering/crosswalk/survivorship logic (plain Python)
src/mdm/backends/   Spark execution boundary -- the code Lakeflow imports unchanged
src/mdm/generator/  Deterministic synthetic data generator
scripts/            CLI entry points: generate data, land to Databricks, steward decisions
app/                Stage 6 steward workbench: Databricks App (Streamlit)
tests/              Unit tests for the pure matching/crosswalk/survivorship logic
docs/               Migration history, threshold derivation, steward review design
databricks.yml      Asset Bundle entry point (targets, variables)
```

## License

[MIT](LICENSE)
