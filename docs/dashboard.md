# System overview dashboard

The steward workbench (see [steward-workbench.md](steward-workbench.md)) is the place to
*act* on the review queue. This dashboard is the place to *see* the whole system: it is a
Databricks AI/BI dashboard named **MDM System Overview**, one page, five sections.

## Sections and what feeds them

| Section | Tiles | Source tables |
| --- | --- | --- |
| 1 · KPI Overview | Golden records, precision, recall, F1 (latest run), pending review pairs, quarantined records | `gold.membership`, `gold.evaluation_metrics`, `gold.review_queue`, `silver.patient_quarantine` |
| 2 · Pipeline Health | Records per source vendor, quarantine status, data freshness (latest `normalized_at`) | `silver.patient_normalized`, `silver.patient_quarantine` |
| 3 · Match Quality | Triage outcomes (auto-match / review / non-match), Fellegi-Sunter score distribution, true / false positives and false negatives for the latest run | `matching.triage_decisions`, `matching.scored_pairs`, `gold.evaluation_metrics` |
| 4 · Golden Records & Lineage | Golden records by source-record count, identity events by type, field wins by source vendor, field lineage rules | `gold.membership`, `gold.identity_events`, `gold.field_lineage` |
| 5 · Steward Activity | Review queue by status, decisions by outcome, decisions per day, link to the workbench app | `gold.review_queue`, `gold.steward_decisions` |

Precision, recall and F1 always come from the most recent row of
`gold.evaluation_metrics` (highest `run_id`), the same row the workbench's Pipeline
metrics tab shows.

## Reading it

- **Quarantined records = 0** means every normalized record passed the silver conformance
  checks on the latest run. The tile says so explicitly instead of rendering an empty
  chart.
- **Review queue by status** will show `merge` and `split` bars once the gold job has
  applied steward decisions; `pending` is the open backlog.
- **Decisions per day** is a single bar until stewards review across more than one day.

## Where it lives

The dashboard is defined in the workspace (Dashboards → *MDM System Overview*); its
datasets are SQL over the `mdm` tables above. It runs on the serverless SQL warehouse.

To keep a copy of the definition under version control, export it with the Databricks
CLI rather than editing JSON by hand:

```bash
databricks bundle generate dashboard --existing-id <dashboard-id> --profile <profile>
```

That writes the `.lvdash.json` file and a matching bundle resource, which can then be
deployed with `databricks bundle deploy`.
