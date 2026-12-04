-- Labeled ground truth (record_key, true_identity_id, noise_type), emitted by the same
-- deterministic generator run as the raw vendor data (scripts/generate.py --seed 42). Never
-- used by matching itself -- only by threshold derivation (scripts/derive_thresholds.py)
-- and Stage 4's metrics comparison against the original project's dev-tier numbers. Kept
-- out of matching.candidate_pairs' lineage on purpose: a pipeline that could see its own
-- answer key would be worthless as a demonstration of real record linkage.

CREATE OR REFRESH STREAMING TABLE ${mdm.catalog}.bronze.ground_truth
COMMENT 'Labeled true_identity_id per record_key, for evaluation only -- never read by matching.'
AS SELECT * FROM STREAM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/${mdm.tier}/ground_truth/',
  format => 'parquet'
);
