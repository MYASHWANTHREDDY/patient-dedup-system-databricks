"""Conservative auto-arbitration of gray-zone pairs.

A pair lands in the review band because its score is ambiguous, but some of those pairs
are not ambiguous to a person: the score sits just under the upper threshold and every
strong identifier agrees, or just over the lower threshold and the strong identifiers
clearly disagree. These rules settle only those cases and leave everything else for a
steward, so the human queue shrinks without a rule ever deciding a genuinely hard pair.

Rules are deliberately narrow and versioned. Decisions made here are logged with
decided_by = AUTO_DECIDER so they are never mistaken for human labels (the threshold
re-tuning excludes them) and are easy to audit or reverse.
"""

from __future__ import annotations

from dataclasses import dataclass

RULESET_VERSION = "v1"
AUTO_DECIDER = f"auto-arbitration:{RULESET_VERSION}"

MERGE = "merge"
SPLIT = "split"

# How close to a threshold a score must be before a rule may fire. Expressed as a fraction
# of the review band's width so it scales with whatever thresholds are deployed.
DEFAULT_EDGE_FRACTION = 0.25


@dataclass(frozen=True)
class Arbitration:
    decision: str
    rule: str
    reason: str


def _norm(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip().upper()
    return text or None


def _year(dob) -> int | None:
    text = _norm(dob)
    return int(text[:4]) if text and text[:4].isdigit() else None


def arbitrate(
    a: dict,
    b: dict,
    score: float,
    *,
    upper: float,
    lower: float,
    edge_fraction: float = DEFAULT_EDGE_FRACTION,
) -> Arbitration | None:
    """Return a decision for a clear-cut gray-zone pair, or None to leave it for a steward.

    `a` and `b` carry first_name, last_name, dob, gender, ssn_last4.
    """
    if not lower <= score < upper:
        return None
    edge = (upper - lower) * edge_fraction

    last_a, last_b = _norm(a.get("last_name")), _norm(b.get("last_name"))
    first_a, first_b = _norm(a.get("first_name")), _norm(b.get("first_name"))
    dob_a, dob_b = _norm(a.get("dob")), _norm(b.get("dob"))
    ssn_a, ssn_b = _norm(a.get("ssn_last4")), _norm(b.get("ssn_last4"))
    sex_a, sex_b = _norm(a.get("gender")), _norm(b.get("gender"))

    # Near the top of the band: an exact match on last name, DOB and SSN last 4, with
    # nothing contradicting it, is the same person with a variant first name or address.
    if score >= upper - edge:
        agree = (
            last_a and last_a == last_b
            and dob_a and dob_a == dob_b
            and ssn_a and ssn_a == ssn_b
        )
        contradicted = sex_a and sex_b and sex_a != sex_b
        if agree and not contradicted:
            return Arbitration(
                MERGE,
                "exact_last_dob_ssn4",
                "Last name, DOB and SSN last 4 all match and gender does not conflict.",
            )

    # Near the bottom of the band: both SSN last-4 values present and different, and the
    # birth years are far apart, is two different people who happen to share a name.
    if score <= lower + edge:
        ssn_conflict = ssn_a and ssn_b and ssn_a != ssn_b
        year_a, year_b = _year(a.get("dob")), _year(b.get("dob"))
        far_apart = year_a is not None and year_b is not None and abs(year_a - year_b) >= 5
        if ssn_conflict and far_apart and not (first_a and first_a == first_b and dob_a == dob_b):
            return Arbitration(
                SPLIT,
                "ssn4_conflict_dob_years_far",
                "SSN last 4 differ and birth years are at least 5 years apart.",
            )
    return None
