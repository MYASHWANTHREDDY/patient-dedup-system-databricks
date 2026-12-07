# Migration from the GCP/BigQuery version

This repository is a from-scratch, Databricks-native rebuild of a patient-identity-
resolution project that originally ran on GCP (BigQuery + Dataproc Serverless + dbt +
Airflow + Terraform, with a DuckDB-backed local/CI mode). **The original GCP version lives
in its own separate GitHub repository** — this repo does not keep that code around for
comparison; nothing here runs on GCP, BigQuery, dbt, Airflow, or DuckDB. This document is
the one place that still describes what that older system was and how each piece maps to
its Databricks replacement, so that history doesn't need to be scattered across the live
codebase as stale comments and dead files.

## What stayed the same

The actual matching logic — comparators, Fellegi-Sunter scoring, blocking, clustering
guards, crosswalk resolution, golden-record survivorship — is the same Python in
`src/mdm/`, reused unchanged. That was true on day one of this port and is still true:
`mdm.crosswalk`, `mdm.survivorship`, `mdm.comparators`, `mdm.scoring`, and
`mdm.backends.spark` (already plain PySpark, no GCP calls) are the identical code the GCP
version used for its Dataproc Serverless path. Only the orchestration, storage, and
infrastructure around that logic changed.

## What changed, piece by piece

| Concern | GCP version | This repo (Databricks) |
| --- | --- | --- |
| Storage | BigQuery datasets (conformance/matching/serving), DuckDB tables for local/CI runs — two separate storage engines | Delta tables in Unity Catalog (`bronze`/`silver`/`matching`/`gold`), one lakehouse, one engine, every tier |
| Ingestion | `scripts/upload_to_gcs.py` + `scripts/load_bigquery.py`, a BigQuery load job per vendor | `scripts/land_to_databricks.sh` lands generated data into a Unity Catalog Volume; Lakeflow Auto Loader-style streaming tables pick it up |
| Conformance + blocking | dbt (`dbt-duckdb`/`dbt-bigquery`) SQL models | The same SQL logic as Lakeflow Declarative Pipeline materialized views (`pipelines/mdm_conformance/*.sql`) |
| Structural quality gates | dbt tests, failing the build | Lakeflow expectations (`CONSTRAINT ... EXPECT ... ON VIOLATION DROP ROW`), inline in the pipeline instead of a separate test suite |
| Fellegi-Sunter scoring + clustering | `spark_jobs/score_pairs.py` / `cluster_identities.py` submitted to Dataproc Serverless, via the Spark BigQuery connector | The identical `mdm.backends.spark` code, shipped as a wheel to a Unity Catalog Volume and imported directly by Lakeflow Python dataset functions (`pipelines/mdm_conformance/matching_scoring.py`, `matching_clusters.py`) |
| Crosswalk + golden-record survivorship | `scripts/run_matching_bigquery.py`, a plain-Python BigQuery client | `jobs/resolve_identities.py`, a Databricks Job task reusing `mdm.pipeline.build_serving_tables`/`mdm.crosswalk.resolve_crosswalk` unchanged, writing straight to Delta |
| Orchestration | Three Airflow DAGs (`ingestion`, `conformance`, `dedup`) in local Docker | A Databricks Job (`resources/mdm_matching.job.yml`) chaining a `pipeline_task` and a `spark_python_task` |
| PII minimization | `ssn_last4`-only propagation out of `matching`, enforced by convention in dbt models | The same convention, enforced in `mdm.pipeline.build_serving_tables`; Unity Catalog column masks are the natural next step but aren't built yet |
| Infra | Terraform against GCS/BigQuery/IAM | Databricks Asset Bundles (`databricks.yml`, `resources/*.yml`) — `databricks bundle deploy` |
| Steward review | A passive `review_queue` table with a bare `status` column, never actually acted on | `gold.review_queue` + `gold.steward_decisions` (append-only audit), with confirmed merges applied immediately in `jobs/resolve_identities.py` — new functionality, not a port (see `docs/steward-review.md`) |
| Local dev loop | DuckDB + pandas, `make demo`, no cloud account needed | Everything runs against a real Databricks workspace (Free Edition is enough at dev-tier scale); local Python is used for authoring/testing pure logic (`pytest`), not for running the pipeline itself |

