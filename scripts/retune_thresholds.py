#!/usr/bin/env python3
"""Stage 5b: recommend new threshold_upper/threshold_lower from accumulated steward
decisions.

Stage 3's thresholds (docs/threshold-derivation.md) were measured against the synthetic
generator's own ground truth -- necessarily a proxy, and weakest exactly in the gray zone,
since that's the score range the generator's noise model makes genuinely ambiguous. A
steward's `merge`/`split` decision on a gray-zone pair (gold.steward_decisions) is real
human-confirmed label, not a proxy, for precisely that range.

Reuses mdm.threshold_sweep.precision_recall_curve/find_thresholds unchanged -- the same
method docs/threshold-derivation.md used against ground truth, applied here to the
steward-labeled subset instead. Never writes to databricks.yml or redeploys: a threshold
change is a deliberate edit + redeploy, same as the original derivation. This script only
recommends and logs the recommendation to gold.threshold_recommendations for audit.

Requires at least MIN_DECISIONS labeled pairs, with both a 'merge' and a 'split' among
them, before producing a numeric recommendation -- below that the precision-recall curve
has nothing to separate and any number it produced would be noise, not a measurement. This
is a judgment call for this port, not a value carried over from the original project.

    python scripts/retune_thresholds.py --catalog mdm --profile free-edition
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import yaml
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementParameterListItem as Param

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from mdm.arbitration import AUTO_DECIDER  # noqa: E402
from mdm.retune import impact  # noqa: E402
from mdm.threshold_sweep import find_thresholds, precision_recall_curve  # noqa: E402

MIN_DECISIONS = 20
AUTO_PREFIX = AUTO_DECIDER.split(":")[0]  # auto decisions aren't human labels
REPO_ROOT = Path(__file__).resolve().parents[1]


def resolve_warehouse_id(client: WorkspaceClient, explicit: str | None) -> str:
    if explicit:
        return explicit
    warehouses = list(client.warehouses.list())
    if not warehouses:
        raise SystemExit("No SQL warehouse found. Pass --warehouse-id explicitly.")
    return warehouses[0].id


def fetch_labeled_decisions(
    client: WorkspaceClient, warehouse_id: str, catalog: str
) -> pd.DataFrame:
    result = client.statement_execution.execute_statement(
        warehouse_id=warehouse_id,
        statement=f"""
            WITH latest AS (
                SELECT record_key_a, record_key_b, decision, decided_by,
                       row_number() OVER (
                           PARTITION BY record_key_a, record_key_b ORDER BY decided_at DESC
                       ) AS rn
                FROM {catalog}.gold.steward_decisions
            )
            SELECT s.score, l.decision
            FROM latest l
            JOIN {catalog}.matching.scored_pairs s
              ON s.record_key_a = l.record_key_a AND s.record_key_b = l.record_key_b
            WHERE l.rn = 1 AND l.decision IN ('merge', 'split')
              AND l.decided_by NOT LIKE '{AUTO_PREFIX}%'
        """,
        wait_timeout="30s",
    )
    rows = result.result.data_array if result.result else []
    return pd.DataFrame(rows, columns=["score", "decision"]).assign(
        score=lambda df: df["score"].astype(float)
    )


def current_thresholds() -> tuple[float, float]:
    with open(REPO_ROOT / "databricks.yml") as f:
        bundle = yaml.safe_load(f)
    variables = bundle["variables"]
    upper = float(variables["threshold_upper"]["default"])
    lower = float(variables["threshold_lower"]["default"])
    return upper, lower


def log_recommendation(
    client: WorkspaceClient,
    warehouse_id: str,
    catalog: str,
    *,
    num_decisions: int,
    num_merge: int,
    num_split: int,
    current_upper: float,
    current_lower: float,
    recommended_upper: float | None,
    recommended_lower: float | None,
    impact_json: str | None = None,
) -> str:
    recommendation_id = str(uuid.uuid4())
    client.statement_execution.execute_statement(
        warehouse_id=warehouse_id,
        statement=f"""
            CREATE TABLE IF NOT EXISTS {catalog}.gold.threshold_recommendations (
                recommendation_id STRING, recommended_at TIMESTAMP,
                num_decisions INT, num_merge INT, num_split INT,
                current_upper DOUBLE, current_lower DOUBLE,
                recommended_upper DOUBLE, recommended_lower DOUBLE
            )
        """,
        wait_timeout="30s",
    )
    # Added later (impact preview + approval flow). Idempotent: ignore "already exists".
    try:
        client.statement_execution.execute_statement(
            warehouse_id=warehouse_id,
            statement=(
                f"ALTER TABLE {catalog}.gold.threshold_recommendations "
                "ADD COLUMNS (impact_json STRING)"
            ),
            wait_timeout="30s",
        )
    except Exception:
        pass
    client.statement_execution.execute_statement(
        warehouse_id=warehouse_id,
        statement=f"""
            INSERT INTO {catalog}.gold.threshold_recommendations
            (recommendation_id, recommended_at, num_decisions, num_merge, num_split,
             current_upper, current_lower, recommended_upper, recommended_lower, impact_json)
            VALUES (:id, :at, :n, :nm, :ns, :cu, :cl, :ru, :rl, :ij)
        """,
        parameters=[
            Param(name="id", value=recommendation_id),
            Param(name="at", value=datetime.now(UTC).isoformat(), type="TIMESTAMP"),
            Param(name="n", value=str(num_decisions), type="INT"),
            Param(name="nm", value=str(num_merge), type="INT"),
            Param(name="ns", value=str(num_split), type="INT"),
            Param(name="cu", value=str(current_upper), type="DOUBLE"),
            Param(name="cl", value=str(current_lower), type="DOUBLE"),
            Param(
                name="ru",
                value=str(recommended_upper) if recommended_upper is not None else None,
                type="DOUBLE",
            ),
            Param(
                name="rl",
                value=str(recommended_lower) if recommended_lower is not None else None,
                type="DOUBLE",
            ),
            Param(name="ij", value=impact_json),
        ],
        wait_timeout="30s",
    )
    return recommendation_id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default="mdm")
    parser.add_argument("--profile", default=None)
    parser.add_argument("--warehouse-id", default=None)
    args = parser.parse_args()

    client = WorkspaceClient(profile=args.profile) if args.profile else WorkspaceClient()
    warehouse_id = resolve_warehouse_id(client, args.warehouse_id)

    labeled = fetch_labeled_decisions(client, warehouse_id, args.catalog)
    num_merge = int((labeled["decision"] == "merge").sum())
    num_split = int((labeled["decision"] == "split").sum())
    num_decisions = len(labeled)

    current_upper, current_lower = current_thresholds()

    print(f"Labeled steward decisions: {num_decisions} ({num_merge} merge, {num_split} split)")
    print(f"Current thresholds: upper={current_upper} lower={current_lower}")

    if num_decisions < MIN_DECISIONS or num_merge == 0 or num_split == 0:
        print(
            f"Not enough data to recommend new thresholds yet (need >= {MIN_DECISIONS} "
            "decisions with at least one merge and one split). Current thresholds unchanged."
        )
        log_recommendation(
            client,
            warehouse_id,
            args.catalog,
            num_decisions=num_decisions,
            num_merge=num_merge,
            num_split=num_split,
            current_upper=current_upper,
            current_lower=current_lower,
            recommended_upper=None,
            recommended_lower=None,
        )
        return

    scores = labeled["score"]
    labels = labeled["decision"] == "merge"
    curve = precision_recall_curve(scores, labels)
    recommended_upper, recommended_lower = find_thresholds(curve)

    print(f"Recommended thresholds: upper={recommended_upper} lower={recommended_lower}")

    before = impact(scores, labels, upper=current_upper, lower=current_lower)
    after = impact(scores, labels, upper=recommended_upper, lower=recommended_lower)
    for name, i in (("current    ", before), ("recommended", after)):
        print(
            f"  {name}: auto={i.auto_match} review={i.review} non_match={i.non_match} "
            f"false_merges={i.false_merges} missed_matches={i.missed_matches}"
        )
    impact_json = json.dumps({"current": before.as_dict(), "recommended": after.as_dict()})
    print(
        "Not applied automatically -- update databricks.yml's threshold_upper/"
        "threshold_lower variables by hand and redeploy if you want to use this."
    )

    log_recommendation(
        client,
        warehouse_id,
        args.catalog,
        num_decisions=num_decisions,
        num_merge=num_merge,
        num_split=num_split,
        current_upper=current_upper,
        current_lower=current_lower,
        recommended_upper=recommended_upper,
        recommended_lower=recommended_lower,
        impact_json=impact_json,
    )


if __name__ == "__main__":
    main()
