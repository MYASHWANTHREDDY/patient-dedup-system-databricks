#!/usr/bin/env bash
# Lands a generated data tier into the bronze landing volume, for the Lakeflow pipeline's
# Auto Loader to pick up. Reuses scripts/generate.py unchanged -- same seed, same tier,
# identical output every time (PROJECT_CONSTITUTION.md P6/P7).
#
# Usage: scripts/land_to_databricks.sh <tier> [databricks-cli-profile]
# Example: scripts/land_to_databricks.sh dev my-free-edition

set -euo pipefail

TIER="${1:?Usage: $0 <tier> [profile]}"
PROFILE="${2:-}"
CATALOG="${MDM_CATALOG:-mdm}"
PROFILE_ARGS=()
if [ -n "$PROFILE" ]; then
  PROFILE_ARGS=(--profile "$PROFILE")
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA_DIR="$REPO_ROOT/data/$TIER"
LANDING="dbfs:/Volumes/$CATALOG/bronze/landing"
PYTHON="$REPO_ROOT/.venv/bin/python"
[ -x "$PYTHON" ] || PYTHON="python3"

"$PYTHON" "$REPO_ROOT/scripts/generate.py" --tier "$TIER" --seed 42

echo "Uploading $DATA_DIR/raw -> $LANDING/$TIER/raw"
databricks fs cp -r "$DATA_DIR/raw" "$LANDING/$TIER/raw" --overwrite "${PROFILE_ARGS[@]}"

echo "Uploading $DATA_DIR/ground_truth -> $LANDING/$TIER/ground_truth"
databricks fs cp -r "$DATA_DIR/ground_truth" "$LANDING/$TIER/ground_truth" --overwrite "${PROFILE_ARGS[@]}"

if [ -d "$DATA_DIR/matchpath_ground_truth" ]; then
  echo "Uploading $DATA_DIR/matchpath_ground_truth -> $LANDING/$TIER/matchpath_ground_truth"
  databricks fs cp -r "$DATA_DIR/matchpath_ground_truth" "$LANDING/$TIER/matchpath_ground_truth" \
    --overwrite "${PROFILE_ARGS[@]}"
fi

echo "Uploading config/reference -> $LANDING/reference"
databricks fs cp -r "$REPO_ROOT/config/reference" "$LANDING/reference" --overwrite "${PROFILE_ARGS[@]}"

echo "Done. Trigger the pipeline with: scripts/run_pipeline.sh $PROFILE"
