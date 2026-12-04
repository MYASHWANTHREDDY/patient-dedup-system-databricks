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

**Not checked**: an actual interactive click-through (selecting a pair in the live browser
UI and submitting a decision through it) — this session has no authenticated browser
session against this private App. Everything the UI calls was verified directly against
the warehouse instead; the gap is specifically "does Streamlit's own widget wiring behave
as written," which is lower-risk than the query logic but isn't nothing. Worth a real
click-through before treating this as fully production-verified.
