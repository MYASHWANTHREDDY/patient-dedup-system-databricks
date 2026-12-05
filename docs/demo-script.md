# 2-minute demo video script

A shot-by-shot script for a screen recording. Record with QuickTime (Mac: File → New
Screen Recording) or any screen recorder; narrate live or record silent and add captions
afterward — either works. Trim dead air in QuickTime/iMovie after recording; it's far
easier to over-record and cut than to nail the timing live.

Total target: ~2:15. Times are guides, not strict cue points — pause on whichever screen
makes the point, don't rush just to hit a number.

---

**0:00–0:15 — The problem** *(talking head or a title card over the README)*

> "Three healthcare vendors send patient data. No shared ID between them. The same
> person can show up as 'Robert Smith' at one vendor and a typo'd 'Bob Smith' at another
> — and getting that wrong either merges two different people's medical records, or
> splits one person's history across disconnected profiles. This project resolves that,
> on Databricks, with a human in the loop."

---

**0:15–0:35 — Architecture, fast** *(screen: Catalog Explorer, `mdm` catalog expanded)*

> "Medallion architecture on Unity Catalog — bronze is raw vendor data, as-is, three
> different schemas on purpose. Silver is cleaned and PII-masked. Gold is the resolved
> identity: golden records, crosswalk, member 360."

Click into `bronze` → a table, then `silver` → `patient_normalized`, then `gold` →
`member_demographics`. A few seconds each, just enough to show real tables with real
columns.

---

**0:35–0:55 — The pipeline runs it** *(screen: Lakeflow Pipelines UI, `mdm_conformance`)*

> "This whole thing — blocking, scoring, triage, clustering — runs as a Lakeflow
> Declarative Pipeline. Real Fellegi-Sunter probabilistic matching underneath, not a
> toy similarity score."

Show the DAG graph. Click one node (e.g. the matching/triage step) to show it has real
SQL/Python behind it, not just a shape on a diagram.

---

**0:55–1:10 — Real, measured numbers** *(screen: SQL Editor)*

> "Every number here is a live measurement, not a guess."

Run (or have pre-run and just show the result):
```sql
SELECT precision, recall, f1, num_golden_records FROM mdm.gold.evaluation_metrics ORDER BY run_id DESC LIMIT 1;
```

> "99.95% precision, measured against labeled ground truth."

---

**1:10–1:40 — The steward workbench, live** *(screen: the Databricks App)*

> "Not every pair is confident enough to auto-decide. Those go to a human."

- Open the **Review queue** tab, pick a pending pair.
- Point at the side-by-side record comparison: "Same DOB, one SSN missing, name is a
  nickname — clearly the same person."
- Fill in a reason, click **Merge**.
- Switch to **Decision history** — show the new row: your email, timestamp, the reason
  you typed.

---

**1:40–1:50 — The loop closes** *(screen: Pipeline metrics tab, before/after)*

> "That decision doesn't just sit in a log — it feeds back into the real identity graph."

Read the before/after numbers live off the Pipeline metrics tab rather than quoting a
fixed pair here — they shift every time a steward decision gets applied, so whatever you
see when you record is the real "before," and the rerun's result is the real "after." (For
reference, the first time this was demonstrated end-to-end, one merge took pending from
477 to 476 and golden records from 25,201 to 25,200 — don't expect those exact numbers on
your run.)

If you don't want to wait for a live job run on camera, say this over a split-screen or
quick cut between two screenshots of the metrics tab instead.

---

**1:50–2:05 — The dashboard: the whole system on one page** *(screen: the MDM System
Overview dashboard)*

> "That same change shows up one level up, too — not just in the workbench, but in the
> system dashboard everyone else looks at."

Scroll through the three sections: KPIs and pipeline health, match quality and lineage,
then steward activity. Pause on **Steward activity** — point at the review-queue-by-status
chart and the decisions-per-day bar: "Same numbers, same source tables, just rolled up for
anyone who isn't a steward."

---

**2:05–2:15 — Close**

> "Built entirely on Databricks — Unity Catalog, Lakeflow, Jobs, Apps, Asset Bundles.
> Code's on GitHub, link below."

Show the GitHub repo URL on screen (or just let the description/caption carry it — no
need to read it aloud).

---

## Recording checklist

- [ ] Wake the app, the dashboard, and the SQL warehouse *before* you start recording (open
  each once, wait ~30s if it was asleep) — dead air waiting for cold-start isn't a good
  look on camera.
- [ ] Have the gray-zone pair you'll merge already picked out, so you're not scrolling
  live looking for a good example.
- [ ] Zoom your browser in a bit (Cmd+Plus) before recording — small UI text is unreadable
  once the video is compressed and embedded.
- [ ] Record at 1080p if your recorder supports it.
- [ ] After recording: trim the start/end in QuickTime (Edit → Trim), export, then upload
  wherever you're hosting it (YouTube unlisted, Loom, or as a GitHub repo asset) and drop
  the link into the README's demo-video line.
