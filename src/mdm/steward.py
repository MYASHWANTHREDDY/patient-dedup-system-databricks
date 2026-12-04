"""Stage 5: steward review of gray-zone pairs (mdm.matching.review_queue).

A steward's decision is new ground truth, not a vote. 'merge' is applied immediately in
jobs/resolve_identities.py by unioning the two records' clusters, overriding the
clustering size/density guard the same way a human override should -- the guard exists
to stop the *algorithm* from merging on uncertain evidence, not to stop a human who
looked at both records and confirmed it. 'split' and 'defer' are recorded for audit and
for Stage 5b's threshold re-tuning, without forcing a structural separation: enforcing a
hard non-merge constraint against future, unrelated transitive edges would need a graph
cut, not just a union -- left as a known limitation rather than built partially.
"""

from __future__ import annotations

VALID_DECISIONS = ("merge", "split", "defer")


def apply_steward_merges(
    membership: dict[str, tuple[str, ...]], merge_pairs: list[tuple[str, str]]
) -> dict[str, tuple[str, ...]]:
    """Unions the clusters of every steward-confirmed 'merge' pair. Pairs naming a record
    no longer present in membership (e.g. deleted between runs) are skipped rather than
    failing the whole run."""
    groups: dict[str, set[str]] = {}
    for members in membership.values():
        group = set(members)
        for member in members:
            groups[member] = group

    for record_key_a, record_key_b in merge_pairs:
        if record_key_a not in groups or record_key_b not in groups:
            continue
        group_a, group_b = groups[record_key_a], groups[record_key_b]
        if group_a is group_b:
            continue
        group_a |= group_b
        for member in group_b:
            groups[member] = group_a

    return {record_key: tuple(sorted(group)) for record_key, group in groups.items()}
