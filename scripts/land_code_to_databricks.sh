#!/usr/bin/env bash
# Lands the mdm package (as a wheel) and the matching-stage config files into the bronze
# landing volume, so Lakeflow pipeline Python datasets can `import mdm.backends.spark` and
# load fs_params.yml/nicknames.yml unchanged -- the actual Fellegi-Sunter comparator/scoring
# code, not a SQL reimplementation (see pipelines/mdm_conformance/matching_scoring.py).
# Re-run this whenever src/mdm/ or config/{fs_params,nicknames,matching}.yml change; it's
# independent of scripts/land_to_databricks.sh, which only re-lands generated data.
#
# Usage: scripts/land_code_to_databricks.sh [databricks-cli-profile]

set -euo pipefail

PROFILE="${1:-}"
CATALOG="${MDM_CATALOG:-mdm}"
PROFILE_ARGS=()
if [ -n "$PROFILE" ]; then
  PROFILE_ARGS=(--profile "$PROFILE")
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LANDING="dbfs:/Volumes/$CATALOG/bronze/landing"
PYTHON="$REPO_ROOT/.venv/bin/python"
[ -x "$PYTHON" ] || PYTHON="python3"

rm -rf "$REPO_ROOT/dist" "$REPO_ROOT/build" "$REPO_ROOT/src/mdm.egg-info"
"$PYTHON" -m pip wheel "$REPO_ROOT" --no-deps -w "$REPO_ROOT/dist" --quiet

echo "Uploading dist/*.whl -> $LANDING/dist"
databricks fs cp -r "$REPO_ROOT/dist" "$LANDING/dist" --overwrite "${PROFILE_ARGS[@]}"

echo "Uploading config/{fs_params,nicknames,matching}.yml -> $LANDING/config"
databricks fs mkdir "$LANDING/config" "${PROFILE_ARGS[@]}" 2>/dev/null || true
for f in fs_params.yml nicknames.yml matching.yml; do
  databricks fs cp "$REPO_ROOT/config/$f" "$LANDING/config/$f" --overwrite "${PROFILE_ARGS[@]}"
done

echo "Done. Redeploy and re-run the pipeline to pick up changes: databricks bundle deploy ${PROFILE_ARGS[*]} && scripts/run_pipeline.sh $PROFILE"
