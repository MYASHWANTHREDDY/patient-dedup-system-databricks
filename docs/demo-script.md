# Demo video narration script (1:53)

Matches the cut of the recorded demo video. Timestamps are cues into that footage, not a
shooting guide — the video is already recorded; this script is for laying narration over
it. Numbers below are live measurements pulled from the `mdm` catalog, not placeholders.

---

**0:00–0:12 — The problem** *(talking head or a title card over the README)*

> "Three healthcare vendors send patient data. No shared ID between them. The same
> person can show up as 'Robert Smith' at one vendor and a typo'd 'Bob Smith' at another
> — and getting that wrong either merges two different people's medical records, or
> splits one person's history across disconnected profiles. This project resolves that,
> on Databricks, with a human in the loop."

---

**0:12–0:27 — Architecture, fast** *(screen: Catalog Explorer, `mdm` catalog expanded)*

> "Medallion architecture on Unity Catalog — bronze is raw vendor data, as-is, three
> different schemas on purpose. Silver is cleaned and PII-masked. Gold is the resolved
> identity: golden records, crosswalk, member 360."

Click into `bronze` → a table, then `silver` → `patient_normalized`, then `gold` →
`member_demographics`.

---

**0:27–0:42 — The pipeline runs it** *(screen: Lakeflow Pipelines UI, `mdm_conformance`)*

> "This whole thing — blocking, scoring, triage, clustering — runs as a Lakeflow
> Declarative Pipeline. Real Fellegi-Sunter probabilistic matching underneath, not a
> toy similarity score."

Show the DAG graph. Click one node (e.g. the matching/triage step) to show it has real
SQL/Python behind it.

---

**0:42–0:55 — Where the pairs land** *(screen: SQL Editor, `mdm.matching.triage_decisions`)*

> "Every scored pair lands in one of three buckets."

```sql
SELECT decision, count(*) FROM mdm.matching.triage_decisions GROUP BY decision;
```

> "27,431 auto-matched, 32,894 ruled out as non-matches, and 478 — under one percent —
> too close to call automatically. Those go to a person."

---

**0:55–1:15 — The steward workbench, live** *(screen: the Databricks App)*

> "Not every pair is confident enough to auto-decide. Those go to a human."

- Open the **Review queue** tab, pick a pending pair.
- Point at the side-by-side record comparison: "Same DOB, one SSN missing, name is a
  nickname — clearly the same person."
- Fill in a reason, click **Merge**.
- Switch to **Decision history** — show the new row: your email, timestamp, the reason
  you typed.

---

**1:15–1:30 — Results, measured** *(screen: SQL Editor, `mdm.gold.evaluation_metrics`)*

> "Every number here is a live measurement against labeled ground truth, not a guess."

```sql
SELECT precision, recall, f1, num_golden_records FROM mdm.gold.evaluation_metrics ORDER BY run_id DESC LIMIT 1;
```

> "99.95% precision, 95.35% recall, 97.59% F1 — and 50,469 raw vendor records resolved
> down to 25,200 golden records."

---

**1:30–1:40 — The dashboard: the whole system on one page** *(screen: the MDM System
Overview dashboard)*

> "That same picture rolls up one level, for anyone who isn't a steward — data health,
> match quality and lineage, steward activity."

Scroll through the three sections; pause on **Steward activity**.

---

**1:40–1:48 — What stewards and pipelines actually write** *(screen: Catalog Explorer,
`mdm.gold` expanded)*

> "Every one of those numbers is backed by a real gold table — crosswalk, golden records,
> member 360, review queue, steward decisions, quality results. Nothing on screen is
> computed just for this demo."

---

**1:48–1:53 — What's next, and the close**

> "Next: wiring in household linking once the generator emits shared addresses, and
> closing the threshold-tuning loop as more steward decisions accumulate. Built entirely
> on Databricks — Unity Catalog, Lakeflow, Jobs, Apps, Asset Bundles. Code's on GitHub,
> link below."

Show the GitHub repo URL on screen (or let the description/caption carry it).
