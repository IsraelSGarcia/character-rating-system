"""Unit tests for the active learning adaptive sampler."""

import pytest

from character_rating.config import RepeatPolicy, SelectionMethod, SystemConfig
from character_rating.models.adaptive_sampler import AdaptiveSampler
from character_rating.models.bradley_terry import (
    BradleyTerryDavidson,
    ComparisonRecord,
)


def test_adaptive_sampler_prioritizes_uncertain_and_close_pairs():
    """Verify adaptive sampler prioritizes informative pairs over trivial or over-sampled pairs."""
    config = SystemConfig(
        selection_method=SelectionMethod.INFO_GAIN,
        exploration_ratio=0.0,  # Deterministic top choice for test
        repeat_policy=RepeatPolicy.ALLOW,
    )
    sampler = AdaptiveSampler(config)

    char_ids = ["A", "B", "C", "D"]
    model = BradleyTerryDavidson()

    # Suppose A and B have been compared 20 times (very certain)
    # C and D have few comparisons and are close in estimated theta
    comps = [ComparisonRecord("A", "B", "char1") for _ in range(20)]
    comps.append(ComparisonRecord("C", "D", "tie"))

    est = model.fit(char_ids, comps)
    all_pairs = [(c.char1_id, c.char2_id) for c in comps]

    suggested = sampler.select_next_pair(char_ids, est, all_pairs)
    assert suggested is not None

    # The suggested pair should involve under-sampled characters (C, D or pairs connecting components)
    # and definitely NOT repeat the heavily compared pair (A, B)
    pair = set([suggested.char1_id, suggested.char2_id])
    assert pair != {"A", "B"}


def test_repeat_policy_disallow():
    """Verify that RepeatPolicy.DISALLOW never suggests a previously compared pair."""
    config = SystemConfig(
        repeat_policy=RepeatPolicy.DISALLOW,
        exploration_ratio=0.0,
    )
    sampler = AdaptiveSampler(config)

    char_ids = ["A", "B", "C"]
    all_pairs = [("A", "B"), ("B", "C")]

    suggested = sampler.select_next_pair(char_ids, None, all_pairs)
    assert suggested is not None
    pair = set([suggested.char1_id, suggested.char2_id])
    assert pair == {"A", "C"}