## What was removed outright, not ported

A few things from the GCP version had no Databricks equivalent worth building, because
Unity Catalog / Lakeflow / Databricks Jobs make the thing they existed for unnecessary:

- **DuckDB local backend** (`src/mdm/backends/local.py`) and the dbt `dev`/`ci`-target
  local build — Databricks Free Edition at dev-tier scale (~50K records) is now the fast
  local-equivalent loop; there's no need for a second storage engine.
- **The BigQuery backend** (`src/mdm/backends/bigquery.py`) and every `*_bigquery.py`
  script — superseded entirely by the Databricks path.
- **The Member 360 FastAPI service** (`src/mdm/api.py`) — read access to `gold.member_360`
  and friends goes through the Databricks SQL warehouse / the Stage 6 Databricks App
  instead of a bespoke API server.
- **`mdm.evaluate`'s DuckDB-querying functions and `python -m mdm.evaluate` CLI** (the
  report generator behind the old `docs/results.md`) — Stage 4's evaluation metrics
  (`jobs/resolve_identities.py::write_evaluation_metrics`) compute precision/recall/F1
  directly in Spark SQL against the real gold/bronze tables instead. The pure, I/O-free
  parts of `mdm.evaluate` (`_pair_metrics`, `true_pairs_with_noise_type`,
  `recall_by_noise_type`) stayed, since the comparator/scoring tests still use them.
- **`scripts/estimate_fs_params.py`** — the Fellegi-Sunter m/u calibration script. It read
  from the now-gone local DuckDB build; `config/fs_params.yml`'s weights are already
  computed and checked in, reused unchanged at every tier (same as the GCP version did
  across its dev/scale tiers). Re-run the equivalent script in the GCP repo if these ever
  need recalibrating from scratch.
- **The GCP Streamlit Cloud demo deployment wiring** (`.devcontainer/`, `.env.example`'s
  GCP/Airflow variables) — not meaningful on Databricks.
- **The original `dashboard/` Streamlit app and `.streamlit/` config** — kept only
  temporarily as a UI reference while building Stage 6's Databricks App (it read a local
  DuckDB file and wouldn't have run as-is against Delta tables). Deleted once `app/`
  shipped and was verified against the real workspace.

## What's kept temporarily, as build reference only

- **`src/mdm/pipeline.py`'s match-path functions** (`run_matchpath_matching`,
  `asymmetric_candidate_pairs`, `resolve_new_record`, and their DuckDB-querying helpers) —
  the original asymmetric-matching logic for `pharmacy_info`/`lab_results` (domains with no
  shared ID against the core population), not yet ported to Spark/Lakeflow. Kept as
  reference for that pending work; not imported by anything currently running on
  Databricks. See the module's own docstring for exactly which functions are live vs.
  reference-only.

## Stages

This port is being built in numbered stages, each reviewed before the next starts:

1. Unity Catalog / Delta foundation (catalog, schemas, volumes, PII masks)
2. Bronze/silver conformance for all six data domains
3. Matching: blocking, Fellegi-Sunter scoring, triage, clustering
4. Gold layer: crosswalk, golden-record survivorship, `member_360`, metrics
5. Steward review: `gold.steward_decisions`, confirmed-merge feedback into clustering
5b. Threshold re-tuning using accumulated steward decisions
6. Databricks App steward workbench (`app/`), replacing the reference `dashboard/`
7. Final docs and repo cleanup (this document is part of that) -- including removing
   `backend`/`dbt_target` fields and the whole `thresholds:` block from
   `config/matching.yml`: both were GCP-era fields/values with zero Databricks-side
   readers (confirmed by grep, not assumed), left behind by earlier stages' edits.

Stages 1-7 are done and verified against a real Databricks Free Edition workspace at every
step — see `docs/threshold-derivation.md` and `docs/steward-review.md` for the two stages
with the most interesting judgment calls. Work after Stage 7 (quality gates, auto-arbitration,
household derivation, alerts, the system dashboard) is tracked in `docs/operations.md` and
`docs/decisions.md`, not as numbered stages.
