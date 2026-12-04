"""Pair-metric helpers shared by the generator's ground truth and anything scoring against
it. Pure and I/O-free -- Stage 4's evaluation metrics (jobs/resolve_identities.py) compute
precision/recall/F1 directly in Spark SQL against the real gold/bronze tables instead of
loading data through here; this module only holds the noise-type labeling and metric math
those checks, and the unit tests, both rely on.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import pandas as pd

PairKey = tuple[str, str]


@dataclass
class PairMetrics:
    true_positives: int
    false_positives: int
    false_negatives: int
    precision: float
    recall: float
    f1: float


def _pair_metrics(predicted: set[PairKey], true: set[PairKey]) -> PairMetrics:
    tp = len(predicted & true)
    fp = len(predicted - true)
    fn = len(true - predicted)
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return PairMetrics(tp, fp, fn, precision, recall, f1)


def true_pairs_with_noise_type(ground_truth: pd.DataFrame) -> dict[PairKey, str]:
    """Every unordered true-match pair, labeled with a best-effort noise type. Most
    identities have exactly one canonical ('exact') appearance plus corrupted ones, so a
    pair is usually (canonical, corrupted) -- labeled with the corrupted side's noise type.
    Two corrupted, non-canonical appearances of the same identity (only possible when an
    identity appears in all 3 vendors) are labeled 'multiple'."""
    pair_noise_type: dict[PairKey, str] = {}
    for _identity, group in ground_truth.groupby("true_identity_id"):
        records = group[["record_key", "noise_type"]].sort_values("record_key").to_numpy()
        for i in range(len(records)):
            for j in range(i + 1, len(records)):
                key_a, noise_a = records[i]
                key_b, noise_b = records[j]
                if noise_a == "exact" and noise_b == "exact":
                    label = "exact"
                elif noise_a == "exact":
                    label = noise_b
                elif noise_b == "exact":
                    label = noise_a
                else:
                    label = "multiple"
                pair_noise_type[(key_a, key_b)] = label
    return pair_noise_type


def recall_by_noise_type(
    predicted: set[PairKey], pair_noise_type: dict[PairKey, str]
) -> dict[str, dict]:
    true_pairs = set(pair_noise_type)
    totals = Counter(pair_noise_type[p] for p in true_pairs)
    found = Counter(pair_noise_type[p] for p in (predicted & true_pairs))
    return {
        noise_type: {
            "true_pairs": totals[noise_type],
            "recovered": found.get(noise_type, 0),
            "recall": found.get(noise_type, 0) / totals[noise_type] if totals[noise_type] else 0.0,
        }
        for noise_type in sorted(totals)
    }
