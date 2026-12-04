-- Layer 2 conformance for member eligibility (PROJECT_CONSTITUTION.md's Layer 1 -> Layer 2
-- contract): unify three vendor schemas, parse dates, standardize gender, strip SSN to
-- digits-only. A malformed record is quarantined with its reason recorded, never silently
-- dropped and never a pipeline crash. Lakeflow's own `ON VIOLATION FAIL UPDATE` would halt
-- the *entire* pipeline on one bad row, which is wrong for data that arrives messy by
-- nature -- instead this computes a per-row quarantine_reason and splits into two tables
-- from the same validated view, so matching proceeds on the clean rows while quarantined
-- ones are visible with a reason, not silently gone.

CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.silver._patient_staged AS
SELECT 'VENDOR_A' AS source_vendor,
       record_id AS source_record_id,
       'VENDOR_A:' || record_id AS record_key,
       upper(trim(first_name)) AS first_name,
       upper(trim(last_name)) AS last_name,
       try_to_date(dob, 'yyyy-MM-dd') AS dob,
       CASE upper(trim(gender)) WHEN 'M' THEN 'M' WHEN 'F' THEN 'F' ELSE 'U' END AS gender,
       nullif(regexp_replace(ssn, '[^0-9]', ''), '') AS ssn
FROM ${mdm.catalog}.bronze.vendor_a

UNION ALL

SELECT 'VENDOR_B' AS source_vendor,
       record_id AS source_record_id,
       'VENDOR_B:' || record_id AS record_key,
       upper(trim(fname)) AS first_name,
       upper(trim(lname)) AS last_name,
       try_to_date(birth_date, 'MM/dd/yyyy') AS dob,
       CASE upper(trim(sex)) WHEN 'M' THEN 'M' WHEN 'F' THEN 'F' ELSE 'U' END AS gender,
       nullif(regexp_replace(social_security_number, '[^0-9]', ''), '') AS ssn
FROM ${mdm.catalog}.bronze.vendor_b

UNION ALL

SELECT 'VENDOR_C' AS source_vendor,
       record_id AS source_record_id,
       'VENDOR_C:' || record_id AS record_key,
       upper(trim(given_name)) AS first_name,
       upper(trim(surname)) AS last_name,
       try_to_date(date_of_birth, 'dd-MMM-yyyy') AS dob,
       CASE upper(trim(Gender)) WHEN 'M' THEN 'M' WHEN 'F' THEN 'F' ELSE 'U' END AS gender,
       CAST(NULL AS STRING) AS ssn  -- Vendor C sends no SSN
FROM ${mdm.catalog}.bronze.vendor_c;


CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.silver._patient_validated AS
SELECT *,
       CASE
         WHEN record_key IS NULL THEN 'record_key is null'
         WHEN count(*) OVER (PARTITION BY record_key) > 1 THEN 'duplicate record_key'
         WHEN first_name IS NULL OR first_name = '' THEN 'first_name is null'
         WHEN last_name IS NULL OR last_name = '' THEN 'last_name is null'
         WHEN dob IS NULL THEN 'dob did not parse'
         WHEN gender NOT IN ('M', 'F', 'U') THEN 'gender outside M/F/U'
         ELSE NULL
       END AS quarantine_reason
FROM ${mdm.catalog}.silver._patient_staged;


-- Explicit schema (rather than inferred AS SELECT *) because a Unity Catalog column mask
-- can only be declared inline on a named, typed column at creation time -- a materialized
-- view is a UC VIEW object, not a TABLE, so the usual post-hoc `ALTER TABLE ... SET MASK`
-- fails with EXPECT_TABLE_NOT_VIEW (verified against a real Free Edition workspace). The
-- mask function (setup/02_pii_masks.sql) must exist before this pipeline runs.
CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.silver.patient_normalized (
  source_vendor STRING,
  source_record_id STRING,
  record_key STRING,
  first_name STRING,
  last_name STRING,
  dob DATE,
  gender STRING,
  ssn STRING MASK ${mdm.catalog}.silver.mask_ssn,
  first_name_phonetic STRING,
  last_name_phonetic STRING,
  dob_year INT,
  dob_decade INT,
  normalized_at TIMESTAMP,
  -- Non-critical: flagged in the pipeline's expectation metrics, row stays in. A birth date
  -- outside this range is implausible but not a reason to pull a record out of matching.
  CONSTRAINT dob_plausible EXPECT (dob BETWEEN DATE'1900-01-01' AND current_date())
)
COMMENT 'Layer 2: one unified row per source record, no de-duplication yet. Critical failures are in silver.patient_quarantine instead.'
AS
SELECT
  source_vendor, source_record_id, record_key, first_name, last_name, dob, gender, ssn,
  ${mdm.catalog}.silver.soundex_key(first_name) AS first_name_phonetic,
  ${mdm.catalog}.silver.soundex_key(last_name) AS last_name_phonetic,
  year(dob) AS dob_year,
  CAST(FLOOR(year(dob) / 10) * 10 AS INT) AS dob_decade,
  current_timestamp() AS normalized_at
FROM ${mdm.catalog}.silver._patient_validated
WHERE quarantine_reason IS NULL;


CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.silver.patient_quarantine
COMMENT 'Critical conformance failures, held out of matching. Reason recorded, never silently dropped.'
AS
SELECT source_vendor, source_record_id, record_key, first_name, last_name, dob, gender, ssn,
       quarantine_reason, current_timestamp() AS quarantined_at
FROM ${mdm.catalog}.silver._patient_validated
WHERE quarantine_reason IS NOT NULL;
