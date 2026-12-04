-- One-time manual setup, run once per workspace after the Stage 6 steward workbench App
-- has been deployed at least once (`databricks bundle deploy` + `databricks bundle run
-- steward_workbench`) -- the App's service principal doesn't exist until then, so this
-- can't be a bundle resource itself.
--
-- Paste into the Databricks SQL editor in your workspace (SQL > SQL Editor) and run, after
-- substituting <APP_SERVICE_PRINCIPAL_APPLICATION_ID> below with the real value from:
--   databricks apps get <app-name> --profile <profile>
-- (the `service_principal_client_id` field).
--
-- Found empirically, not something `databricks bundle deploy` does for you: binding a SQL
-- warehouse resource in resources/mdm_app.app.yml auto-grants CAN_USE on the warehouse
-- itself, but that's a compute-layer permission only -- it says nothing about which
-- Unity Catalog objects the app's service principal can actually query through it. Without
-- these grants the app's own queries fail with INSUFFICIENT_PRIVILEGES: USE CATALOG on
-- mdm (confirmed against a real deployment, not assumed).

GRANT USE CATALOG ON CATALOG mdm TO `<APP_SERVICE_PRINCIPAL_APPLICATION_ID>`;
GRANT USE SCHEMA ON SCHEMA mdm.gold TO `<APP_SERVICE_PRINCIPAL_APPLICATION_ID>`;
GRANT USE SCHEMA ON SCHEMA mdm.silver TO `<APP_SERVICE_PRINCIPAL_APPLICATION_ID>`;
-- Read access: the review queue, record comparison, and pipeline-metrics tabs.
GRANT SELECT ON SCHEMA mdm.gold TO `<APP_SERVICE_PRINCIPAL_APPLICATION_ID>`;
GRANT SELECT ON SCHEMA mdm.silver TO `<APP_SERVICE_PRINCIPAL_APPLICATION_ID>`;
-- Write access: logging a steward decision (gold.steward_decisions INSERT, and the
-- CREATE TABLE IF NOT EXISTS the app issues defensively before it).
GRANT MODIFY ON SCHEMA mdm.gold TO `<APP_SERVICE_PRINCIPAL_APPLICATION_ID>`;
GRANT CREATE TABLE ON SCHEMA mdm.gold TO `<APP_SERVICE_PRINCIPAL_APPLICATION_ID>`;
