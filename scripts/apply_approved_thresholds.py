#!/usr/bin/env python3
"""Apply the most recent *approved* threshold recommendation to databricks.yml.

Reads gold.threshold_approvals joined to gold.threshold_recommendations, takes the latest
decision, and only when it is an approval rewrites the `default:` of threshold_upper and
threshold_lower in databricks.yml (comments untouched). It edits the file and stops: review
`git diff`, commit, then `databricks bundle deploy`. It never deploys.

    python scripts/apply_approved_thresholds.py --catalog mdm --profile free-edition
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from databricks.sdk import WorkspaceClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from mdm.retune import set_threshold_defaults  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default="mdm")
    parser.add_argument("--profile", default=None)
    parser.add_argument("--warehouse-id", default=None)
    args = parser.parse_args()

    client = WorkspaceClient(profile=args.profile) if args.profile else WorkspaceClient()
    warehouse_id = args.warehouse_id or next(iter(client.warehouses.list())).id

    result = client.statement_execution.execute_statement(
        warehouse_id=warehouse_id,
        statement=f"""
            SELECT a.decision, a.decided_by, a.decided_at,
                   r.recommended_upper, r.recommended_lower
            FROM {args.catalog}.gold.threshold_approvals a
            JOIN {args.catalog}.gold.threshold_recommendations r USING (recommendation_id)
            ORDER BY a.decided_at DESC LIMIT 1
        """,
        wait_timeout="30s",
    )
    rows = result.result.data_array if result.result and result.result.data_array else []
    if not rows:
        raise SystemExit("No approval recorded yet. Nothing to apply.")
    decision, decided_by, decided_at, upper, lower = rows[0]
    if decision != "approve":
        raise SystemExit(f"Latest decision is '{decision}' (by {decided_by}). Nothing to apply.")

    path = REPO_ROOT / "databricks.yml"
    path.write_text(set_threshold_defaults(path.read_text(), float(upper), float(lower)))
    print(f"Set threshold_upper={upper}, threshold_lower={lower} (approved by {decided_by}).")
    print("Review `git diff databricks.yml`, commit, then `databricks bundle deploy`.")


if __name__ == "__main__":
    main()
