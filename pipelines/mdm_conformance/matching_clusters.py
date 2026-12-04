# Stage 3, part 4: connected components on auto-match edges, with the size/density guard
# against the transitive-closure problem (PROJECT_CONSTITUTION.md #13.1-13.2): A~B and
# B~C doesn't imply A~C. Runs mdm.backends.spark.build_clusters unchanged -- iterative
# min-label propagation, not mdm.clustering's union-find (that's driver-only, doesn't
# parallelize). At dev-tier scale (tens of thousands of edges) no checkpoint_dir is needed;
# the scale tier would need one (see mdm.backends.spark.connected_components's docstring).
#
# IMPORTANT, found empirically: this pipeline must always be run with --full-refresh-all
# (scripts/run_pipeline.sh does this). A normal incremental `databricks bundle run` let
# Lakeflow's Enzyme incremental-maintenance engine attempt to incrementally update this MV
# instead of fully recomputing it, and produced a genuinely wrong result -- a 5-node
# component (verified correct via an isolated local PySpark reproduction of
# build_clusters(), same algorithm, same input, no Lakeflow involved) came back split into
# a 4-node component plus a 1-node "component" whose own label pointed at a record absent
# from its member list. A full-refresh run on the same data produced the correct single
# 5-node, confidence-0.5, flagged=true cluster. The iterative fixed-point algorithm here
# isn't truly incrementally maintainable (a single changed edge can cascade through the
# whole graph), and Lakeflow's incrementalization apparently doesn't detect that for a
# Python dataset built from raw join/union/groupBy calls rather than a single declarative
# query -- this is a Lakeflow-side gap, not a bug in the reused mdm.backends.spark code.

from pyspark import pipelines as dp

catalog = spark.conf.get("mdm.catalog")


@dp.materialized_view(
    name=f"{catalog}.matching.clusters",
    comment=(
        "One row per connected component of auto-match edges. A cluster larger than "
        "max_cluster_size or below min_cluster_density is flagged -- never silently "
        "merged (P13: when uncertain, do not merge)."
    ),
)
def clusters():
    from mdm.backends.spark import build_clusters

    auto_match_edges = (
        spark.read.table(f"{catalog}.matching.triage_decisions")
        .where("decision = 'auto_match'")
        .select("record_key_a", "record_key_b")
    )
    return build_clusters(
        auto_match_edges,
        max_cluster_size=6,
        min_cluster_density=0.6,
    )
