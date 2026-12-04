.PHONY: install install-dev lint format test \
        deploy land-data land-code run-pipeline run-matching steward-decide clean

PROFILE ?=
TIER ?= dev
SEED ?= 42

install:
	pip install -r requirements.txt

install-dev:
	pip install -r requirements-dev.txt

lint:
	ruff check .

format:
	ruff format .

# Pure-Python unit tests (comparators/scoring/clustering/crosswalk/survivorship) -- no
# Databricks connection needed.
test:
	pytest

# Deploy/update every bundle resource (catalog setup, Lakeflow pipeline, job) to the
# workspace named by PROFILE (databricks auth profiles).
deploy:
	databricks bundle deploy --profile $(PROFILE)

# Generate TIER's synthetic data and land it into the bronze landing volume.
land-data:
	scripts/land_to_databricks.sh $(TIER) $(PROFILE)

# Build the mdm wheel and land it + config/*.yml into the bronze landing volume -- re-run
# whenever src/mdm/ or config/{fs_params,nicknames,matching}.yml change.
land-code:
	scripts/land_code_to_databricks.sh $(PROFILE)

# Run the Lakeflow pipeline alone (bronze -> silver -> matching), always full-refresh --
# see the comment at the top of pipelines/mdm_conformance/matching_clusters.py for why.
run-pipeline:
	scripts/run_pipeline.sh $(PROFILE)

# Run the full chain: pipeline, then the gold-layer crosswalk/survivorship job.
run-matching:
	databricks bundle run mdm_matching --profile $(PROFILE)

# Log a steward decision on a gray-zone pair. Required: RECORD_KEY_A, RECORD_KEY_B,
# DECISION (merge|split|defer), DECIDED_BY, REASON.
steward-decide:
	.venv/bin/python scripts/steward_decide.py --catalog mdm \
		--record-key-a "$(RECORD_KEY_A)" --record-key-b "$(RECORD_KEY_B)" \
		--decision "$(DECISION)" --decided-by "$(DECIDED_BY)" --reason "$(REASON)" \
		--profile $(PROFILE)

clean:
	rm -rf build dist src/mdm.egg-info .pytest_cache .ruff_cache
	find . -type d -name __pycache__ -not -path './.venv/*' -exec rm -rf {} +
