# Stage 6: steward workbench (Databricks App)

`app/` is a Streamlit Databricks App over the Stage 5 steward-decision data model. It's
the real UI `scripts/steward_decide.py` stood in for while that was being built -- same
underlying write (an `INSERT` into `gold.steward_decisions`), now with a browsable queue
and record comparison instead of hand-typed record keys.

## Layout

```text
app/
  app.py            Streamlit app: review queue, decision history, pipeline metrics
  app.yaml          Databricks Apps runtime config (command, env/valueFrom)
  requirements.txt  databricks-sdk only -- see its own comment on why pandas isn't pinned
resources/mdm_app.app.yml   Asset Bundle resource: app name, source path, SQL warehouse binding
```

## Auth

Two different identities, used for two different things:

- **Queries run as the app's service principal** (`WorkspaceClient()` with no explicit
  token) against the SQL warehouse bound in `resources/mdm_app.app.yml`
  (`sql_warehouse` resource, `CAN_USE`, injected via `app.yaml`'s
  `DATABRICKS_WAREHOUSE_ID` `valueFrom`). This is the documented, simple path for a
  Streamlit app's data access -- no `user_api_scopes` needed for it.
- **The steward's own identity for the audit trail** (`decided_by`) comes from the
  user's forwarded access token (`st.context.headers["x-forwarded-access-token"]`),
  resolved via `WorkspaceClient(host=..., token=...).current_user.me()`. This works with
  no extra scope declaration because `iam.current-user:read` is in the identity-only
  default scope set every Databricks App gets even when `user_api_scopes` is empty.

## Pages

- **Review queue** — every `pending` pair from `gold.review_queue`, highest score first.
  Pick one, see both records side by side (`silver.patient_normalized`, SSN truncated to
  last 4 in the query itself, never selecting the full column), and submit `merge` /
  `split` / `defer` with a required reason. Same write path and decision semantics as
  `scripts/steward_decide.py` / `mdm.steward.VALID_DECISIONS`.
- **Decision history** — the last 100 rows of `gold.steward_decisions`, newest first.
- **Pipeline metrics** — pending-review count, the latest `gold.evaluation_metrics` row
  (precision/recall/golden records), and the last 20 `gold.threshold_recommendations`
  rows (Stage 5b).

## Deployed and verified

```bash
databricks bundle deploy --profile free-edition
databricks bundle run steward_workbench --profile free-edition
```

Resolved app name: `mdm-steward-<workspace-user>` (per-developer by default, exactly the
30-character limit at this workspace's username length — see `databricks.yml`'s
`app_name` variable comment).

**One manual step after the first deploy**: binding the `sql_warehouse` resource in
`resources/mdm_app.app.yml` auto-grants the app's service principal `CAN_USE` on the
*warehouse* -- it does nothing for Unity Catalog object access. Run
[`setup/03_app_grants.sql`](../setup/03_app_grants.sql) once, after the app's first
deploy, to grant it `USE CATALOG`/`USE SCHEMA`/`SELECT` on `mdm.gold` and `mdm.silver`,
plus `MODIFY`/`CREATE TABLE` on `mdm.gold` for logging decisions. Without it every query
the app runs fails with `INSUFFICIENT_PRIVILEGES: USE CATALOG on mdm` -- found by
actually hitting it against this workspace, not anticipated in advance.

What was actually checked, not assumed:

- `databricks bundle run` reported `App started successfully`, and `databricks apps logs`
  showed a clean Streamlit boot with no Python traceback.
- An authenticated HTTPS request to the app URL (bearer token from `databricks auth
  token`) returned `200` and the Streamlit SPA shell.
- Every SQL shape `app.py` runs (the side-by-side record lookup with `right(ssn, 4)`, the
  `review_queue` status breakdown) was run directly against the real warehouse with real
  record keys first, confirming the exact query text is valid and returns the expected
  columns.
- A real dependency conflict was caught and fixed before calling this verified: pinning
  `pandas==3.0.3` in `app/requirements.txt` (copying this repo's own pin) broke the App
  runtime's pre-installed Streamlit/gradio/`databricks-sql-connector`, which all require
  `pandas<3`. Fixed by not pinning pandas in the app at all -- it doesn't need a specific
  version, and the platform's pre-installed one is already compatible with everything
  else it installs.
- An actual click-through in a live, authenticated browser session surfaced two more real
  bugs, neither caught by the checks above:
  - `execute_statement`'s own `wait_timeout` maxes out at 50s, not long enough to cover a
    cold SQL warehouse spinning up from idle. The app's original code took whatever came
    back after the wait as final, so a still-PENDING result silently looked like an empty
    result set (no manifest, no rows) -- the Review queue tab said "No pending pairs"
    and the Pipeline metrics tab threw `KeyError: 'status'`, same root cause. Fixed in
    `app.py`'s `_execute` by polling `get_statement` until the query actually reaches a
    terminal state, and raising a real error if it fails instead of returning empty.
  - The app's service principal had `CAN_USE` on the SQL warehouse (auto-granted by
    binding the `sql_warehouse` resource) but no Unity Catalog grants at all, so every
    query failed with `INSUFFICIENT_PRIVILEGES: USE CATALOG on mdm`. This is a real gap
    in what `databricks bundle deploy` can automate -- see `setup/03_app_grants.sql`
    above and its one-time manual fix.
