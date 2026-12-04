-- Layer 1: member eligibility, as received from three vendors. Three different schemas on
-- purpose (PROJECT_CONSTITUTION.md #8) -- no renaming, no cleaning, dates stay STRING.
-- Auto Loader incrementally discovers new Parquet files dropped under the landing volume;
-- at this project's batch/dev-tier scale there's one drop per land_to_databricks.sh run,
-- but the mechanism is the same one a continuously-arriving vendor feed would use.

CREATE OR REFRESH STREAMING TABLE ${mdm.catalog}.bronze.vendor_a
COMMENT 'Vendor A member eligibility, as received.'
AS SELECT * FROM STREAM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/${mdm.tier}/raw/vendor_a/',
  format => 'parquet'
);

CREATE OR REFRESH STREAMING TABLE ${mdm.catalog}.bronze.vendor_b
COMMENT 'Vendor B member eligibility, as received.'
AS SELECT * FROM STREAM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/${mdm.tier}/raw/vendor_b/',
  format => 'parquet'
);

CREATE OR REFRESH STREAMING TABLE ${mdm.catalog}.bronze.vendor_c
COMMENT 'Vendor C member eligibility, as received. No SSN from this vendor (see silver layer).'
AS SELECT * FROM STREAM read_files(
  '/Volumes/${mdm.catalog}/bronze/landing/${mdm.tier}/raw/vendor_c/',
  format => 'parquet'
);
