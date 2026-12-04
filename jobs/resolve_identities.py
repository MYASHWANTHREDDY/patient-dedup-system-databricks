"""Stage 4: crosswalk resolution, golden-record survivorship, and the gold layer.

Runs as a Databricks Job task (resources/mdm_matching.job.yml), after the mdm_conformance
Lakeflow pipeline has produced mdm.matching.clusters. This step is deliberately NOT a
Lakeflow dataset: crosswalk resolution reads its own previous output (the existing
gold.crosswalk, to carry PGIDs forward across runs) and applies a deterministic,
order-dependent sequential algorithm (mdm.crosswalk.resolve_crosswalk) -- exactly the kind
of self-referential, stateful computation Lakeflow materialized views (full recompute from
current inputs only) aren't a fit for. A Databricks Job task, orchestrated like any other
step, is the natural place for it -- this is the "Databricks Jobs/Workflows" piece of the
port.

Reuses mdm.crosswalk / mdm.survivorship / mdm.pipeline unchanged, the same way the Lakeflow
matching stage reuses mdm.comparators / mdm.scoring / mdm.backends.spark.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime

import yaml
from pyspark.sql import SparkSession
from pyspark.sql.types import (
    DateType,
    DoubleType,
    IntegerType,
    StringType,
    StructField,
    StructType,
)

from mdm.crosswalk import CrosswalkEntry, resolve_crosswalk
from mdm.pipeline import build_serving_tables, next_crosswalk_sequence, sanitize_nan
from mdm.steward import apply_steward_merges


def load_thresholds(catalog: str) -> dict:
    with open(f"/Volumes/{catalog}/bronze/landing/config/matching.yml") as f:
        config = yaml.safe_load(f)
    return {
        "survivorship_rule_chain": config["survivorship"]["rule_chain"],
        "vendor_trust": config["survivorship"]["vendor_trust"],
    }


def build_membership(clusters_rows: list, all_record_keys: list[str]) -> dict[str, tuple]:
    """Mirrors mdm.clustering.finalize_cluster_membership (flagged clusters -> singletons)
    plus mdm.pipeline.run_matching's "every record gets a cluster" default -- but starting
    from the already-computed mdm.matching.clusters table instead of re-running
    build_clusters, since clustering already happened in the Lakeflow pipeline."""
    membership: dict[str, tuple] = {}
    for row in clusters_rows:
        members = tuple(sorted(row.members))
        if row.flagged:
            for member in members:
                membership[member] = (member,)
        else:
            for member in members:
                membership[member] = members
    for record_key in all_record_keys:
        membership.setdefault(record_key, (record_key,))
    return membership


def load_latest_steward_decisions(spark, catalog: str):
    """One row per (record_key_a, record_key_b), the most recent decision only -- a
    steward can revisit and change a call, and the latest one should win."""
    if not spark.catalog.tableExists(f"{catalog}.gold.steward_decisions"):
        return spark.createDataFrame(
            [], "record_key_a STRING, record_key_b STRING, decision STRING"
        )
    return spark.sql(f"""
        SELECT record_key_a, record_key_b, decision
        FROM (
            SELECT record_key_a, record_key_b, decision,
                   row_number() OVER (
                       PARTITION BY record_key_a, record_key_b ORDER BY decided_at DESC
                   ) AS rn
            FROM {catalog}.gold.steward_decisions
        )
        WHERE rn = 1
    """)


def load_existing_crosswalk(spark, catalog: str) -> dict[str, CrosswalkEntry]:
    if not spark.catalog.tableExists(f"{catalog}.gold.crosswalk"):
        return {}
    rows = spark.table(f"{catalog}.gold.crosswalk").collect()
    return {
        row.record_key: CrosswalkEntry(
            row.record_key, row.patient_global_id, row.first_seen_run, row.last_seen_run
        )
        for row in rows
    }


def write_gold_tables(
    spark,
    catalog: str,
    new_crosswalk: dict[str, CrosswalkEntry],
    identity_events: list,
    golden_records: list[dict],
    field_lineage_rows: list,
    alternate_ids: list[dict],
    membership_rows: list[dict],
    review_pairs_df,
) -> None:
    crosswalk_schema = StructType(
        [
            StructField("record_key", StringType(), False),
            StructField("patient_global_id", StringType(), False),
            StructField("first_seen_run", StringType(), False),
            StructField("last_seen_run", StringType(), False),
        ]
    )
    crosswalk_rows = [
        (e.record_key, e.patient_global_id, e.first_seen_run, e.last_seen_run)
        for e in new_crosswalk.values()
    ]
    spark.createDataFrame(crosswalk_rows, crosswalk_schema).write.mode("overwrite").saveAsTable(
        f"{catalog}.gold.crosswalk"
    )

    # Append, not overwrite: a permanent audit trail of create/merge/split history across
    # every run (never expires, never gets wiped even by --full-refresh-all on the Lakeflow
    # pipeline, since this table lives entirely outside it).
    events_schema = StructType(
        [
            StructField("event_type", StringType(), False),
            StructField("surviving_id", StringType(), False),
            StructField("retired_id", StringType(), True),
            StructField("run_id", StringType(), False),
            StructField("reason", StringType(), False),
        ]
    )
    events_rows = [
        (e.event_type, e.surviving_id, e.retired_id, e.run_id, e.reason) for e in identity_events
    ]
    events_df = spark.createDataFrame(events_rows, events_schema)
    if spark.catalog.tableExists(f"{catalog}.gold.identity_events"):
        events_df.write.mode("append").saveAsTable(f"{catalog}.gold.identity_events")
    else:
        events_df.write.mode("overwrite").saveAsTable(f"{catalog}.gold.identity_events")

    demographics_schema = StructType(
        [
            StructField("patient_global_id", StringType(), False),
            StructField("first_name", StringType(), True),
            StructField("last_name", StringType(), True),
            StructField("dob", DateType(), True),
            StructField("gender", StringType(), True),
            StructField("ssn_last4", StringType(), True),
        ]
    )
    demographics_rows = [
        (
            g["patient_global_id"],
            g["first_name"],
            g["last_name"],
            g["dob"],
            g["gender"],
            g["ssn_last4"],
        )
        for g in golden_records
    ]
    spark.createDataFrame(demographics_rows, demographics_schema).write.mode(
        "overwrite"
    ).saveAsTable(f"{catalog}.gold.member_demographics")

    lineage_schema = StructType(
        [
            StructField("patient_global_id", StringType(), False),
            StructField("field_name", StringType(), False),
            StructField("winning_value", StringType(), True),
            StructField("source_vendor", StringType(), True),
            StructField("source_record_id", StringType(), True),
            StructField("record_key", StringType(), True),
            StructField("rule_applied", StringType(), False),
        ]
    )
    lineage_rows = [
        (
            r.patient_global_id,
            r.field_name,
            str(r.winning_value) if r.winning_value is not None else None,
            r.source_vendor,
            r.source_record_id,
            r.record_key,
            r.rule_applied,
        )
        for r in field_lineage_rows
    ]
    spark.createDataFrame(lineage_rows, lineage_schema).write.mode("overwrite").saveAsTable(
        f"{catalog}.gold.field_lineage"
    )

    alt_ids_schema = StructType(
        [
            StructField("patient_global_id", StringType(), False),
            StructField("source_vendor", StringType(), False),
            StructField("source_record_id", StringType(), False),
        ]
    )
    alt_ids_rows = [
        (a["patient_global_id"], a["source_vendor"], a["source_record_id"]) for a in alternate_ids
    ]
    spark.createDataFrame(alt_ids_rows, alt_ids_schema).write.mode("overwrite").saveAsTable(
        f"{catalog}.gold.member_alternate_identifier"
    )

    membership_schema = StructType(
        [
            StructField("patient_global_id", StringType(), False),
            StructField("source_record_count", IntegerType(), False),
        ]
    )
    membership_rows_tuples = [
        (m["patient_global_id"], m["source_record_count"]) for m in membership_rows
    ]
    spark.createDataFrame(membership_rows_tuples, membership_schema).write.mode(
        "overwrite"
    ).saveAsTable(f"{catalog}.gold.membership")

    review_pairs_df.write.mode("overwrite").saveAsTable(f"{catalog}.gold.review_queue")


def write_fact_tables(spark, catalog: str) -> None:
    """Join-path fact domains (ported from dbt/models/serving/fct_medical_history.sql,
    fct_medical_claims.sql, fct_pharmacy_claims.sql): a straight join through
    gold.member_alternate_identifier, no matching involved. Match-path domains
    (fct_pharmacy_info, fct_lab_results) need matchpath resolution, not yet ported --
    member_360 below documents that gap rather than fabricating the columns."""
    spark.sql(f"""
        CREATE OR REPLACE TABLE {catalog}.gold.fct_medical_history AS
        SELECT m.patient_global_id, h.source_vendor, h.encounter_key, h.encounter_date,
               h.condition_code, h.encounter_type
        FROM {catalog}.silver.medical_history_normalized h
        JOIN {catalog}.gold.member_alternate_identifier m
          ON m.source_vendor = h.source_vendor AND m.source_record_id = h.member_id
    """)

    spark.sql(f"""
        CREATE OR REPLACE TABLE {catalog}.gold.fct_medical_claims AS
        SELECT m.patient_global_id, c.source_vendor, c.claim_key, c.claim_date,
               c.diagnosis_code, c.procedure_code, c.billed_amount, c.paid_amount, c.claim_status
        FROM {catalog}.silver.medical_claims_normalized c
        JOIN {catalog}.gold.member_alternate_identifier m
          ON m.source_vendor = c.source_vendor AND m.source_record_id = c.member_id
    """)

    spark.sql(f"""
        CREATE OR REPLACE TABLE {catalog}.gold.fct_pharmacy_claims AS
        WITH resolved_to_enrollment_id AS (
            SELECT p.source_vendor, p.rx_key, p.fill_date, p.ndc_code, p.days_supply, p.quantity,
                   v.enrollment_member_id
            FROM {catalog}.silver.pharmacy_claims_normalized p
            JOIN {catalog}.silver.vendor_id_map_normalized v
              ON v.source_vendor = p.source_vendor AND v.pbm_member_id = p.pbm_member_id
        )
        SELECT m.patient_global_id, r.source_vendor, r.rx_key, r.fill_date, r.ndc_code,
               r.days_supply, r.quantity
        FROM resolved_to_enrollment_id r
        JOIN {catalog}.gold.member_alternate_identifier m
          ON m.source_vendor = r.source_vendor AND m.source_record_id = r.enrollment_member_id
    """)


def write_member_360(spark, catalog: str) -> None:
    """Ported from dbt/models/serving/member_360.sql, join-path domains only
    (medical_history, medical_claims, pharmacy_claims). pharmacy_info_match_count and
    lab_result_count are hardcoded 0 -- the match-path resolution step
    (scripts/run_matchpath_matching.py's equivalent) that would populate them hasn't been
    ported yet; this is a known, documented gap, not a silent omission."""
    spark.sql(f"""
        CREATE OR REPLACE VIEW {catalog}.gold.member_360 AS
        WITH alternate_ids AS (
            SELECT patient_global_id,
                   collect_set(source_vendor || ':' || source_record_id) AS alternate_identifiers
            FROM {catalog}.gold.member_alternate_identifier
            GROUP BY 1
        ),
        lineage_counts AS (
            SELECT patient_global_id,
                   count(DISTINCT field_name || ':' || record_key) AS field_lineage_rows
            FROM {catalog}.gold.field_lineage
            GROUP BY 1
        ),
        medical_history_summary AS (
            SELECT patient_global_id, count(*) AS encounter_count,
                   max(encounter_date) AS most_recent_encounter_date
            FROM {catalog}.gold.fct_medical_history
            GROUP BY 1
        ),
        medical_claims_summary AS (
            SELECT patient_global_id, count(*) AS medical_claim_count,
                   max(claim_date) AS most_recent_claim_date
            FROM {catalog}.gold.fct_medical_claims
            GROUP BY 1
        ),
        pharmacy_claims_summary AS (
            SELECT patient_global_id, count(*) AS pharmacy_claim_count,
                   max(fill_date) AS most_recent_fill_date,
                   count(CASE WHEN fill_date + CAST(days_supply AS INT) >= current_date()
                         THEN 1 END) AS active_prescription_count
            FROM {catalog}.gold.fct_pharmacy_claims
            GROUP BY 1
        )
        SELECT
            d.patient_global_id, d.first_name, d.last_name, d.dob, d.gender, d.ssn_last4,
            m.source_record_count,
            ai.alternate_identifiers,
            coalesce(lc.field_lineage_rows, 0) AS field_lineage_rows,
            coalesce(mh.encounter_count, 0) AS encounter_count, mh.most_recent_encounter_date,
            coalesce(mc.medical_claim_count, 0) AS medical_claim_count, mc.most_recent_claim_date,
            coalesce(pc.pharmacy_claim_count, 0) AS pharmacy_claim_count, pc.most_recent_fill_date,
            coalesce(pc.active_prescription_count, 0) AS active_prescription_count,
            CAST(NULL AS STRING) AS pharmacy_plan_tier,
            0 AS pharmacy_info_match_count,
            0 AS lab_result_count,
            CAST(NULL AS DATE) AS most_recent_lab_date,
            0 AS abnormal_lab_count
        FROM {catalog}.gold.member_demographics d
        JOIN {catalog}.gold.membership m ON m.patient_global_id = d.patient_global_id
        LEFT JOIN alternate_ids ai ON ai.patient_global_id = d.patient_global_id
        LEFT JOIN lineage_counts lc ON lc.patient_global_id = d.patient_global_id
        LEFT JOIN medical_history_summary mh ON mh.patient_global_id = d.patient_global_id
        LEFT JOIN medical_claims_summary mc ON mc.patient_global_id = d.patient_global_id
        LEFT JOIN pharmacy_claims_summary pc ON pc.patient_global_id = d.patient_global_id
    """)


def write_evaluation_metrics(spark, catalog: str, run_id: str) -> dict:
    """Precision/recall/F1 of the crosswalk's implied pairs (same patient_global_id) against
    mdm.bronze.ground_truth -- the same pair-metric definition as mdm.evaluate._pair_metrics,
    computed directly in SQL since the full predicted-pair set only needs counting, not the
    original's in-memory set logic."""
    metrics = spark.sql(f"""
        WITH true_pairs AS (
            SELECT g1.record_key AS a, g2.record_key AS b
            FROM {catalog}.bronze.ground_truth g1
            JOIN {catalog}.bronze.ground_truth g2
              ON g1.true_identity_id = g2.true_identity_id AND g1.record_key < g2.record_key
        ),
        predicted_pairs AS (
            SELECT c1.record_key AS a, c2.record_key AS b
            FROM {catalog}.gold.crosswalk c1
            JOIN {catalog}.gold.crosswalk c2
              ON c1.patient_global_id = c2.patient_global_id AND c1.record_key < c2.record_key
        ),
        tp AS (
            SELECT count(*) AS n FROM predicted_pairs p JOIN true_pairs t ON p.a = t.a AND p.b = t.b
        ),
        fp AS (
            SELECT count(*) AS n FROM predicted_pairs p
            LEFT JOIN true_pairs t ON p.a = t.a AND p.b = t.b WHERE t.a IS NULL
        ),
        fn AS (
            SELECT count(*) AS n FROM true_pairs t
            LEFT JOIN predicted_pairs p ON p.a = t.a AND p.b = t.b WHERE p.a IS NULL
        )
        SELECT tp.n AS true_positives, fp.n AS false_positives, fn.n AS false_negatives
        FROM tp, fp, fn
    """).collect()[0]

    tp, fp, fn = metrics.true_positives, metrics.false_positives, metrics.false_negatives
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    num_golden_records = spark.table(f"{catalog}.gold.member_demographics").count()

    result = {
        "run_id": run_id,
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "num_golden_records": num_golden_records,
    }

    schema = StructType(
        [
            StructField("run_id", StringType(), False),
            StructField("true_positives", DoubleType(), False),
            StructField("false_positives", DoubleType(), False),
            StructField("false_negatives", DoubleType(), False),
            StructField("precision", DoubleType(), False),
            StructField("recall", DoubleType(), False),
            StructField("f1", DoubleType(), False),
            StructField("num_golden_records", DoubleType(), False),
        ]
    )
    row = (
        run_id,
        float(tp),
        float(fp),
        float(fn),
        precision,
        recall,
        f1,
        float(num_golden_records),
    )
    metrics_df = spark.createDataFrame([row], schema)
    if spark.catalog.tableExists(f"{catalog}.gold.evaluation_metrics"):
        metrics_df.write.mode("append").saveAsTable(f"{catalog}.gold.evaluation_metrics")
    else:
        metrics_df.write.mode("overwrite").saveAsTable(f"{catalog}.gold.evaluation_metrics")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--tier", required=True)
    args = parser.parse_args()
    catalog = args.catalog

    spark = SparkSession.builder.getOrCreate()
    run_id = datetime.now(UTC).isoformat()

    thresholds = load_thresholds(catalog)

    clusters_rows = (
        spark.table(f"{catalog}.matching.clusters").select("members", "flagged").collect()
    )
    patient_df = (
        spark.table(f"{catalog}.silver.patient_normalized")
        .select(
            "record_key",
            "source_vendor",
            "source_record_id",
            "first_name",
            "last_name",
            "dob",
            "gender",
            "ssn",
            "normalized_at",
        )
        .toPandas()
    )

    membership = build_membership(clusters_rows, patient_df["record_key"].tolist())

    latest_decisions_df = load_latest_steward_decisions(spark, catalog)
    latest_decisions = latest_decisions_df.collect()
    merge_pairs = [
        (r.record_key_a, r.record_key_b) for r in latest_decisions if r.decision == "merge"
    ]
    membership = apply_steward_merges(membership, merge_pairs)

    existing = load_existing_crosswalk(spark, catalog)
    next_sequence = next_crosswalk_sequence(existing)
    new_crosswalk, identity_events = resolve_crosswalk(
        existing, membership, run_id=run_id, next_sequence=next_sequence
    )

    records_by_key = patient_df.set_index("record_key").to_dict(orient="index")
    for key, record in records_by_key.items():
        record["record_key"] = key
    sanitize_nan(records_by_key)

    golden_records, field_lineage_rows, alternate_ids, membership_rows = build_serving_tables(
        new_crosswalk, records_by_key, thresholds
    )

    # Status carries the steward's decision forward, defaulting to 'pending' for pairs no
    # one has looked at yet. Not a plain overwrite-to-'pending' every run: review_queue is
    # recomputed from scored_pairs each run (scores can shift a pair in or out of the gray
    # zone), but a steward's past call on a pair that's still in the gray zone must survive
    # that recompute, or the steward workbench would reset itself on every pipeline run.
    latest_decisions_df.createOrReplaceTempView("latest_steward_decisions")
    review_pairs_df = spark.sql(f"""
        SELECT q.record_key_a, q.record_key_b, q.score,
               coalesce(d.decision, 'pending') AS status
        FROM {catalog}.matching.review_queue q
        LEFT JOIN latest_steward_decisions d
          ON d.record_key_a = q.record_key_a AND d.record_key_b = q.record_key_b
    """)

    write_gold_tables(
        spark,
        catalog,
        new_crosswalk,
        identity_events,
        golden_records,
        field_lineage_rows,
        alternate_ids,
        membership_rows,
        review_pairs_df,
    )
    write_fact_tables(spark, catalog)
    write_member_360(spark, catalog)
    metrics = write_evaluation_metrics(spark, catalog, run_id)

    print(f"run_id={run_id}")
    print(f"num_records={len(records_by_key)}")
    print(f"num_golden_records={metrics['num_golden_records']}")
    print(f"num_identity_events={len(identity_events)}")
    print(
        f"precision={metrics['precision']:.4f} recall={metrics['recall']:.4f} "
        f"f1={metrics['f1']:.4f}"
    )


if __name__ == "__main__":
    main()
