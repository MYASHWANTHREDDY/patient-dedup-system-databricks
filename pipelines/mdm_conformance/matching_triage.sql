-- Stage 3, part 3: two-threshold triage (PROJECT_CONSTITUTION.md #11.5, ported from
-- mdm.triage.decide unchanged). Two thresholds, not one, because false merges and false
-- splits don't cost the same: a single cutoff silently asserts they do. Thresholds come
-- from databricks.yml's threshold_upper/threshold_lower -- see docs/threshold-derivation.md
-- for how they were measured and why they differ from config/matching.yml's dev tier.

CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.matching.triage_decisions
COMMENT 'Every scored pair, classified auto_match / review / non_match against threshold_upper/threshold_lower.'
AS
SELECT
  record_key_a,
  record_key_b,
  score,
  CASE
    WHEN score >= ${mdm.threshold_upper} THEN 'auto_match'
    WHEN score >= ${mdm.threshold_lower} THEN 'review'
    ELSE 'non_match'
  END AS decision
FROM ${mdm.catalog}.matching.scored_pairs;


CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.matching.review_queue
COMMENT 'The gray zone: pairs neither confident enough to auto-match nor clearly a non-match. Seeds Stage 5''s steward review table.'
AS
SELECT record_key_a, record_key_b, score
FROM ${mdm.catalog}.matching.triage_decisions
WHERE decision = 'review';
