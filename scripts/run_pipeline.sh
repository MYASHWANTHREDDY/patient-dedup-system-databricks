#!/usr/bin/env bash
# Runs the mdm_conformance Lakeflow pipeline with a full graph reset and recompute.
#
# Always --full-refresh-all, never a plain `databricks bundle run`: see the comment at the
# top of pipelines/mdm_conformance/matching_clusters.py. Lakeflow's incremental-maintenance
# engine (Enzyme) was found to produce a genuinely incorrect connected-components result
# for matching.clusters on a normal incremental run -- a real 5-node cluster came back
# split into a 4-node cluster plus a mislabeled 1-node orphan. A full refresh recomputes
# every table from its sources instead of attempting to patch the previous result, which
# fixed it. At this project's dev-tier scale (~50K records) a full refresh completes in
# well under a minute, so there's no real cost to always doing it.
#
# Usage: scripts/run_pipeline.sh [databricks-cli-profile]

set -euo pipefail

PROFILE="${1:-}"
PROFILE_ARGS=()
if [ -n "$PROFILE" ]; then
  PROFILE_ARGS=(--profile "$PROFILE")
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
databricks bundle run mdm_conformance --full-refresh-all "${PROFILE_ARGS[@]}"
