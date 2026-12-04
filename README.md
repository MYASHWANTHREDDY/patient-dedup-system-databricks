# Patient Identity Resolution on Databricks

**Master data management for healthcare: turning three vendors' messy, overlapping
patient feeds into one trustworthy identity per real person — with a human in the loop
and a full audit trail behind every merge.**

Built end-to-end on the Databricks platform: Unity Catalog, Delta Lake, Lakeflow
Declarative Pipelines, Databricks Jobs, and a Databricks App, deployed with Databricks
Asset Bundles.

📹 **[2-minute demo video](#)** — the problem, the pipeline, and a real steward decision, start to finish.
*(link added once recorded — see [docs/demo-script.md](docs/demo-script.md) for the script)*

---

## The problem

A health plan receives patient data from three different vendors. None of them share a
common ID. The same real person — Robert Smith, born 03/07/1980 — might show up as
`R. Smith` at one vendor and `Bob Smith` with a typo'd SSN at another. Get this wrong and
you either merge two different people's medical records (dangerous) or scatter one
person's history across multiple disconnected profiles (useless for care coordination,
claims, or reporting).

There's no ground truth to join on. The only way to resolve it is probabilistic record
linkage — and the hardest part isn't the matching math, it's knowing when to trust the
algorithm and when to put a human in the loop.

## What this project does about it

1. **Scores every plausible pair of records** with real Fellegi-Sunter probabilistic
   matching (not a toy cosine-similarity stand-in) — comparing name, DOB, SSN, and gender
   agreement, weighted by how informative each field actually is.
2. **Splits outcomes into three buckets, not two**: auto-match (high confidence),
   auto-non-match (high confidence), and a gray zone in between that goes to a human
   steward — because a single cutoff silently pretends false-merge and false-split errors
   cost the same, and they don't.
3. **Gives a steward a real review workbench** (a Databricks App) to resolve the gray
   zone, with every decision logged, timestamped, and attributed.
4. **Feeds those decisions back** into the threshold-tuning process, so the system gets
   measurably better at drawing its own line as more real decisions accumulate.

## Screenshots

| Unity Catalog — medallion layout | Lakeflow pipeline DAG |
|---|---|
| ![Catalog Explorer showing mdm catalog with bronze/silver/gold schemas](docs/screenshots/catalog-explorer.png) | ![Lakeflow pipeline graph for mdm_conformance](docs/screenshots/lakeflow-pipeline-dag.png) |

| Steward Workbench — review queue | Steward Workbench — decision logged |
|---|---|
| ![Review queue tab showing a gray-zone pair side by side](docs/screenshots/steward-app-review-queue.png) | ![Decision history tab showing a merge decision with timestamp](docs/screenshots/steward-app-decision-history.png) |

| Pipeline metrics, live | Measured precision/recall |
|---|---|
| ![Pipeline metrics tab showing pending count and thresholds](docs/screenshots/steward-app-pipeline-metrics.png) | ![SQL editor query result showing precision recall golden records](docs/screenshots/sql-metrics-query.png) |

*(Shot list and exact capture steps for these are in
[docs/screenshots/SHOTLIST.md](docs/screenshots/SHOTLIST.md).)*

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

`bronze` → `silver` → `matching` run as Lakeflow Declarative Pipeline materialized views
(`pipelines/mdm_conformance/`). `gold` (crosswalk, golden records, `member_360`) is built
by a Databricks Job task (`jobs/resolve_identities.py`) chained after the pipeline,
because crosswalk resolution is a stateful, order-dependent sequential algorithm that
reads its own prior output — not a fit for a materialized view's "recompute from current
inputs" model.

The Fellegi-Sunter comparator/scoring/clustering logic (`src/mdm/`) is plain, unit-tested
PySpark/Python — imported unchanged inside Lakeflow via a wheel landed on a Unity Catalog
Volume, not a SQL reimplementation of the matching math.

## How it works, end to end

1. **Generate / land data** — a deterministic synthetic generator (`src/mdm/generator/`)
   produces three vendor feeds plus labeled ground truth, landed into a Unity Catalog
   Volume.
