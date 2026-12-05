"""Impact preview for a proposed threshold change, plus the helper that applies an
approved one to databricks.yml.

A recommendation is only useful if a steward can see what it would change. `impact` runs
a threshold pair over the steward-labeled pairs (human-confirmed merge/split, never the
generator's ground truth) and reports where each labeled pair would land, so the current
and recommended pairs can be compared side by side before anyone edits the bundle.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

import pandas as pd

from mdm.triage import AUTO_MATCH, NON_MATCH, REVIEW, decide


@dataclass(frozen=True)
class ThresholdImpact:
    upper: float
    lower: float
    labeled_pairs: int
    auto_match: int
    review: int
    non_match: int
    false_merges: int  # steward said split, thresholds would auto-match
    missed_matches: int  # steward said merge, thresholds would call non-match

    @property
    def review_rate(self) -> float:
        return self.review / self.labeled_pairs if self.labeled_pairs else 0.0

    @property
    def auto_precision(self) -> float | None:
        return 1 - self.false_merges / self.auto_match if self.auto_match else None

    def as_dict(self) -> dict:
        out = asdict(self)
        out["review_rate"] = self.review_rate
        out["auto_precision"] = self.auto_precision
        return out


def impact(
    scores: pd.Series, is_merge: pd.Series, *, upper: float, lower: float
) -> ThresholdImpact:
    counts = {AUTO_MATCH: 0, REVIEW: 0, NON_MATCH: 0}
    false_merges = missed_matches = 0
    for score, merge in zip(scores, is_merge, strict=True):
        outcome = decide(float(score), upper=upper, lower=lower)
        counts[outcome] += 1
        if outcome == AUTO_MATCH and not merge:
            false_merges += 1
        if outcome == NON_MATCH and merge:
            missed_matches += 1
    return ThresholdImpact(
        upper=upper,
        lower=lower,
        labeled_pairs=len(scores),
        auto_match=counts[AUTO_MATCH],
        review=counts[REVIEW],
        non_match=counts[NON_MATCH],
        false_merges=false_merges,
        missed_matches=missed_matches,
    )


def set_threshold_defaults(yaml_text: str, upper: float, lower: float) -> str:
    """Rewrite the `default:` of the threshold_upper / threshold_lower bundle variables,
    leaving every comment and the rest of the file untouched (a YAML round-trip would
    reflow the long explanatory descriptions)."""
    out = yaml_text
    for name, value in (("threshold_upper", upper), ("threshold_lower", lower)):
        pattern = re.compile(
            rf"(^  {name}:\n(?:    .*\n|\n)*?    default: )\"[^\"]*\"", re.MULTILINE
        )
        if not pattern.search(out):
            raise ValueError(f"could not find default for {name}")
        out = pattern.sub(lambda m, v=value: f'{m.group(1)}"{v}"', out, count=1)
    return out
