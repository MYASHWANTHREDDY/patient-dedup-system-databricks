# Operating the system

Features added after the first end-to-end run. Each says plainly what has and hasn't been
exercised against a live workspace.

## Quality gates

`jobs/quality_gate.py` runs after the pipeline and before `resolve_identities`. It checks
conformed row count, duplicate `(source_vendor, source_record_id)` keys, quarantine rate,
DOB range, the gender domain, and per-column null rates, and appends every result to
`gold.quality_results` (`run_id, check_name, status, value, message`).

| Status | Effect |
|---|---|
| `pass` | none |
| `warn` | recorded; the run continues |
| `fail` | the job exits non-zero and `resolve_identities` does not run, so the existing gold tables are left as they were |

Limits live in `src/mdm/quality_gates.py`. The check logic is unit-tested. The Spark job that
feeds it has **not been run on Databricks yet**. It imports the `mdm` wheel, so run
`make land-code` before the next job run.

## Threshold tuning with an approval step

1. `scripts/retune_thresholds.py` proposes thresholds from human steward decisions and now
   also records where the labeled pairs would land under the current and the proposed
   thresholds (auto-match, review, non-match, false merges, missed matches).
2. The workbench's **Threshold tuning** tab shows that comparison. A steward records
   *approve* or *reject* with a note in `gold.threshold_approvals`.
3. `scripts/apply_approved_thresholds.py` reads the latest approval and, if it is an
   approval, rewrites `threshold_upper` / `threshold_lower` in `databricks.yml`. Review the
   diff, commit, and `databricks bundle deploy`.

Decisions logged by auto-arbitration are excluded from the labels, because they are rule
output rather than human judgment. The impact and rewrite logic is unit-tested; the SQL
plumbing, the app tab and the approval table have **not been run live**. The app's service
principal already has `MODIFY` and `CREATE TABLE` on `mdm.gold`, which covers the approvals table.

## Auto-arbitration

`scripts/auto_arbitrate.py` is a dry run by default. It prints how many pending pairs the
rules would settle and how many would stay with stewards. `--apply` logs the decisions as
`auto-arbitration:v1`. Rules and their limits are in `src/mdm/arbitration.py` and are
unit-tested. Run the dry run and read the sample before applying: it will change the live
review queue and, through merges, the golden records.

## Alerts

`resources/mdm_alerts.yml` defines two SQL alerts, notifying the person who deploys:

- review backlog above 1000 pending pairs (it is 475 today)
- any failing or warning check in the latest `gold.quality_results` run

Alert resources need Databricks CLI 0.279.0 or later. Run `databricks bundle validate`
before the first deploy. The second alert reports an error until the job has run once.

## CI and deployment

`.github/workflows/ci.yml` runs lint and unit tests on every push and pull request, and a
`bundle-validate` job that runs only when the `DATABRICKS_HOST` and `DATABRICKS_TOKEN`
repository secrets exist. It has run on every push to `main` and is green.
`.github/workflows/deploy.yml` is manual (`workflow_dispatch`) and runs validate then
deploy for the chosen target. It has not been triggered on GitHub yet -- every deploy so
far has gone through the local CLI (`databricks bundle deploy`).

## Households

`src/mdm/household.py` groups members by normalized address into dated households
(`family` when they share a last name, `cohabitant` otherwise). It is not wired into the
job; see decision 8 in `decisions.md`.
