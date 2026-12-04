-- Stage 3, part 1: blocking (ported from dbt/models/blocking/{block_keys,block_stats,
-- candidate_pairs}.sql, unchanged logic -- same four passes as config/matching.yml's
-- blocking.passes, same max_block_size=1000 oversized-block exclusion). Blocking recall is
-- a hard ceiling on system recall (PROJECT_CONSTITUTION.md #12): everything scored in the
-- next stage can only ever be a pair that showed up here.

CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.matching.block_keys
COMMENT 'One row per (record_key, blocking_pass, block_key) -- the unpivoted form. A pass with any null key column is skipped for that record, not emitted as a block with nothing to join on.'
AS
WITH bp_ssn AS (
  SELECT record_key, 'bp_ssn' AS blocking_pass, ssn AS block_key
  FROM ${mdm.catalog}.silver.patient_normalized
  WHERE ssn IS NOT NULL
),

bp_dob_lname AS (
  SELECT record_key, 'bp_dob_lname' AS blocking_pass,
    CAST(dob AS STRING) || '|' || last_name_phonetic AS block_key
  FROM ${mdm.catalog}.silver.patient_normalized
  WHERE dob IS NOT NULL AND last_name_phonetic IS NOT NULL
),

bp_year_names AS (
  SELECT record_key, 'bp_year_names' AS blocking_pass,
    CAST(dob_year AS STRING) || '|' || first_name_phonetic || '|' || last_name_phonetic AS block_key
  FROM ${mdm.catalog}.silver.patient_normalized
  WHERE dob_year IS NOT NULL AND first_name_phonetic IS NOT NULL AND last_name_phonetic IS NOT NULL
),

-- dob_year, not dob_decade (Phase 14 finding carried over from the original project): a
-- fixed-cardinality decade-wide key produces blocks that grow with population; dob_year
-- keeps blocks small even at scale while still requiring no first-name agreement.
bp_coarse AS (
  SELECT record_key, 'bp_coarse' AS blocking_pass,
    last_name_phonetic || '|' || gender || '|' || CAST(dob_year AS STRING) AS block_key
  FROM ${mdm.catalog}.silver.patient_normalized
  WHERE last_name_phonetic IS NOT NULL AND gender IS NOT NULL AND dob_year IS NOT NULL
)

SELECT * FROM bp_ssn
UNION ALL
SELECT * FROM bp_dob_lname
UNION ALL
SELECT * FROM bp_year_names
UNION ALL
SELECT * FROM bp_coarse;


CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.matching.block_stats
COMMENT 'Block size distribution per pass -- the skew analysis. A block over max_block_size is excluded from candidate_pairs entirely, not capped or sampled.'
AS
SELECT
  blocking_pass,
  block_key,
  count(*) AS record_count,
  count(*) > 1000 AS is_oversized
FROM ${mdm.catalog}.matching.block_keys
GROUP BY 1, 2;


CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.matching.candidate_pairs
COMMENT 'Self-join per pass, restricted to non-oversized blocks. record_key_a < record_key_b keeps each unordered pair to one row; a pair found by more than one pass appears once per pass here (scoring dedupes across passes).'
AS
WITH eligible_blocks AS (
  SELECT blocking_pass, block_key
  FROM ${mdm.catalog}.matching.block_stats
  WHERE NOT is_oversized
)

SELECT
  k1.record_key AS record_key_a,
  k2.record_key AS record_key_b,
  k1.blocking_pass,
  k1.block_key
FROM ${mdm.catalog}.matching.block_keys k1
JOIN ${mdm.catalog}.matching.block_keys k2
  ON k1.blocking_pass = k2.blocking_pass
  AND k1.block_key = k2.block_key
  AND k1.record_key < k2.record_key
JOIN eligible_blocks e
  ON e.blocking_pass = k1.blocking_pass
  AND e.block_key = k1.block_key;
