"""Household derivation: members who share an address, with the dates they were seen there.

Built as pure functions over (member_id, last_name, address, observed_on) rows so the logic
is testable on its own. Two members at the same normalized address form one household; the
relationship label is `family` when they share a last name and `cohabitant` otherwise.
Each membership carries first_seen / last_seen so a household is a dated relationship
rather than a permanent one, and a member who moved appears in two households with
non-overlapping dates.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

_ABBREVIATIONS = {
    "STREET": "ST", "AVENUE": "AVE", "ROAD": "RD", "DRIVE": "DR", "LANE": "LN",
    "BOULEVARD": "BLVD", "COURT": "CT", "APARTMENT": "APT", "SUITE": "STE",
    "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W",
}  # fmt: skip


def normalize_address(address: str | None) -> str | None:
    """Uppercase, strip punctuation, collapse whitespace, abbreviate common suffixes."""
    if not address or not address.strip():
        return None
    text = re.sub(r"[^A-Z0-9 ]", " ", address.upper())
    words = [_ABBREVIATIONS.get(w, w) for w in text.split()]
    return " ".join(words) or None


def household_id(normalized_address: str) -> str:
    return hashlib.sha1(normalized_address.encode()).hexdigest()[:12]


@dataclass(frozen=True)
class HouseholdMember:
    household_id: str
    member_id: str
    relationship: str  # 'family' | 'cohabitant'
    first_seen: date | None
    last_seen: date | None


def build_households(rows: list[dict]) -> list[HouseholdMember]:
    """rows: dicts with member_id, last_name, address, observed_on (date or None).

    Households of one member are dropped: a household needs at least two people.
    """
    seen: dict[tuple[str, str], dict] = {}
    for row in rows:
        addr = normalize_address(row.get("address"))
        member = row.get("member_id")
        if not addr or not member:
            continue
        entry = seen.setdefault(
            (addr, member),
            {"last_name": (row.get("last_name") or "").strip().upper(), "dates": []},
        )
        if row.get("observed_on"):
            entry["dates"].append(row["observed_on"])

    by_address: dict[str, list[str]] = defaultdict(list)
    for addr, member in seen:
        by_address[addr].append(member)

    out: list[HouseholdMember] = []
    for addr, members in by_address.items():
        if len(members) < 2:
            continue
        hid = household_id(addr)
        names = [seen[(addr, m)]["last_name"] for m in members]
        for member in sorted(members):
            entry = seen[(addr, member)]
            shares_name = bool(entry["last_name"]) and names.count(entry["last_name"]) > 1
            dates = entry["dates"]
            out.append(
                HouseholdMember(
                    household_id=hid,
                    member_id=member,
                    relationship="family" if shares_name else "cohabitant",
                    first_seen=min(dates) if dates else None,
                    last_seen=max(dates) if dates else None,
                )
            )
    return out
