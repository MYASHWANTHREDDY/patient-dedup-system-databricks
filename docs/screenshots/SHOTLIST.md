# Screenshot shot list

Save each as the exact filename below, in this folder (`docs/screenshots/`), as PNG.
README.md already links to these paths — once the files exist, they just render.

| # | Filename | Where to go | What to capture |
|---|---|---|---|
| 1 | `catalog-explorer.png` | Workspace sidebar → **Catalog** → expand `mdm` | Expand `bronze`, `silver`, `gold` so the medallion schema layout is visible with a few table names showing |
| 2 | `lakeflow-pipeline-dag.png` | **Jobs & Pipelines** → **Pipelines** → `mdm_conformance` | The pipeline's graph view after a successful run (green/completed nodes), so the bronze→silver→matching DAG is visible |
| 3 | `sql-metrics-query.png` | **SQL Editor** | Run: `SELECT precision, recall, f1, num_golden_records FROM mdm.gold.evaluation_metrics ORDER BY run_id DESC LIMIT 1;` and capture the result grid |
| 4 | `steward-app-review-queue.png` | Open the steward workbench app → **Review queue** tab | Pick a pending pair so the side-by-side record comparison and merge/split/defer form are all visible |
| 5 | `steward-app-decision-history.png` | Steward workbench app → **Decision history** tab | At least one row visible with a readable timestamp, decision, decided-by, and reason |
| 6 | `steward-app-pipeline-metrics.png` | Steward workbench app → **Pipeline metrics** tab | The pending-review count, precision/recall, golden records, and the status breakdown table all visible |

## Optional (nice to have, not linked from README yet)

| Filename | Where to go | What to capture |
|---|---|---|
| `databricks-jobs-run.png` | **Jobs & Pipelines** → **Jobs** → `mdm_matching` → latest run | A successful run page |
| `databricks-apps-list.png` | **Compute** → **Apps** tab | The app listed as `ACTIVE`/running |

## Tips

- Use your browser's native screenshot/crop tool (Cmd+Shift+4 on Mac, then drag) rather
  than a full-screen capture — crop tightly to the relevant panel so text is legible when
  the README scales it down.
- Mask/crop out anything with your personal email or account IDs if you'd rather not show
  them — none of it is sensitive, but it's your call.
- If the app or warehouse is asleep (Free Edition auto-stops idle compute), it takes
  ~20-30s to wake up after you hit it once — just wait and reload before capturing.
