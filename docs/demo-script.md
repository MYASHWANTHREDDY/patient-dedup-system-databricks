# Demo video: scenes and captions (1:53)

The demo video is captioned rather than narrated: every scene carries its message in
on-screen text, and an SRT caption track (`demo-captions.srt`, uploaded alongside the
video) adds a one-line summary per scene. Numbers below were read from the `mdm` catalog,
not typed in.

| Time | Scene | What's on screen | Caption |
|---|---|---|---|
| 0:00 | Title | Project name and the Databricks features used | Patient identity resolution on Databricks |
| 0:04 | Problem | The same patient as `VIRGINIA DIAZ` / `VRGINIA DIAZ` in two vendors, with a swapped DOB and a missing SSN | Same patient, three vendors, no shared ID |
| 0:09 | Stakes | A wrong merge combines records; a missed match scatters history | Wrong merge: records combined. Missed match: history scattered. |
| 0:15 | Architecture | Vendor feeds, bronze, silver, matching, gold | Raw feeds flow bronze → silver → matching → gold |
| 0:20 | Review loop | Steward review for gray-zone pairs only | Only uncertain pairs go to a human steward |
| 0:27 | Pipeline | The Lakeflow DAG: 37 tables, 2m 53s full refresh | A 37-table Lakeflow pipeline conforms three vendor schemas into one |
| 0:34 | Matching | Blocking, then Fellegi-Sunter scoring | Blocking, then Fellegi-Sunter scoring of every plausible pair |
| 0:39 | Triage | 60,803 pairs: 27,431 auto-match, 478 review, 32,894 non-match | Of 60,803 pairs, only 478 (under 1%) need a person |
| 0:47 | Steward app | The review queue and side-by-side comparison | Stewards compare records side by side: merge, split or defer |
| 0:55 | Audit trail | The decision history table | Every decision is logged: who, when, what, why |
| 1:02 | Closed loop | Pipeline metrics after a merge | The next run applies it to the queue, golden records and metrics |
| 1:09 | Results | SQL query and metrics | 99.95% precision, 95.35% recall, 97.59% F1, 25,200 golden records |
| 1:18 | Dashboard (1/3) | KPIs and pipeline health | One dashboard for KPIs and pipeline health |
| 1:25 | Dashboard (2/3) | Match quality and lineage | Match quality and field-level lineage |
| 1:32 | Dashboard (3/3) | Steward activity | Steward activity, with a link into the workbench |
| 1:38 | Gold tables | crosswalk, member_360, field_lineage, identity_events | Crosswalk, member 360, field lineage, identity events |
| 1:46 | Next | Roadmap and repository link | Next: households, threshold tuning from steward feedback, auto-arbitration |

## Verifying the numbers

```sql
SELECT decision, count(*) FROM mdm.matching.triage_decisions GROUP BY decision;
SELECT precision, recall, f1, num_golden_records
FROM mdm.gold.evaluation_metrics ORDER BY run_id DESC LIMIT 1;
```

The scale caveat on the results scene is deliberate: these are dev-tier numbers
(about 50K source records), and the video says so.
