-- Real, public reference code sets (ICD-10-CM, HCPCS Level II, LOINC, NDC) -- fetched once
-- by scripts/fetch_reference_codes.py, landed as CSV, loaded here as plain (non-streaming)
-- materialized views: static data, not a vendor feed, so Auto Loader's incremental file
-- discovery buys nothing -- a full batch read on every pipeline refresh is simpler and
-- correct. Not tier-scoped: the same reference tables serve ci and dev alike.

CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.bronze.reference_icd10cm
AS SELECT * FROM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/reference/icd10cm.csv',
  format => 'csv', header => true
);

CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.bronze.reference_hcpcs
AS SELECT * FROM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/reference/hcpcs.csv',
  format => 'csv', header => true
);

CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.bronze.reference_loinc
AS SELECT * FROM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/reference/loinc.csv',
  format => 'csv', header => true
);

CREATE OR REFRESH MATERIALIZED VIEW ${mdm.catalog}.bronze.reference_ndc
AS SELECT * FROM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/reference/ndc.csv',
  format => 'csv', header => true
);
