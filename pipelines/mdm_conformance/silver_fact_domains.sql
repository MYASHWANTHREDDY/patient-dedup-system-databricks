-- Layer 2, fact grain (join-path domains): one row per encounter/claim/fill, never
-- deduplicated -- facts aren't golden records. Unlike member eligibility, these don't feed
-- the steward review workflow, so a row failing a structural expectation is dropped and
-- counted in the pipeline's expectation metrics rather than routed to its own quarantine
-- table -- consistent with how the original dbt test suite treated them (a failing test,
-- not a reviewable case).

CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.silver.medical_history_normalized (
  CONSTRAINT encounter_key_present EXPECT (encounter_key IS NOT NULL) ON VIOLATION DROP ROW,
  CONSTRAINT member_id_present EXPECT (member_id IS NOT NULL) ON VIOLATION DROP ROW
) AS
SELECT source_vendor,
       source_vendor || ':' || source_encounter_id AS encounter_key,
       source_encounter_id, member_id,
       CAST(encounter_date AS DATE) AS encounter_date,
       condition_code, encounter_type
FROM (
  SELECT 'VENDOR_A' AS source_vendor, * FROM ${mdm.catalog}.bronze.vendor_a_medical_history
  UNION ALL
  SELECT 'VENDOR_C' AS source_vendor, * FROM ${mdm.catalog}.bronze.vendor_c_medical_history
);


CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.silver.medical_claims_normalized (
  CONSTRAINT claim_key_present EXPECT (claim_key IS NOT NULL) ON VIOLATION DROP ROW,
  CONSTRAINT member_id_present EXPECT (member_id IS NOT NULL) ON VIOLATION DROP ROW,
  CONSTRAINT valid_claim_status EXPECT (claim_status IN ('paid', 'denied', 'pending'))
) AS
SELECT source_vendor,
       source_vendor || ':' || source_claim_id AS claim_key,
       source_claim_id, member_id,
       CAST(claim_date AS DATE) AS claim_date,
       diagnosis_code, procedure_code, billed_amount, paid_amount, claim_status
FROM (
  SELECT 'VENDOR_A' AS source_vendor, * FROM ${mdm.catalog}.bronze.vendor_a_medical_claims
  UNION ALL
  SELECT 'VENDOR_B' AS source_vendor, * FROM ${mdm.catalog}.bronze.vendor_b_medical_claims
);


CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.silver.pharmacy_claims_normalized (
  CONSTRAINT rx_key_present EXPECT (rx_key IS NOT NULL) ON VIOLATION DROP ROW,
  CONSTRAINT pbm_member_id_present EXPECT (pbm_member_id IS NOT NULL) ON VIOLATION DROP ROW
)
COMMENT 'pbm_member_id stays unresolved here -- joining it to patient_global_id via vendor_id_map is fct_pharmacy_claims work, not conformance.'
AS
SELECT source_vendor,
       source_vendor || ':' || source_rx_id AS rx_key,
       source_rx_id, pbm_member_id,
       CAST(fill_date AS DATE) AS fill_date,
       ndc_code, days_supply, quantity
FROM (
  SELECT 'VENDOR_A' AS source_vendor, * FROM ${mdm.catalog}.bronze.vendor_a_pharmacy_claims
  UNION ALL
  SELECT 'VENDOR_C' AS source_vendor, * FROM ${mdm.catalog}.bronze.vendor_c_pharmacy_claims
);


CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.silver.vendor_id_map_normalized (
  CONSTRAINT pbm_member_id_present EXPECT (pbm_member_id IS NOT NULL) ON VIOLATION DROP ROW
)
COMMENT 'Path B per-vendor pbm_member_id -> enrollment_member_id map, pass-through.'
AS
SELECT source_vendor, pbm_member_id, enrollment_member_id
FROM ${mdm.catalog}.bronze.vendor_id_map;
