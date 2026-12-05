from mdm.quality import PASS, WARN
from mdm.quality_gates import (
    FAIL,
    check_duplicate_source_ids,
    check_gender_domain,
    check_non_empty,
    check_null_rate,
    check_quarantine_rate,
    failed,
    run_gates,
)


def test_null_rate_within_limit_passes():
    assert check_null_rate("dob", 1, 1000, max_rate=0.01).status == PASS


def test_null_rate_above_limit_warns():
    result = check_null_rate("dob", 50, 1000, max_rate=0.01)
    assert result.status == WARN
    assert result.value == 0.05


def test_null_rate_empty_table_is_safe():
    assert check_null_rate("dob", 0, 0, max_rate=0.01).value == 0.0


def test_duplicate_keys_is_a_hard_failure():
    assert check_duplicate_source_ids(0).status == PASS
    assert check_duplicate_source_ids(3).status == FAIL


def test_quarantine_rate_has_warn_and_fail_bands():
    assert check_quarantine_rate(10, 1000).status == PASS
    assert check_quarantine_rate(100, 1000).status == WARN
    assert check_quarantine_rate(300, 1000).status == FAIL


def test_empty_conformance_output_fails():
    assert check_non_empty(0).status == FAIL
    assert check_non_empty(5).status == PASS


def test_gender_domain_lists_unexpected_values():
    assert check_gender_domain([]).status == PASS
    result = check_gender_domain(["X", "Z"])
    assert result.status == WARN
    assert "X" in result.message


def _clean(**overrides):
    kwargs = dict(
        total_conformed=1000,
        total_quarantined=0,
        null_counts={"ssn": 100},
        duplicate_keys=0,
        dob_out_of_range=0,
        gender_values=["M", "F", None],
    )
    kwargs.update(overrides)
    return run_gates(**kwargs)


def test_clean_run_has_no_failures_or_warnings():
    results = _clean()
    assert not failed(results)
    assert all(r.status == PASS for r in results)


def test_duplicate_keys_stop_the_run():
    assert [r.check_name for r in failed(_clean(duplicate_keys=2))] == ["duplicate_source_ids"]


def test_high_ssn_null_rate_only_warns():
    results = _clean(null_counts={"ssn": 900})
    assert not failed(results)
    assert any(r.check_name == "null_rate:ssn" and r.status == WARN for r in results)
