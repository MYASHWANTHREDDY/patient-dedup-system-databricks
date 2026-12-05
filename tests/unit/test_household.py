from datetime import date

from mdm.household import build_households, normalize_address


def row(member, last, addr, on=None):
    return {"member_id": member, "last_name": last, "address": addr, "observed_on": on}


def test_normalize_address_collapses_case_punctuation_and_suffixes():
    assert normalize_address("12 Oak Street, Apt. 4") == "12 OAK ST APT 4"
    assert normalize_address("12  OAK ST APT 4") == "12 OAK ST APT 4"


def test_blank_addresses_are_ignored():
    assert normalize_address(None) is None
    assert normalize_address("   ") is None


def test_same_address_same_last_name_is_family():
    got = build_households(
        [row("M1", "Diaz", "12 Oak Street"), row("M2", "DIAZ", "12 OAK ST.")]
    )
    assert {g.member_id for g in got} == {"M1", "M2"}
    assert {g.relationship for g in got} == {"family"}
    assert len({g.household_id for g in got}) == 1


def test_same_address_different_last_name_is_cohabitant():
    got = build_households([row("M1", "Diaz", "1 A St"), row("M2", "Kim", "1 A St")])
    assert {g.relationship for g in got} == {"cohabitant"}


def test_single_member_addresses_are_not_households():
    assert build_households([row("M1", "Diaz", "1 A St"), row("M2", "Kim", "2 B St")]) == []


def test_dates_span_first_to_last_seen():
    got = build_households(
        [
            row("M1", "Diaz", "1 A St", date(2024, 3, 1)),
            row("M1", "Diaz", "1 A St", date(2025, 6, 1)),
            row("M2", "Diaz", "1 A St", date(2025, 1, 1)),
        ]
    )
    m1 = next(g for g in got if g.member_id == "M1")
    assert (m1.first_seen, m1.last_seen) == (date(2024, 3, 1), date(2025, 6, 1))


def test_a_member_who_moved_appears_in_two_households():
    got = build_households(
        [
            row("M1", "Diaz", "1 A St", date(2023, 1, 1)),
            row("M2", "Diaz", "1 A St", date(2023, 1, 1)),
            row("M1", "Diaz", "9 Z Ave", date(2025, 1, 1)),
            row("M3", "Diaz", "9 Z Ave", date(2025, 1, 1)),
        ]
    )
    assert len({g.household_id for g in got if g.member_id == "M1"}) == 2
