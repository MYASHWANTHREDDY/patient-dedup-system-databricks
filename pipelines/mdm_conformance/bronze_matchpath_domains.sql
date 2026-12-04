-- Layer 1, match-path domains (Phase 20): no shared ID with anything, resolved later by
-- real matching against the golden population, not a join. VENDOR_B_PHARMACY is a PBM
-- relationship for some Vendor B members; VENDOR_D is a lab with no eligibility
-- relationship to any member at all.

CREATE OR REFRESH STREAMING TABLE ${mdm.catalog}.bronze.pharmacy_info
AS SELECT * FROM STREAM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/${mdm.tier}/raw/pharmacy_info/',
  format => 'parquet'
);

CREATE OR REFRESH STREAMING TABLE ${mdm.catalog}.bronze.lab_identity
AS SELECT * FROM STREAM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/${mdm.tier}/raw/lab_identity/',
  format => 'parquet'
);

CREATE OR REFRESH STREAMING TABLE ${mdm.catalog}.bronze.lab_results
AS SELECT * FROM STREAM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/${mdm.tier}/raw/lab_results/',
  format => 'parquet'
);
