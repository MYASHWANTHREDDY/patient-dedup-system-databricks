<div align="center">

# Patient Identity Resolution on Databricks

**Turning three vendors' messy, overlapping patient feeds into one trustworthy identity
per real person — with a human in the loop and a full audit trail behind every merge.**

![Databricks](https://img.shields.io/badge/Databricks-FF3621?style=flat-square&logo=databricks&logoColor=white)
![Unity Catalog](https://img.shields.io/badge/Unity%20Catalog-governed%20data-1a2233?style=flat-square)
![Delta Lake](https://img.shields.io/badge/Delta%20Lake-00ADD8?style=flat-square)
![Lakeflow](https://img.shields.io/badge/Lakeflow-declarative%20pipelines-3987e5?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)
![MIT License](https://img.shields.io/badge/License-MIT-2ea44f?style=flat-square)

📹 **Watch the demo, under 2 minutes** — the problem, the pipeline, and a real steward decision, start to finish.

https://github.com/user-attachments/assets/0f243976-06f8-4ff3-a5a7-671294e01e7f

</div>

<br>

> **TL;DR** — Three healthcare vendors, zero shared patient ID. This resolves them into
> one identity using real probabilistic record linkage, routes only the genuinely
> ambiguous cases to a human steward, and feeds every human decision back into the
> system so it keeps improving. Built entirely on Databricks: Unity Catalog, Delta Lake,
> Lakeflow Declarative Pipelines, Jobs, and a Databricks App — all deployed as code.

---

## The problem

A health plan receives patient data from three different vendors. None of them share a
common ID. The same real person — Robert Smith, born 03/07/1980 — might show up as
`R. Smith` at one vendor and `Bob Smith` with a typo'd SSN at another.

Get this wrong in either direction and it's a real problem: merge two different people
and you've combined their medical records (dangerous); fail to merge the same person and
their history is scattered across disconnected profiles (useless for care coordination,
claims, or reporting).

There's no ground truth to join on. The only way to resolve it is probabilistic record
linkage — and the hardest part isn't the matching math, it's knowing *when to trust the
algorithm* and when to put a human in the loop.

## What this project does about it

1. **Scores every plausible pair of records** with real Fellegi-Sunter probabilistic
   matching — comparing name, DOB, SSN, and gender agreement, each weighted by how
   informative that field actually is.
2. **Splits outcomes into three buckets, not two**: auto-match (high confidence),
   auto-non-match (high confidence), and a gray zone in between that goes to a human
   steward — because a single cutoff silently pretends false-merge and false-split errors
   cost the same, and they don't.
3. **Gives a steward a real review workbench** — a Databricks App — to resolve the gray
   zone, with every decision logged, timestamped, and attributed.
4. **Feeds those decisions back** into the threshold-tuning process, so the system gets
   measurably better at drawing its own line as more real decisions accumulate.

---

## Architecture

```mermaid
flowchart LR
    V(["Vendor feeds A · B · C<br/>+ lab results (D)"]) --> BZ[("bronze<br/>Auto Loader")]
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

`bronze` → `silver` → `matching` run as Lakeflow Declarative Pipeline materialized views.
`gold` (crosswalk, golden records, `member_360`) is built by a Databricks Job
(`jobs/resolve_identities.py`) chained after the pipeline, because crosswalk resolution is
a stateful, order-dependent algorithm that reads its own prior output — not a fit for a
materialized view's "recompute from current inputs" model.

The Fellegi-Sunter comparator/scoring/clustering logic (`src/mdm/`) is plain, unit-tested
PySpark/Python — imported unchanged inside Lakeflow via a wheel landed on a Unity Catalog
Volume, not a SQL reimplementation of the matching math.

<p align="center">
  <img src="docs/screenshots/catalog-explorer.png" width="800" alt="Unity Catalog Explorer showing the mdm catalog with bronze, silver, and gold schemas">
  <br>
  <sub><b>The medallion layout in Unity Catalog</b> — bronze (raw, as-vendored), silver (cleaned, PII-masked), gold (resolved identity).</sub>
</p>

<p align="center">
  <img src="docs/screenshots/lakeflow-pipeline-dag.png" width="800" alt="Lakeflow Declarative Pipeline graph for mdm_conformance showing a completed run">
  <br>
  <sub><b>The pipeline, actually running</b> — bronze → silver → matching as a Lakeflow Declarative Pipeline DAG.</sub>
</p>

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

---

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
evidence.

<p align="center">
  <img src="docs/screenshots/steward-app-review-queue.png" width="800" alt="Steward workbench review queue tab showing a gray-zone pair side by side with a merge split defer form">
  <br>
  <sub><b>1 · A steward picks a gray-zone pair</b> — side-by-side comparison, the actual Fellegi-Sunter score, and a merge/split/defer form.</sub>
</p>

<p align="center">
  <img src="docs/screenshots/steward-app-decision-history.png" width="800" alt="Decision history tab showing a logged decision with timestamp, email, and reason">
  <br>
  <sub><b>2 · The decision is logged</b> — who, when, what, and why, append-only.</sub>
</p>

<p align="center">
  <img src="docs/screenshots/steward-app-pipeline-metrics.png" width="800" alt="Pipeline metrics tab showing pending review count, precision, recall, and golden record count">
  <br>
  <sub><b>3 · The loop closes</b> — the next pipeline run applies the merge, and the queue, golden-record count, and precision/recall all move for real.</sub>
</p>

Verified end to end on a real pair: logging a merge and rerunning the gold job retired one
identity into the other, dropped the golden-record count by exactly one, and flipped that
pair's queue status from `pending` to `merge` — not reset back to pending on the next
recompute.

---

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

<p align="center">
  <img src="docs/screenshots/sql-metrics-query.png" width="800" alt="SQL editor query result showing precision recall and golden record count queried directly from the gold evaluation metrics table">
  <br>
  <sub><b>Queried directly from <code>gold.evaluation_metrics</code></b> — not a number typed into this README by hand.</sub>
</p>

Golden records/precision/recall shift slightly run to run as steward decisions get
applied (a confirmed `merge` retires one golden record) — the auto-match/review/non-match
split above is fixed by the measured thresholds and doesn't move.

This runs at dev-tier scale on a free workspace. The architecture — not this exact
result — is what would carry to a production-scale deployment; nothing here claims
numbers at a scale this was never run at.

---

## System dashboard

The steward workbench covers one job: resolving the gray zone. The **MDM System
Overview** dashboard (Databricks AI/BI) covers the whole system on one page — data
health, match quality, golden records and lineage, and steward activity — with a link
straight into the workbench.

<p align="center">
  <img src="docs/screenshots/dashboard-kpis-pipeline.png" width="800" alt="MDM System Overview dashboard: KPI counters for golden records, precision, recall, F1, pending review pairs and quarantined records, plus pipeline health by source vendor">
  <br>
  <sub><b>1 · KPIs and pipeline health</b> — golden records, precision / recall / F1, review backlog, records per vendor, data freshness.</sub>
</p>

<p align="center">
  <img src="docs/screenshots/dashboard-match-quality-lineage.png" width="800" alt="Dashboard sections for match quality (triage outcomes, score distribution, pair outcomes) and golden records and lineage (source record counts, identity events, field wins by vendor, field lineage rules)">
  <br>
  <sub><b>2 · Match quality and lineage</b> — triage outcomes, the Fellegi-Sunter score distribution, which vendor wins each field and under which survivorship rule.</sub>
</p>

<p align="center">
  <img src="docs/screenshots/dashboard-steward-activity.png" width="800" alt="Dashboard steward activity section showing review queue by status, decisions by outcome, decisions per day, and a link to the steward workbench app">
  <br>
  <sub><b>3 · Steward activity</b> — queue status, merge / split outcomes, daily throughput, and a link into the workbench.</sub>
</p>

Every tile is a live query over the `mdm` tables (`gold.membership`,
`gold.evaluation_metrics`, `gold.review_queue`, `gold.steward_decisions`,
`gold.identity_events`, `gold.field_lineage`, `silver.patient_normalized`,
`silver.patient_quarantine`, `matching.triage_decisions`, `matching.scored_pairs`). See
[docs/dashboard.md](docs/dashboard.md).

---

## Platform coverage

| Databricks capability | Where it's used |
|---|---|
| **Unity Catalog** | Medallion schemas, managed Volumes, column-level PII masks, service-principal grants |
| **Delta Lake** | Every table in bronze/silver/matching/gold |
| **Lakeflow Declarative Pipelines** | `bronze` → `silver` → `matching` materialized views, with data-quality expectations |
| **Databricks Jobs / Workflows** | Input quality gates, then gold-layer crosswalk resolution, chained after the pipeline |
| **Databricks Apps** | The Streamlit steward workbench — service-principal + on-behalf-of-user auth |
| **Databricks Asset Bundles (DABs)** | Entire deployment: catalog setup, pipeline, job, app, all as code |
| **AI/BI Dashboards** | The system overview dashboard: data health, match quality, lineage, steward activity |
| **SQL Alerts** | Review-backlog and quality-gate alerts, defined in the bundle |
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

---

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
- **[docs/dashboard.md](docs/dashboard.md)** — the system overview dashboard: sections, the
  tables behind each tile, and how to refresh or re-export it.
- **[docs/operations.md](docs/operations.md)** — quality gates, threshold approval, auto-arbitration,
  alerts, CI and deployment, and which parts have been run live.
- **[docs/decisions.md](docs/decisions.md)** — why it is built this way, and what each choice costs.
- **[docs/demo-script.md](docs/demo-script.md)** — the demo video's scene list and captions (the video and its `.srt` are in [docs/demo/](docs/demo/)).

<details>
<summary><b>Repository map</b></summary>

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

</details>

## License

[MIT](LICENSE)
