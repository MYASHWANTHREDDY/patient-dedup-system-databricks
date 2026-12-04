# Stage 3, part 2: Fellegi-Sunter scoring. Runs the project's actual comparator/scoring
# code (mdm.comparators, mdm.scoring, mdm.backends.spark) unchanged, via mapInPandas --
# not a SQL reimplementation. The mdm wheel and the two YAML config files it needs are
# landed to the bronze volume by scripts/land_code_to_databricks.sh and declared as a
# pipeline dependency in resources/mdm_conformance.pipeline.yml.
#
# No threshold decision here on purpose: this MV is score-only (record_key_a, record_key_b,
# score), with no dependency on config/matching.yml's upper/lower cutoffs, so it can be
# computed once to derive those cutoffs from the real score distribution (see
# scripts/derive_thresholds.py) before matching_triage.sql, which reads this table, exists.

import yaml
from pyspark import pipelines as dp

catalog = spark.conf.get("mdm.catalog")
_config_dir = f"/Volumes/{catalog}/bronze/landing/config"

with open(f"{_config_dir}/fs_params.yml") as f:
    _fs_params = yaml.safe_load(f)
with open(f"{_config_dir}/nicknames.yml") as f:
    _nickname_table = yaml.safe_load(f) or {}


@dp.materialized_view(
    name=f"{catalog}.matching.scored_pairs",
    comment=(
        "Fellegi-Sunter score per deduplicated candidate pair -- log2(m/u) summed across "
        "first_name/last_name/dob/ssn/gender, weights from config/fs_params.yml (estimated "
        "from labeled data, never hand-tuned). No triage decision here; see "
        "matching_triage.sql."
    ),
)
def scored_pairs():
    from mdm.backends.spark import score_candidate_pairs

    candidate_pairs = (
        spark.read.table(f"{catalog}.matching.candidate_pairs")
        .select("record_key_a", "record_key_b")
        .distinct()
    )
    patient_normalized = spark.read.table(f"{catalog}.silver.patient_normalized").select(
        "record_key", "first_name", "last_name", "dob", "ssn", "gender"
    )
    return score_candidate_pairs(candidate_pairs, patient_normalized, _fs_params, _nickname_table)
