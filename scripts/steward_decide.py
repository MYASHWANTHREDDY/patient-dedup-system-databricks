#!/usr/bin/env python3
"""Stage 5: log a steward's decision on a gray-zone pair from mdm.matching.review_queue.

A stand-in for the Stage 6 Databricks App's "Merge" / "Split" / "Defer" buttons -- the
same write, run by hand instead of by a click, so the steward-decision data model
(mdm.steward, gold.steward_decisions, and jobs/resolve_identities.py's use of confirmed
merges) can be exercised and demoed before the UI exists.

Runs the INSERT against a SQL warehouse via the Databricks SDK, using the same CLI
profile auth as the rest of this project -- no Databricks Connect setup required.

Usage:
    python scripts/steward_decide.py --catalog mdm \
        --record-key-a VENDOR_A:00000001 --record-key-b VENDOR_B:00000001 \
        --decision merge --decided-by you@example.com \
        --reason "Same DOB and SSN, name difference is a known nickname" \
        [--profile free-edition] [--warehouse-id <id>]

List open review items first with:
    databricks experimental aitools tools query \
        "SELECT * FROM mdm.gold.review_queue WHERE status = 'pending'" --profile <profile>
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from datetime import UTC, datetime

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementParameterListItem as Param

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from mdm.steward import VALID_DECISIONS  # noqa: E402


def resolve_warehouse_id(client: WorkspaceClient, explicit: str | None) -> str:
    if explicit:
        return explicit
    warehouses = list(client.warehouses.list())
    if not warehouses:
        raise SystemExit(
            "No SQL warehouse found in this workspace. Pass --warehouse-id explicitly."
        )
    return warehouses[0].id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default="mdm")
    parser.add_argument("--record-key-a", required=True)
    parser.add_argument("--record-key-b", required=True)
    parser.add_argument("--decision", required=True, choices=VALID_DECISIONS)
    parser.add_argument("--decided-by", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--profile", default=None)
    parser.add_argument("--warehouse-id", default=None)
    args = parser.parse_args()

    client = WorkspaceClient(profile=args.profile) if args.profile else WorkspaceClient()
    warehouse_id = resolve_warehouse_id(client, args.warehouse_id)

    score_row = client.statement_execution.execute_statement(
        warehouse_id=warehouse_id,
        statement=(
            f"SELECT score FROM {args.catalog}.matching.review_queue "
            f"WHERE record_key_a = :a AND record_key_b = :b"
        ),
        parameters=[
            Param(name="a", value=args.record_key_a),
            Param(name="b", value=args.record_key_b),
        ],
        wait_timeout="30s",
    )
    data = score_row.result.data_array if score_row.result else None
    if not data:
        raise SystemExit(
            f"No pair ({args.record_key_a}, {args.record_key_b}) found in "
            f"{args.catalog}.matching.review_queue -- check the record keys, or that pair "
            "may never have been in the gray zone."
        )
    score = float(data[0][0])

    decision_id = str(uuid.uuid4())
    decided_at = datetime.now(UTC).isoformat()

    client.statement_execution.execute_statement(
        warehouse_id=warehouse_id,
        statement=f"""
            CREATE TABLE IF NOT EXISTS {args.catalog}.gold.steward_decisions (
                decision_id STRING, record_key_a STRING, record_key_b STRING,
                score DOUBLE, decision STRING, decided_by STRING,
                decided_at TIMESTAMP, reason STRING
            )
        """,
        wait_timeout="30s",
    )

    client.statement_execution.execute_statement(
        warehouse_id=warehouse_id,
        statement=(
            f"INSERT INTO {args.catalog}.gold.steward_decisions "
            "(decision_id, record_key_a, record_key_b, score, decision, decided_by, "
            "decided_at, reason) VALUES (:decision_id, :a, :b, :score, :decision, :by, "
            ":at, :reason)"
        ),
        parameters=[
            Param(name="decision_id", value=decision_id),
            Param(name="a", value=args.record_key_a),
            Param(name="b", value=args.record_key_b),
            Param(name="score", value=str(score), type="DOUBLE"),
            Param(name="decision", value=args.decision),
            Param(name="by", value=args.decided_by),
            Param(name="at", value=decided_at, type="TIMESTAMP"),
            Param(name="reason", value=args.reason),
        ],
        wait_timeout="30s",
    )

    print(f"Logged decision_id={decision_id}: {args.decision} on "
          f"({args.record_key_a}, {args.record_key_b}), score={score:.4f}")
    if args.decision == "merge":
        print(
            "This will be applied as a forced union the next time "
            "jobs/resolve_identities.py runs (scripts/run_pipeline.sh / the mdm_matching job)."
        )


if __name__ == "__main__":
    main()
