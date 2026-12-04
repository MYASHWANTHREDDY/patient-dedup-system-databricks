-- PII minimization via Unity Catalog column masks -- replacing the original project's
-- ssn_last4-by-convention pattern (enforced by discipline in the dbt models) with something
-- the catalog itself enforces regardless of which query reads the table.
--
-- Run once, BEFORE the pipeline's first run (reordered from an earlier version of this
-- file that ran masking after). Found empirically: a Lakeflow materialized view is
-- registered in Unity Catalog as a VIEW, not a TABLE -- `ALTER TABLE ... ALTER COLUMN ...
-- SET MASK` fails with EXPECT_TABLE_NOT_VIEW against patient_normalized /
-- pharmacy_info_normalized / lab_identity_normalized. The documented fix is declaring the
-- mask inline in the view's explicit column schema at creation time (`col TYPE MASK fn`,
-- see silver_member_eligibility.sql and silver_matchpath_domains.sql), which means the
-- mask function must already exist before the pipeline creates those tables.
-- Paste into the Databricks SQL editor in your workspace (SQL > SQL Editor) and run.
--
-- Verified empirically against a real Free Edition workspace: `is_account_group_member(...)`
-- (the normally-preferred mechanism) returns false even for an account admin, confirming
-- Free Edition's account-level groups aren't wired up for this check. `is_member(...)`
-- (workspace-local groups) does work -- this uses the built-in "admins" workspace group,
-- which a Free Edition workspace's owner is already a member of, so no new group needs to
-- be created. On a workspace with proper account-group support, swap in
-- `is_account_group_member('mdm_pii_readers')` against a purpose-built group instead of
-- piggybacking on "admins".

CREATE OR REPLACE FUNCTION mdm.silver.mask_ssn(ssn STRING)
RETURNS STRING
COMMENT 'SSN visible to workspace admins only, everyone else sees last 4 digits.'
RETURN CASE
  WHEN is_member('admins') THEN ssn
  WHEN ssn IS NULL THEN NULL
  ELSE concat('***-**-', right(ssn, 4))
END;

CREATE OR REPLACE FUNCTION mdm.silver.mask_phone(phone STRING)
RETURNS STRING
COMMENT 'Phone visible to workspace admins only, everyone else sees it redacted.'
RETURN CASE
  WHEN is_member('admins') THEN phone
  ELSE NULL
END;
