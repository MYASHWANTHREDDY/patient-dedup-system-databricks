"""Job task: input quality gates, run after the Lakeflow pipeline and before
resolve_identities.py.

Computes a handful of aggregates over silver.patient_normalized / patient_quarantine,
applies mdm.quality_gates, appends every result to gold.quality_results (so the dashboard
and the alert can read history), and exits non-zero on a hard failure so the downstream
resolve_identities task never runs and the existing gold tables stay as they were.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime

from pyspark.sql import SparkSession

from mdm.quality_gates import DEFAULT_MAX_NULL_RATE, failed, run_gates


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", required=True)
    args = parser.parse_args()
    catalog = args.catalog

    spark = SparkSession.builder.getOrCreate()
    run_id = datetime.now(UTC).isoformat()

    null_exprs = ", ".join(
        f"count_if({col} IS NULL) AS null_{col}" for col in DEFAULT_MAX_NULL_RATE
    )
    agg = spark.sql(f"""
        SELECT count(*) AS total,
               {null_exprs},
               count_if(dob < DATE'1900-01-01' OR dob > current_date()) AS dob_bad
        FROM {catalog}.silver.patient_normalized
    """).first()
    duplicate_keys = spark.sql(f"""
        SELECT count(*) AS n FROM (
            SELECT source_vendor, source_record_id
            FROM {catalog}.silver.patient_normalized
            GROUP BY source_vendor, source_record_id HAVING count(*) > 1
        )
    """).first()["n"]
    genders = [
        r["gender"]
        for r in spark.sql(
            f"SELECT DISTINCT gender FROM {catalog}.silver.patient_normalized"
        ).collect()
    ]
    quarantined = spark.table(f"{catalog}.silver.patient_quarantine").count()

    results = run_gates(
        total_conformed=agg["total"],
        total_quarantined=quarantined,
        null_counts={col: agg[f"null_{col}"] for col in DEFAULT_MAX_NULL_RATE},
        duplicate_keys=duplicate_keys,
        dob_out_of_range=agg["dob_bad"],
        gender_values=genders,
    )

    rows = [
        (run_id, r.check_name, r.status, float(r.value) if r.value is not None else None, r.message)
        for r in results
    ]
    spark.createDataFrame(
        rows, "run_id STRING, check_name STRING, status STRING, value DOUBLE, message STRING"
    ).write.mode("append").saveAsTable(f"{catalog}.gold.quality_results")

    for r in results:
        print(f"[{r.status.upper():4}] {r.check_name}: {r.message}")

    hard = failed(results)
    if hard:
        print(f"{len(hard)} gate(s) failed; stopping before identity resolution.")
        sys.exit(1)


if __name__ == "__main__":
    main()
