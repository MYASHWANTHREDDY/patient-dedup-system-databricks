from mdm.arbitration import AUTO_DECIDER, MERGE, SPLIT, arbitrate

UP, LOW = 20.0, 10.0  # band width 10, edge 2.5 -> merge zone >= 17.5, split zone <= 12.5

BASE = {"first_name": "VIRGINIA", "last_name": "DIAZ", "dob": "1954-10-06",
        "gender": "F", "ssn_last4": "6540"}


def other(**changes):
    return {**BASE, **changes}


def test_merge_near_upper_when_strong_identifiers_agree():
    got = arbitrate(BASE, other(first_name="VRGINIA"), 18.0, upper=UP, lower=LOW)
    assert got is not None and got.decision == MERGE


def test_no_merge_in_the_middle_of_the_band():
    assert arbitrate(BASE, other(first_name="VRGINIA"), 15.0, upper=UP, lower=LOW) is None


def test_no_merge_when_ssn_missing():
    assert arbitrate(BASE, other(ssn_last4=None), 18.0, upper=UP, lower=LOW) is None


def test_no_merge_when_gender_conflicts():
    assert arbitrate(BASE, other(gender="M"), 18.0, upper=UP, lower=LOW) is None


def test_the_motivating_real_pair_goes_to_a_human():
    # VRGINIA / swapped DOB digits / missing SSN: exactly the case a steward should see.
    b = other(first_name="VRGINIA", dob="1954-06-10", ssn_last4=None)
    assert arbitrate(BASE, b, 16.2, upper=UP, lower=LOW) is None


def test_split_near_lower_when_ssn_conflicts_and_births_far_apart():
    b = other(ssn_last4="1111", dob="1980-01-01")
    got = arbitrate(BASE, b, 11.0, upper=UP, lower=LOW)
    assert got is not None and got.decision == SPLIT


def test_no_split_when_only_ssn_differs():
    b = other(ssn_last4="1111")
    assert arbitrate(BASE, b, 11.0, upper=UP, lower=LOW) is None


def test_outside_the_review_band_is_never_arbitrated():
    assert arbitrate(BASE, other(first_name="VRGINIA"), 25.0, upper=UP, lower=LOW) is None
    assert arbitrate(BASE, other(ssn_last4="1", dob="1980-01-01"), 5.0, upper=UP, lower=LOW) is None


def test_decider_label_is_distinguishable_from_a_human():
    assert AUTO_DECIDER.startswith("auto-arbitration:")
