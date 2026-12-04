# Stage 5: steward review

## What a steward sees

`mdm.gold.review_queue` -- every gray-zone pair (`matching.triage_decisions.decision = 'review'`,
score between `threshold_lower` and `threshold_upper`; see
[threshold-derivation.md](threshold-derivation.md)), plus a `status` column:

| status | meaning |
|---|---|
| `pending` | no one has decided yet |
| `merge` | a steward confirmed these are the same person |
| `split` | a steward confirmed these are different people |
| `defer` | a steward looked, isn't sure, wants to come back to it |

`status` survives pipeline reruns: `jobs/resolve_identities.py` recomputes `review_queue`
from `matching.scored_pairs` every run (scores can change which pairs are in the gray zone
at all), but joins in the *latest* decision per pair from `gold.steward_decisions` rather
than resetting everything to `pending`.

## Logging a decision

```bash
.venv/bin/python scripts/steward_decide.py --catalog mdm \
  --record-key-a VENDOR_A:00000001 --record-key-b VENDOR_B:00000001 \
  --decision merge --decided-by you@example.com \
  --reason "Same DOB and SSN, name variant is a known nickname" \
  --profile free-edition
```

This is a stand-in for the Stage 6 Databricks App's "Merge" / "Split" / "Defer" buttons --
same write (a SQL `INSERT` against `gold.steward_decisions` via a SQL warehouse, using the
Databricks SDK and the same CLI profile auth as everything else here), run by hand instead
of by a click. `gold.steward_decisions` is append-only: every decision, including a
steward revisiting and changing a prior call, stays in the table (`decision_id` +
`decided_at` disambiguate); only the most recent decision per pair is live.

## What a decision does

- **`merge`**: applied immediately, not just logged. `jobs/resolve_identities.py` calls
  `mdm.steward.apply_steward_merges`, which unions the two records' clusters before
  crosswalk resolution runs -- deliberately overriding the clustering size/density guard
  (`max_cluster_size`/`min_cluster_density` in `config/matching.yml`), the same way a human
  confirmation should override a guard that exists to stop the *algorithm* from merging on
  uncertain evidence. Verified end-to-end: logging a `merge` on a real gray-zone pair
  (`VENDOR_A:00005886`, `VENDOR_C:00005886`, score 13.22) and rerunning the job produced a
  real `merge` identity_event (`PGID000000024321` retired into `PGID000000004082`),
  `golden_records` count dropped by exactly one, and `review_queue.status` for that pair
  came back `merge` instead of resetting to `pending`.
- **`split`** and **`defer`**: recorded for audit and for Stage 5b's threshold re-tuning,
  but don't force a structural separation. A gray-zone pair was never auto-merged in the
  first place, so "split" here means "confirmed non-match," not "undo an existing merge."
  Forcing two specific records apart even if unrelated future edges would otherwise connect
  them transitively needs a graph cut, not a union -- a known limitation, not an oversight.

## Reproducing this

```bash
# See what's open for review
databricks experimental aitools tools query \
  "SELECT * FROM mdm.gold.review_queue WHERE status = 'pending' LIMIT 20" \
  --profile free-edition

# Log a decision
.venv/bin/python scripts/steward_decide.py --catalog mdm \
  --record-key-a <key_a> --record-key-b <key_b> \
  --decision merge --decided-by you@example.com --reason "..." \
  --profile free-edition

# Apply it (rebuild the wheel first if src/mdm/ changed)
scripts/land_code_to_databricks.sh free-edition
databricks bundle deploy --profile free-edition
databricks bundle run mdm_matching --profile free-edition
```
