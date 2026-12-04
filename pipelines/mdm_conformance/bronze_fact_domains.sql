-- Layer 1, join-path fact domains (medical history, medical claims, pharmacy claims) and
-- the Path B vendor_id_map -- docs/domain-linking-strategy.md's vendor matrix, unchanged
-- from the original project. Field-naming is already consistent across vendors within each
-- domain (src/mdm/generator/facts.py), so no per-vendor dialect handling is needed here the
-- way member eligibility needs it.

CREATE OR REFRESH STREAMING TABLE ${mdm.catalog}.bronze.vendor_a_medical_history
AS SELECT * FROM STREAM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/${mdm.tier}/raw/vendor_a_medical_history/',
  format => 'parquet'
);

CREATE OR REFRESH STREAMING TABLE ${mdm.catalog}.bronze.vendor_c_medical_history
AS SELECT * FROM STREAM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/${mdm.tier}/raw/vendor_c_medical_history/',
  format => 'parquet'
);

CREATE OR REFRESH STREAMING TABLE ${mdm.catalog}.bronze.vendor_a_medical_claims
AS SELECT * FROM STREAM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/${mdm.tier}/raw/vendor_a_medical_claims/',
  format => 'parquet'
);

CREATE OR REFRESH STREAMING TABLE ${mdm.catalog}.bronze.vendor_b_medical_claims
AS SELECT * FROM STREAM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/${mdm.tier}/raw/vendor_b_medical_claims/',
  format => 'parquet'
);

CREATE OR REFRESH STREAMING TABLE ${mdm.catalog}.bronze.vendor_a_pharmacy_claims
AS SELECT * FROM STREAM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/${mdm.tier}/raw/vendor_a_pharmacy_claims/',
  format => 'parquet'
);

CREATE OR REFRESH STREAMING TABLE ${mdm.catalog}.bronze.vendor_c_pharmacy_claims
AS SELECT * FROM STREAM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/${mdm.tier}/raw/vendor_c_pharmacy_claims/',
  format => 'parquet'
);

CREATE OR REFRESH STREAMING TABLE ${mdm.catalog}.bronze.vendor_id_map
COMMENT 'Path B per-vendor pbm_member_id -> enrollment_member_id map.'
AS SELECT * FROM STREAM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/${mdm.tier}/raw/vendor_id_map/',
  format => 'parquet'
);
