#!/usr/bin/env python3
"""Propose (and optionally log) auto-arbitration decisions for gray-zone pairs.

Dry run by default: prints what the rules would decide and how many pairs would be left for
a steward. With --apply it inserts the decisions into gold.steward_decisions with
decided_by = 'auto-arbitration:<version>', so they flow through the normal merge path on
the next job run but are excluded from threshold re-tuning (they are rule output, not
human labels). See src/mdm/arbitration.py for the rules.

SSN is masked for non-admins (setup/02_pii_masks.sql), but the last four digits, which is
all the rules use, are visible to everyone.

    python scripts/auto_arbitrate.py --catalog mdm --profile free-edition            # dry run
    python scripts/auto_arbitrate.py --catalog mdm --profile free-edition --apply
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from datetime import UTC, datetime

import pandas as pd
import yaml
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementParameterListItem as Param

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from mdm.arbitration import AUTO_DECIDER, arbitrate  # noqa: E402

FIELDS = ["first_name", "last_name", "dob", "gender", "ssn_last4"]


def query(client, warehouse_id: str, statement: str) -> pd.DataFrame:
    result = client.statement_execution.execute_statement(
        warehouse_id=warehouse_id, statement=statement, wait_timeout="50s"
    )
    cols = [c.name for c in result.manifest.schema.columns] if result.manifest else []
    rows = result.result.data_array if result.result and result.result.data_array else []
    return pd.DataFrame(rows, columns=cols)


def thresholds() -> tuple[float, float]:
    root = os.path.join(os.path.dirname(__file__), "..", "databricks.yml")
    variables = yaml.safe_load(open(root))["variables"]
    return float(variables["threshold_upper"]["default"]), float(
        variables["threshold_lower"]["default"]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default="mdm")
    parser.add_argument("--profile", default=None)
    parser.add_argument("--warehouse-id", default=None)
    parser.add_argument("--apply", action="store_true", help="log decisions (default: dry run)")
    args = parser.parse_args()

    client = WorkspaceClient(profile=args.profile) if args.profile else WorkspaceClient()
    warehouse_id = args.warehouse_id or next(iter(client.warehouses.list())).id
    cat = args.catalog
    upper, lower = thresholds()

    pending = query(
        client,
        warehouse_id,
        f"SELECT record_key_a, record_key_b, score FROM {cat}.gold.review_queue "
        "WHERE status = 'pending'",
    )
    if pending.empty:
        print("No pending pairs.")
        return
    keys = sorted(set(pending["record_key_a"]) | set(pending["record_key_b"]))
    in_list = ", ".join("'" + k.replace("'", "''") + "'" for k in keys)
    records = query(
        client,
        warehouse_id,
        f"SELECT record_key, first_name, last_name, dob, gender, right(ssn, 4) AS ssn_last4 "
        f"FROM {cat}.silver.patient_normalized WHERE record_key IN ({in_list})",
    ).set_index("record_key")

    proposals = []
    for row in pending.itertuples():
        if row.record_key_a not in records.index or row.record_key_b not in records.index:
            continue
        a = records.loc[row.record_key_a][FIELDS].to_dict()
        b = records.loc[row.record_key_b][FIELDS].to_dict()
        got = arbitrate(a, b, float(row.score), upper=upper, lower=lower)
        if got:
            proposals.append((row, got))

    merges = sum(1 for _, g in proposals if g.decision == "merge")
    print(
        f"{len(pending)} pending pairs: {len(proposals)} settled by rules "
        f"({merges} merge, {len(proposals) - merges} split), "
        f"{len(pending) - len(proposals)} left for stewards."
    )
    for row, got in proposals[:10]:
        print(f"  {got.decision:5} {got.rule:28} {row.record_key_a} <-> {row.record_key_b}")

    if not args.apply:
        print("Dry run. Re-run with --apply to log these decisions.")
        return

    for row, got in proposals:
        client.statement_execution.execute_statement(
            warehouse_id=warehouse_id,
            statement=f"""
                INSERT INTO {cat}.gold.steward_decisions
                (decision_id, record_key_a, record_key_b, score, decision, decided_by,
                 decided_at, reason)
                VALUES (:id, :a, :b, :score, :decision, :by, :at, :reason)
            """,
            parameters=[
                Param(name="id", value=str(uuid.uuid4())),
                Param(name="a", value=row.record_key_a),
                Param(name="b", value=row.record_key_b),
                Param(name="score", value=str(row.score), type="DOUBLE"),
                Param(name="decision", value=got.decision),
                Param(name="by", value=AUTO_DECIDER),
                Param(name="at", value=datetime.now(UTC).isoformat(), type="TIMESTAMP"),
                Param(name="reason", value=f"[{got.rule}] {got.reason}"),
            ],
            wait_timeout="30s",
        )
    print(f"Logged {len(proposals)} decisions as {AUTO_DECIDER}.")


if __name__ == "__main__":
    main()
