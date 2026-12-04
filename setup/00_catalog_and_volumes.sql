-- One-time manual setup, run once per workspace before the first `databricks bundle deploy`.
-- Asset Bundles manage schemas/volumes/pipelines/jobs/apps, but not catalogs themselves --
-- creating a catalog needs metastore-admin privilege, which on a Free Edition workspace
-- (one workspace, one metastore) just means "run this once as yourself."
--
-- Paste into the Databricks SQL editor in your workspace (SQL > SQL Editor), attached to
-- the Free Edition workspace's one SQL warehouse, and run.
--
-- Everything past this file is created declaratively by `databricks bundle deploy`
-- (resources/schemas.yml creates the bronze/silver/matching/gold schemas and the landing
-- volume) -- this is the one object bundles can't own.

CREATE CATALOG IF NOT EXISTS mdm
  COMMENT 'Member MDM: medallion lakehouse for patient entity resolution.';
