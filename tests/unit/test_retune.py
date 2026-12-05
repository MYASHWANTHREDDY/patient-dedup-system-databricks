import pandas as pd
import pytest

from mdm.retune import impact, set_threshold_defaults

SCORES = pd.Series([25.0, 22.0, 15.0, 12.0, 5.0, 3.0])
MERGE = pd.Series([True, False, True, False, True, False])


def test_impact_counts_each_band():
    i = impact(SCORES, MERGE, upper=20.0, lower=10.0)
    assert (i.auto_match, i.review, i.non_match) == (2, 2, 2)
    assert i.false_merges == 1  # the 22.0 pair was a split
    assert i.missed_matches == 1  # the 5.0 pair was a merge
    assert i.review_rate == pytest.approx(2 / 6)
    assert i.auto_precision == 0.5


def test_wider_review_band_catches_the_miss():
    i = impact(SCORES, MERGE, upper=23.0, lower=4.0)
    assert i.false_merges == 0
    assert i.missed_matches == 0
    assert i.review == 4


def test_auto_precision_is_none_when_nothing_auto_matches():
    i = impact(SCORES, MERGE, upper=99.0, lower=1.0)
    assert i.auto_precision is None


def test_empty_sample_is_safe():
    i = impact(pd.Series([], dtype=float), pd.Series([], dtype=bool), upper=2.0, lower=1.0)
    assert i.review_rate == 0.0


BUNDLE = """variables:
  threshold_upper:
    description: >
      Some long text with default: "9.9" inside a comment-ish sentence.
    default: "20.7812"
  threshold_lower:
    description: >
      Other text.
    default: "11.0768"
  warehouse_id:
    default: "abc"
"""


def test_set_threshold_defaults_only_touches_the_two_variables():
    out = set_threshold_defaults(BUNDLE, 19.5, 10.25)
    assert 'default: "19.5"' in out
    assert 'default: "10.25"' in out
    assert 'default: "abc"' in out
    assert 'default: "9.9"' in out  # prose inside the description is untouched
    assert "20.7812" not in out and "11.0768" not in out


def test_set_threshold_defaults_fails_loudly_when_variable_missing():
    with pytest.raises(ValueError):
        set_threshold_defaults("variables:\n  other:\n    default: \"1\"\n", 1.0, 0.5)
