"""Input quality gates that run after conformance and before identity resolution.

`mdm.quality` holds Tier 2 statistical checks that only warn. These gates are the harder
boundary that sits in front of the gold layer: a warning is logged and the run continues,
a failure stops the job before any gold table is rewritten, so a bad feed can't silently
overwrite a good crosswalk.

The gates are pure functions over numbers a SQL aggregate already produced, so they are
unit-testable without a Spark session (see jobs/quality_gate.py for the SQL plumbing).
"""

from __future__ import annotations

from mdm.quality import PASS, WARN, ValidationResult

FAIL = "fail"

DEFAULT_MAX_NULL_RATE = {
    "first_name": 0.01,
    "last_name": 0.01,
    "dob": 0.01,
    "gender": 0.05,
    "ssn": 0.40,
}
DEFAULT_MAX_QUARANTINE_RATE = 0.05
DEFAULT_MAX_QUARANTINE_RATE_HARD = 0.25
DEFAULT_ALLOWED_GENDERS = frozenset({"M", "F", "U"})
DEFAULT_MIN_DOB_YEAR = 1900


def check_null_rate(
    column: str, null_count: int, total: int, *, max_rate: float
) -> ValidationResult:
    rate = null_count / total if total else 0.0
    status = PASS if rate <= max_rate else WARN
    return ValidationResult(
        f"null_rate:{column}", status, rate, f"{column} null rate {rate:.4f} (max {max_rate})"
    )


def check_duplicate_source_ids(duplicate_keys: int) -> ValidationResult:
    """The same (vendor, source record id) twice means the landing step replayed a file.
    Two rows with one key would make every downstream join fan out, so this is a hard stop."""
    status = PASS if duplicate_keys == 0 else FAIL
    return ValidationResult(
        "duplicate_source_ids",
        status,
        duplicate_keys,
        f"{duplicate_keys} (source_vendor, source_record_id) keys appear more than once",
    )


def check_quarantine_rate(
    quarantined: int,
    total_landed: int,
    *,
    warn_rate: float = DEFAULT_MAX_QUARANTINE_RATE,
    fail_rate: float = DEFAULT_MAX_QUARANTINE_RATE_HARD,
) -> ValidationResult:
    """A handful of quarantined rows is normal. A large share means the feed itself
    changed shape (a renamed column, a shifted date format), so stop rather than resolve
    identities from whatever fraction survived."""
    rate = quarantined / total_landed if total_landed else 0.0
    if rate > fail_rate:
        status = FAIL
    elif rate > warn_rate:
        status = WARN
    else:
        status = PASS
    return ValidationResult(
        "quarantine_rate",
        status,
        rate,
        f"{quarantined}/{total_landed} records quarantined ({rate:.4f}); "
        f"warn above {warn_rate}, fail above {fail_rate}",
    )


def check_dob_range(out_of_range: int, total: int, *, max_rate: float = 0.01) -> ValidationResult:
    rate = out_of_range / total if total else 0.0
    status = PASS if rate <= max_rate else WARN
    return ValidationResult(
        "dob_range",
        status,
        out_of_range,
        f"{out_of_range} records with dob before {DEFAULT_MIN_DOB_YEAR} or in the future "
        f"({rate:.4f}, max {max_rate})",
    )


def check_gender_domain(unexpected_values: list[str]) -> ValidationResult:
    status = PASS if not unexpected_values else WARN
    shown = ", ".join(sorted(unexpected_values)[:5])
    return ValidationResult(
        "gender_domain",
        status,
        len(unexpected_values),
        "all gender values in the allowed set"
        if not unexpected_values
        else f"unexpected gender values: {shown}",
    )


def check_non_empty(total: int) -> ValidationResult:
    status = PASS if total > 0 else FAIL
    return ValidationResult("non_empty", status, total, f"{total} conformed records")


def run_gates(
    *,
    total_conformed: int,
    total_quarantined: int,
    null_counts: dict[str, int],
    duplicate_keys: int,
    dob_out_of_range: int,
    gender_values: list[str],
    max_null_rate: dict[str, float] | None = None,
    allowed_genders: frozenset[str] = DEFAULT_ALLOWED_GENDERS,
) -> list[ValidationResult]:
    limits = {**DEFAULT_MAX_NULL_RATE, **(max_null_rate or {})}
    results = [
        check_non_empty(total_conformed),
        check_duplicate_source_ids(duplicate_keys),
        check_quarantine_rate(total_quarantined, total_conformed + total_quarantined),
        check_dob_range(dob_out_of_range, total_conformed),
        check_gender_domain(
            [g for g in gender_values if g is not None and g not in allowed_genders]
        ),
    ]
    for column, limit in limits.items():
        results.append(
            check_null_rate(column, null_counts.get(column, 0), total_conformed, max_rate=limit)
        )
    return results


def failed(results: list[ValidationResult]) -> list[ValidationResult]:
    return [r for r in results if r.status == FAIL]
