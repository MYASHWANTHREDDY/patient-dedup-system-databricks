# Threshold derivation (Databricks dev tier)

How `databricks.yml`'s `threshold_upper` (20.7812) and `threshold_lower` (11.0768) were
measured, and why they differ from the original project's `config/matching.yml` dev-tier
values (`upper: 9.5203`, `lower: 9.5203`).

## Method

Same method as the original project's `mdm.threshold_sweep.find_thresholds`, run unchanged
(not reimplemented) against this Databricks run's own data:

1. `mdm.matching.scored_pairs` -- every deduplicated candidate pair's Fellegi-Sunter score,
   computed by the real pipeline (blocking -> scoring), using the original project's
   `config/fs_params.yml` weights unchanged.
2. True-match labels joined in from `mdm.bronze.ground_truth` (the generator's own answer
   key, grouped by `true_identity_id` -- never read by matching itself, only by this
   evaluation).
3. A precision-recall curve over all 60,803 distinct candidate pairs, grouped into 174
   distinct score values.
4. `find_thresholds`, generically: `upper` = lowest score where precision >= 0.99;
   `lower` = highest score where recall >= 0.99, normally clamped to `min(lower, upper)`.
   **On this data those two generic labels get swapped at assignment time** -- see
   "Why the band isn't clamped here" below. The table marks each row by which measurement
   produced it, not by its final `databricks.yml` name, to avoid exactly that confusion.

## What was measured

| score | precision | recall |
|------:|----------:|-------:|
| 25.81 | 1.0000 | 0.8942 |
| 21.47 | 1.0000 | 0.9864 |
| 20.93 | 0.9995 | 0.9896 |
| 20.83 | 0.9995 | 0.9896 |
| **20.78** | **0.9994** | **0.9917** | <- recall first reaches 0.99 here (the generic "lower" candidate; becomes `threshold_upper` = 20.7812 below)
| 16.20 | 0.9969 | 0.9969 |
| 12.68 | 0.9912 | 0.9999 |
| 12.50 | 0.9911 | 1.0000 |
| **11.08** | **0.9904** | **1.0000** | <- precision last stays >= 0.99 here (the generic "upper" candidate; becomes `threshold_lower` = 11.0768 below)
| (below) | < 0.99 | 1.0000 |

Best achievable F1 on this data: 0.9969 -- in the same range as the original project's
reported dev-tier F1 (0.9972), confirming the port reproduces the original's *quality*,
even though the exact threshold number differs (expected: this is a freshly generated
dev-tier dataset with the same seed and generator code, not the original's cached run --
the project's own tolerance for this kind of discrepancy is documented in
`config/matching.yml`'s own comments about the measured dev threshold not being bit-for-bit
reproducible across runs).

## Why the band isn't clamped here

`find_thresholds` clamps `lower = min(lower, upper)` specifically because an uncorrected
crossed pair (`lower > upper`) leaves `lower` unreachable dead code -- `triage.decide()`
checks `score >= upper` first. On this data, exactly that crossing happens: recall hits
0.99 at score 20.78, precision only holds at 0.99 down at score 11.08. Clamping would
collapse the review band to zero width -- reproducing the original project's own dev-tier
finding, but leaving the steward workbench (Stage 5) nothing to review.

Instead, both independently-measured cutoffs are kept, but assigned to `databricks.yml`'s
`threshold_upper`/`threshold_lower` by which number is numerically larger, not by which
measurement produced it: **`threshold_upper = 20.7812`** is the *recall*-based cutoff
(generically `find_thresholds`' "lower"), and **`threshold_lower = 11.0768`** is the
*precision*-based cutoff (generically its "upper"). That swap is exactly what turns a
crossed pair into a usable band -- `triage.decide()` only cares that
`threshold_lower < threshold_upper`, not which measurement each one came from. Every
number is still directly measured from the real score distribution -- nothing invented or
padded -- the only change from the original method is not discarding one of the two
measurements. This produces a real, data-grounded review band: 478 of the 60,803
candidate pairs (0.8%), with 27,431 auto-matched and 32,894 non-matched.

This is a tier-specific, documented departure from the upstream `config/matching.yml`
values, made explicitly to support Stage 5's steward review workflow -- not a claim that it
reproduces the original's tuned precision/recall at a stricter operating point.
