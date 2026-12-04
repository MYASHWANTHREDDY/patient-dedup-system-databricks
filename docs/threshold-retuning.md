# Stage 5b: threshold re-tuning from steward decisions

## Why this is separate from Stage 3's derivation

`docs/threshold-derivation.md` measured `threshold_upper`/`threshold_lower` against the
synthetic generator's own ground truth -- necessarily a proxy, and weakest exactly in the
gray zone, since that score range is where the generator's noise model makes a pair
genuinely ambiguous by construction. A steward's `merge`/`split` decision on a real
gray-zone pair (`gold.steward_decisions`) is a human-confirmed label for precisely that
range -- strictly better evidence than the proxy, once enough of it exists.

## What it does

`scripts/retune_thresholds.py` pulls every pair with a latest decision of `merge` or
`split` (`defer` isn't a label, it's excluded), joins in that pair's real Fellegi-Sunter
score from `mdm.matching.scored_pairs`, and reuses `mdm.threshold_sweep.precision_recall_curve`
/ `find_thresholds` unchanged -- the identical method and code Stage 3 used against ground
truth, just pointed at the steward-labeled subset instead.

It requires at least 20 labeled decisions, with at least one `merge` and one `split`,
before producing a numeric recommendation -- below that, a precision-recall curve has
nothing real to separate, and any threshold it produced would be noise dressed up as a
measurement. That minimum is a judgment call for this port, not a value carried over from
the original project.

Every run -- even a "not enough data" one -- logs to `gold.threshold_recommendations`
(`recommendation_id`, `recommended_at`, `num_decisions`/`num_merge`/`num_split`,
`current_upper`/`current_lower`, `recommended_upper`/`recommended_lower`, the latter two
`NULL` when there wasn't enough data), so the history of what was tried and when is never
lost even while there's nothing to recommend yet.

## What it deliberately doesn't do

It never writes to `databricks.yml` or triggers a redeploy. A threshold change is a
deliberate edit to `databricks.yml`'s `threshold_upper`/`threshold_lower` variables
followed by `databricks bundle deploy`, exactly the same as the original Stage 3
derivation -- this script only recommends and logs, the same "never silently apply, always
leave a human decision in the loop" stance as Stage 5's steward merges themselves (which
*do* apply immediately, because a steward confirming one specific pair is a direct,
narrow, reviewed decision; changing the thresholds for every future pair in the workspace
is not, and gets the higher bar).

## Verified

Ran against the real workspace with the one real decision logged so far (one `merge`, zero
`split`): correctly reported "not enough data" and logged a recommendation row with
`recommended_upper`/`recommended_lower` both `NULL`, `current_upper`/`current_lower`
carried through unchanged (20.7812 / 11.0768).

The "enough data" branch -- `precision_recall_curve` + `find_thresholds` actually producing
a number -- is exercised by `tests/unit/test_threshold_sweep.py` already (this script adds
no new logic on top of those functions beyond SQL plumbing and a sample-size gate) and was
additionally dry-run locally against a synthetic 12-merge/10-split sample with overlapping
score ranges, producing a sane threshold pair inside the sample's score range. No fake
decisions were written to the real workspace to force this path -- that would misrepresent
real review activity, which is exactly the kind of invented result this project's own
standing rules rule out.

## Reproducing this

```bash
.venv/bin/python scripts/retune_thresholds.py --catalog mdm --profile free-edition
```

Re-run it periodically as more steward decisions accumulate (e.g. from a future scheduled
Databricks Job, once there's enough decision volume to make that worthwhile). Once it
recommends real numbers, update `databricks.yml`'s `threshold_upper`/`threshold_lower` by
hand and redeploy -- the same workflow Stage 3's derivation already established.