2. **Bronze** — Lakeflow Auto Loader ingests each vendor's raw files as-is: three
   different schemas, on purpose, an honest record of what actually arrived.
3. **Silver** — conformance: parse dates, standardize gender codes, strip SSNs to
   digits-only, apply Unity Catalog column masks over PII, quarantine malformed rows
   instead of silently dropping or crashing on them.
4. **Blocking** — four passes (SSN, DOB+last name, year+names, coarse) cut the comparison
   space from "every record against every other record" down to a tractable candidate set.
5. **Scoring** — real Fellegi-Sunter probabilistic matching: field-level agreement levels
   (exact / nickname / near / missing / different) each carry a log-likelihood weight
   learned from labeled data.
6. **Triage** — two independently measured thresholds, not one: above the upper cutoff,
   auto-match (precision ≥ 0.99); below the lower cutoff, auto non-match (recall ≥ 0.99);
   the band between them is genuine, data-grounded uncertainty, not padding.
7. **Clustering** — connected components with size/density guards against false merges,
   because an unchecked transitive merge is the expensive kind of mistake here.
8. **Crosswalk + survivorship** — stateful identity resolution (create / merge / split
   against the *existing* crosswalk, not a fresh clustering each run) plus golden-record
   field-level survivorship (which vendor's value wins per field, and why).
9. **Steward review** — every gray-zone pair lands in `gold.review_queue`. A human
   resolves it through the Databricks App; the decision is logged to
   `gold.steward_decisions` with who, when, and why.
10. **Feedback loop** — accumulated steward decisions become new ground-truth labels;
    `scripts/retune_thresholds.py` reruns the same precision/recall sweep that set the
    original thresholds and recommends new ones (never auto-applies them).

## The steward review loop

Every pair a steward sees already failed to resolve itself automatically — it scored
between the two measured thresholds, meaning the algorithm genuinely isn't confident
either way. The steward's job is to resolve that ambiguity using judgment the algorithm
can't apply: is a mismatch explainable noise, or a real difference?

| Decision | Means | Use it when |
|---|---|---|
| **Merge** | Same person — unify the two records' identity now | The differences are explainable: a nickname, a typo, a transposed DOB digit, a missing field on one side but everything else lines up |
| **Split** | Different people — confirmed non-match | The agreement looks coincidental: a common name with a plausible-but-wrong DOB, a shared SSN that looks like a data-entry collision rather than real overlap |
| **Defer** | Not enough evidence to call it either way | Too many fields are missing or inconclusive to decide responsibly — deliberately contributes nothing to the feedback loop rather than a shaky guess that would skew it |

A confirmed `merge` is applied **immediately** on the next pipeline run, deliberately
overriding the clustering size/density guard — the same way a human confirmation should
override a guard that exists only to stop the *algorithm* from merging on uncertain
evidence. Verified end to end on a real pair: logging a merge and rerunning the gold job
retired one identity into the other, dropped the golden-record count by exactly one, and
flipped that pair's queue status from `pending` to `merge` — not reset back to pending on
the next recompute.

## Results (dev tier, ~50K records, Databricks Free Edition)

Every number below is a live measurement against a real Databricks workspace run, not
estimated or rounded up — reproduce with the commands in [Quick start](#quick-start).

| | Value |
| --- | --- |
| Source records | 50,469 |
| Candidate pairs (post-blocking) | 113,741 |
| Scored pairs (distinct) | 60,803 |
| Auto-match / review / non-match | 27,431 / 478 / 32,894 |
| Golden records | 25,200 |
| Precision / recall (vs. ground truth) | 0.9995 / 0.9535 |
| F1 | 0.9759 |

Golden records/precision/recall shift slightly run to run as steward decisions get applied
(a confirmed `merge` retires one golden record; see [Steward review loop](#the-steward-review-loop))
-- the auto-match/review/non-match split above is fixed by the measured thresholds and
doesn't move.

This runs at dev-tier scale on a free workspace. The architecture — not this exact
result — is what would carry to a production-scale deployment; nothing here claims
numbers at a scale this was never run at.

## Platform coverage

| Databricks capability | Where it's used |
|---|---|
| **Unity Catalog** | Medallion schemas, managed Volumes, column-level PII masks, service-principal grants |
| **Delta Lake** | Every table in bronze/silver/matching/gold |
| **Lakeflow Declarative Pipelines** | `bronze` → `silver` → `matching` materialized views, with data-quality expectations |
| **Databricks Jobs / Workflows** | Gold-layer crosswalk resolution, chained after the pipeline |
| **Databricks Apps** | The Streamlit steward workbench — service-principal + on-behalf-of-user auth |
| **Databricks Asset Bundles (DABs)** | Entire deployment: catalog setup, pipeline, job, app, all as code |
| **SQL Warehouses** | Serverless compute behind both the app and ad-hoc querying |

## Built by debugging it for real, not just designing it

A few real issues this surfaced in actual use — not anticipated in a design doc, found by
running it:

- **Cold SQL warehouse, not an empty result.** The app's first version took a query's
  first response at face value; a still-starting warehouse looked identical to "zero
  rows." Fixed by polling to a real terminal state instead of trusting a single snapshot.
- **Binding compute access ≠ granting data access.** Attaching a SQL warehouse resource
  in the bundle only grants the app's service principal `CAN_USE` on the warehouse itself
  — nothing in Unity Catalog. Every query failed with `INSUFFICIENT_PRIVILEGES` until the
  actual `GRANT USE CATALOG` / `GRANT SELECT` statements were run (see
  [setup/03_app_grants.sql](setup/03_app_grants.sql)).
- **Two valid auth methods can conflict, not just be redundant.** Resolving a steward's
  real identity from their forwarded browser token, inside an app whose own service
  principal already has OAuth credentials in the environment, raised `more than one
  authorization method configured: oauth and pat` — fixed by pinning `auth_type="pat"`
  so the SDK stops trying to guess.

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

# Deploy and open the steward workbench
databricks bundle run steward_workbench --profile <profile>
```

Run the unit tests (pure comparator/scoring/clustering/crosswalk/survivorship logic, no
Databricks connection needed) with:

```bash
pytest
```

## Docs

- **[docs/migration-from-gcp.md](docs/migration-from-gcp.md)** — what the prior GCP
  version was, what replaced each piece, and what was removed outright.
- **[docs/threshold-derivation.md](docs/threshold-derivation.md)** — how the auto-match/
  review thresholds were measured on this workspace.
- **[docs/steward-review.md](docs/steward-review.md)** — the steward decision schema and
  how a confirmed merge feeds back into matching.
- **[docs/threshold-retuning.md](docs/threshold-retuning.md)** — using accumulated
  steward decisions as real labels to recommend new thresholds, without auto-applying.
- **[docs/steward-workbench.md](docs/steward-workbench.md)** — the Databricks App itself:
  pages, auth model, and what was actually verified vs. not.
- **[docs/demo-script.md](docs/demo-script.md)** — the 2-minute demo video script.

## Repository map

```text
config/             Tunable pipeline behavior -- blocking passes, FS weights, thresholds
setup/              One-time Unity Catalog setup: catalog/schemas/volumes, PII masks
pipelines/          Lakeflow Declarative Pipeline: bronze/silver/matching (SQL + Python)
jobs/               Databricks Job task: gold-layer crosswalk/survivorship resolution
resources/          Databricks Asset Bundle resource definitions (pipeline, job, app)
src/mdm/            Comparator/scoring/clustering/crosswalk/survivorship logic (plain Python)
src/mdm/backends/   Spark execution boundary -- the code Lakeflow imports unchanged
src/mdm/generator/  Deterministic synthetic data generator
scripts/            CLI entry points: generate data, land to Databricks, steward decisions
app/                Steward workbench: Databricks App (Streamlit)
tests/              Unit tests for the pure matching/crosswalk/survivorship logic
docs/               Migration history, threshold derivation, steward review design, demo script
databricks.yml      Asset Bundle entry point (targets, variables)
```

## License

[MIT](LICENSE)
