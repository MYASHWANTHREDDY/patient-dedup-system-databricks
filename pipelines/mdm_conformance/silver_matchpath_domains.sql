-- Layer 2, match-path domains (Phase 20): shaped exactly like silver.patient_normalized
-- (same phonetic keys, same dob_year) so later stages can block/score them against
-- patient_normalized with the unchanged comparator pipeline. ssn is a typed NULL -- neither
-- domain ever carries it, so the ssn comparator and bp_ssn blocking pass both fall through
-- to "missing" rather than a false disagreement.

-- Explicit schema so `phone` can carry an inline column mask -- see the note in
-- silver_member_eligibility.sql on why masks can't be attached post-hoc to a pipeline MV.
CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.silver.pharmacy_info_normalized (
  source_vendor STRING,
  source_record_id STRING,
  record_key STRING,
  first_name STRING,
  last_name STRING,
  dob DATE,
  gender STRING,
  ssn STRING,
  first_name_phonetic STRING,
  last_name_phonetic STRING,
  dob_year INT,
  address STRING,
  phone STRING MASK ${mdm.catalog}.silver.mask_phone,
  plan_tier STRING,
  normalized_at TIMESTAMP,
  CONSTRAINT record_key_present EXPECT (record_key IS NOT NULL) ON VIOLATION DROP ROW,
  CONSTRAINT names_present EXPECT (first_name IS NOT NULL AND last_name IS NOT NULL) ON VIOLATION DROP ROW
)
COMMENT 'Vendor B PBM relationship, member-level, no shared ID with Vendor B eligibility -- resolved by real matching, not a join.'
AS
SELECT 'VENDOR_B_PHARMACY' AS source_vendor,
       source_record_id,
       'VENDOR_B_PHARMACY:' || source_record_id AS record_key,
       upper(trim(first_name)) AS first_name,
       upper(trim(last_name)) AS last_name,
       try_to_date(dob, 'yyyy-MM-dd') AS dob,
       CASE upper(trim(gender)) WHEN 'M' THEN 'M' WHEN 'F' THEN 'F' ELSE 'U' END AS gender,
       CAST(NULL AS STRING) AS ssn,
       ${mdm.catalog}.silver.soundex_key(first_name) AS first_name_phonetic,
       ${mdm.catalog}.silver.soundex_key(last_name) AS last_name_phonetic,
       year(try_to_date(dob, 'yyyy-MM-dd')) AS dob_year,
       address, phone, plan_tier,
       current_timestamp() AS normalized_at
FROM ${mdm.catalog}.bronze.pharmacy_info;


-- Explicit schema so `phone` can carry an inline column mask -- see the note in
-- silver_member_eligibility.sql on why masks can't be attached post-hoc to a pipeline MV.
CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.silver.lab_identity_normalized (
  source_vendor STRING,
  source_record_id STRING,
  record_key STRING,
  first_name STRING,
  last_name STRING,
  dob DATE,
  gender STRING,
  ssn STRING,
  first_name_phonetic STRING,
  last_name_phonetic STRING,
  dob_year INT,
  address STRING,
  phone STRING MASK ${mdm.catalog}.silver.mask_phone,
  normalized_at TIMESTAMP,
  CONSTRAINT record_key_present EXPECT (record_key IS NOT NULL) ON VIOLATION DROP ROW,
  CONSTRAINT names_present EXPECT (first_name IS NOT NULL AND last_name IS NOT NULL) ON VIOLATION DROP ROW
)
COMMENT 'Vendor D, a lab with no eligibility relationship to any member at all -- resolved by real matching.'
AS
SELECT 'VENDOR_D' AS source_vendor,
       source_record_id,
       'VENDOR_D:' || source_record_id AS record_key,
       upper(trim(first_name)) AS first_name,
       upper(trim(last_name)) AS last_name,
       try_to_date(dob, 'yyyy-MM-dd') AS dob,
       CASE upper(trim(gender)) WHEN 'M' THEN 'M' WHEN 'F' THEN 'F' ELSE 'U' END AS gender,
       CAST(NULL AS STRING) AS ssn,
       ${mdm.catalog}.silver.soundex_key(first_name) AS first_name_phonetic,
       ${mdm.catalog}.silver.soundex_key(last_name) AS last_name_phonetic,
       year(try_to_date(dob, 'yyyy-MM-dd')) AS dob_year,
       address, phone,
       current_timestamp() AS normalized_at
FROM ${mdm.catalog}.bronze.lab_identity;


CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.silver.lab_results_normalized (
  CONSTRAINT source_record_id_present EXPECT (source_record_id IS NOT NULL) ON VIOLATION DROP ROW,
  CONSTRAINT valid_abnormal_flag EXPECT (abnormal_flag IN ('normal', 'high', 'low', 'critical'))
)
COMMENT 'One row per test result, never deduplicated. lab_result_key is a row_number surrogate, not a stable cross-run identifier.'
AS
SELECT source_record_id || ':' || CAST(
         row_number() OVER (
           PARTITION BY source_record_id ORDER BY test_date, test_code, result_value
         ) AS STRING
       ) AS lab_result_key,
       source_record_id,
       CAST(test_date AS DATE) AS test_date,
       test_code,
       CAST(result_value AS DOUBLE) AS result_value,
       result_unit, abnormal_flag
FROM ${mdm.catalog}.bronze.lab_results;


CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.silver.patient_normalized_with_matchpath
COMMENT 'patient_normalized plus the two match-path identity domains, minimal columns -- lets match-path scoring reuse the unchanged comparator pipeline against one unioned population.'
AS
SELECT record_key, first_name, last_name, dob, ssn, gender
FROM ${mdm.catalog}.silver.patient_normalized

UNION ALL

SELECT record_key, first_name, last_name, dob, ssn, gender
FROM ${mdm.catalog}.silver.pharmacy_info_normalized

UNION ALL

SELECT record_key, first_name, last_name, dob, ssn, gender
FROM ${mdm.catalog}.silver.lab_identity_normalized;
