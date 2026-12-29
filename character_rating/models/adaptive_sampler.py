"""Adaptive comparison sampler prioritizing maximally informative character pairs.

Implements Bayesian information gain (Fisher information / A-optimality trace reduction),
uncertainty sampling, cooldowns against recent repeats, and exploration bonuses.
"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

from character_rating.config import RepeatPolicy, SelectionMethod, SystemConfig
from character_rating.models.bradley_terry import BradleyTerryDavidson, EstimationResult


@dataclass
class SuggestedPair:
    """A suggested pair of characters with acquisition score and reasoning."""

    char1_id: str
    char2_id: str
    information_score: float
    method_used: str
    is_repeated: bool
    explanation: str
    matchup_role: Optional[str] = None
    matchup_reason: Optional[str] = None


class AdaptiveSampler:
    """Selects the next pairwise comparison to maximize active learning information gain."""

    def __init__(self, config: Optional[SystemConfig] = None) -> None:
        self.config = config or SystemConfig()
        self.recent_history: deque[Tuple[str, str]] = deque(
            maxlen=self.config.repeat_cooldown
        )

    def record_comparison(self, char1_id: str, char2_id: str) -> None:
        """Record comparison pair to enforce repeat policies and cooldowns."""
        pair = tuple(sorted([char1_id, char2_id]))
        self.recent_history.append(pair)

    def select_next_pair(
        self,
        character_ids: Sequence[str],
        estimation_result: Optional[EstimationResult],
        all_comparison_pairs: Sequence[Tuple[str, str]],
        force_method: Optional[SelectionMethod] = None,
        stage_key: Optional[str] = None,
    ) -> Optional[SuggestedPair]:
        """Select optimal character pair (char1, char2) for comparison.

        Args:
            character_ids: List of active character IDs.
            estimation_result: Latest estimation result (or None if unestimated).
            all_comparison_pairs: Full historical sequence of (char1_id, char2_id).
            force_method: Optional override of selection method.

        Returns:
            SuggestedPair or None if fewer than 2 characters exist.
        """
        char_list = list(set(character_ids))
        n = len(char_list)
        if n < 2:
            return None

        method = force_method or self.config.selection_method

        # Build set of past comparisons and count per pair
        past_pair_counts: Dict[Tuple[str, str], int] = {}
        for c1, c2 in all_comparison_pairs:
            pair = tuple(sorted([c1, c2]))
            past_pair_counts[pair] = past_pair_counts.get(pair, 0) + 1

        recent_pairs: Set[Tuple[str, str]] = set(self.recent_history)

        # Build list of candidate pairs
        # If no estimation result yet, or if purely random requested:
        if estimation_result is None or method == SelectionMethod.RANDOM:
            return self._select_random(char_list, past_pair_counts, recent_pairs)

        # Prioritize uncompared characters first (Stage 1), then provisional characters (Stage 2)
        uncompared = [
            cid
            for cid in char_list
            if estimation_result.estimates.get(cid) is None
            or estimation_result.estimates[cid].comparisons_count == 0
        ]
        under_sampled = [
            cid
            for cid in char_list
            if estimation_result.estimates.get(cid) is None
            or estimation_result.estimates[cid].comparisons_count
            < self.config.min_comparisons_for_rating
        ]

        # Always introduce uncompared characters before refining others; strongly prefer provisional items
        bootstrap_pool = uncompared if uncompared else (
            under_sampled if (under_sampled and random.random() < 0.90) else []
        )
        if not bootstrap_pool and stage_key == "connectivity":
            # All characters meet min_comparisons, so Stage 2 is only active due to
            # disconnected components. Pick a bridge pair across different components.
            adj: Dict[str, Set[str]] = {cid: set() for cid in char_list}
            for c1, c2 in all_comparison_pairs:
                if c1 in adj and c2 in adj:
                    adj[c1].add(c2)
                    adj[c2].add(c1)
            comp_id: Dict[str, int] = {}
            cid_idx = 0
            for cid in char_list:
                if cid not in comp_id:
                    queue = [cid]
                    comp_id[cid] = cid_idx
                    while queue:
                        curr = queue.pop(0)
                        for nb in adj[curr]:
                            if nb not in comp_id:
                                comp_id[nb] = cid_idx
                                queue.append(nb)
                    cid_idx += 1
            if cid_idx > 1:
                bridge_candidates = [
                    (c1, c2)
                    for i, c1 in enumerate(char_list)
                    for c2 in char_list[i + 1 :]
                    if comp_id[c1] != comp_id[c2]
                ]
                if bridge_candidates:
                    c1, c2 = random.choice(bridge_candidates)
                    return SuggestedPair(
                        char1_id=c1,
                        char2_id=c2,
                        method_used=method,
                        score=1.0,
                        is_repeat=False,
                        explanation="Bridges disconnected character clusters to establish a connected rating graph.",
                    )

        if bootstrap_pool:
            target_char = random.choice(bootstrap_pool)
            under_sampled_set = set(under_sampled)
            established_chars = [
                c for c in char_list if c != target_char and c not in under_sampled_set
            ]
            newcomer_peers = [
                c for c in char_list if c != target_char and c in under_sampled_set
            ]
            random.shuffle(established_chars)
            random.shuffle(newcomer_peers)
            other_chars = established_chars + newcomer_peers

            for partner in other_chars:
                pair = tuple(sorted([target_char, partner]))
                if pair not in past_pair_counts and pair not in recent_pairs:
                    # Randomize left/right presentation to avoid position bias
                    c1, c2 = (
                        (target_char, partner)
                        if random.random() < 0.5
                        else (partner, target_char)
                    )
                    return SuggestedPair(
                        char1_id=c1,
                        char2_id=c2,
                        information_score=1.0,
                        method_used="coverage_bootstrap",
                        is_repeated=False,
                        explanation=f"Bootstrapping comparisons for item with few ratings ({target_char}).",
                    )

        # Compute vectorized information scores across all candidate pairs
        cov = estimation_result.covariance_matrix
        id_to_idx = {
            cid: idx for idx, cid in enumerate(estimation_result.character_ids)
        }
        nu = estimation_result.tie_parameter

        active_cids = [cid for cid in char_list if cid in id_to_idx]
        m = len(active_cids)
        if m < 2:
            return self._select_random(char_list, past_pair_counts, recent_pairs)

        cid_pos = {cid: pos for pos, cid in enumerate(active_cids)}
        idx_arr = np.array([id_to_idx[cid] for cid in active_cids], dtype=np.int64)
        thetas = np.array(
            [estimation_result.estimates[cid].theta for cid in active_cids],
            dtype=np.float64,
        )
        sub_cov = cov[np.ix_(idx_arr, idx_arr)]
        diag = np.diag(sub_cov)

        iu, ju = np.triu_indices(m, k=1)
        num_pairs = len(iu)

        times_arr = np.zeros(num_pairs, dtype=np.int32)
        for pair_key, cnt in past_pair_counts.items():
            pos1 = cid_pos.get(pair_key[0])
            pos2 = cid_pos.get(pair_key[1])
            if pos1 is not None and pos2 is not None:
                u, v = (pos1, pos2) if pos1 < pos2 else (pos2, pos1)
                flat_idx = u * (2 * m - u - 1) // 2 + (v - u - 1)
                times_arr[flat_idx] = cnt

        recent_mask = np.zeros(num_pairs, dtype=bool)
        for pair_key in recent_pairs:
            pos1 = cid_pos.get(pair_key[0])
            pos2 = cid_pos.get(pair_key[1])
            if pos1 is not None and pos2 is not None:
                u, v = (pos1, pos2) if pos1 < pos2 else (pos2, pos1)
                flat_idx = u * (2 * m - u - 1) // 2 + (v - u - 1)
                recent_mask[flat_idx] = True

        valid_mask = np.ones(num_pairs, dtype=bool)
        if self.config.repeat_policy == RepeatPolicy.DISALLOW:
            valid_mask &= times_arr == 0
        elif self.config.repeat_policy == RepeatPolicy.AVOID_RECENT:
            valid_mask &= ~recent_mask

        valid_count = int(np.count_nonzero(valid_mask))
        if valid_count == 0:
            # If all pairs filtered by strict repeat policy, fallback to random unconstrained
            return self._select_random(char_list, past_pair_counts, set())

        d = thetas[iu] - thetas[ju]
        half_d = 0.5 * d
        m_val = np.maximum(np.abs(half_d), 0.0)
        exp_i = np.exp(half_d - m_val)
        exp_j = np.exp(-half_d - m_val)
        exp_tie = nu * np.exp(-m_val)
        denom = exp_i + exp_j + exp_tie
        p_i = exp_i / denom
        p_j = exp_j / denom
        p_tie = exp_tie / denom

        if method == SelectionMethod.INFO_GAIN:
            var_diff = np.maximum(diag[iu] + diag[ju] - 2.0 * sub_cov[iu, ju], 1e-6)
            w_ij = p_i * p_j + 0.25 * (p_i + p_j) * p_tie
            raw_score = w_ij * var_diff
            expl = "Maximizes expected Fisher information gain and posterior variance reduction."
        elif method == SelectionMethod.UNCERTAINTY:
            raw_score = diag[iu] + diag[ju]
            expl = "Maximizes posterior uncertainty sampling."
        elif method == SelectionMethod.CLOSEST_SCORE:
            raw_score = 1.0 / (0.1 + np.abs(d))
            expl = "Pairs items with closest latent scores to resolve close rankings."
        else:
            raw_score = np.ones(num_pairs, dtype=np.float64)
            expl = "Uniform exploratory sampling."

        discount = 1.0 / (1.0 + 0.7 * times_arr)
        weighted_score = raw_score * discount

        # In Stage 3 (refinement), prioritize establishing characters from top to bottom
        # using upper-confidence-bound (theta + std) so high-upside challengers can still
        # climb while top-tier rankings converge first.
        if stage_key == "refinement":
            ucb = thetas + np.sqrt(np.maximum(diag, 0.0))
            ucb_min = float(np.min(ucb))
            ucb_span = max(float(np.max(ucb)) - ucb_min, 1e-6)
            rank_score = (ucb - ucb_min) / ucb_span
            pair_top_relevance = 0.5 * (rank_score[iu] + rank_score[ju])
            top_weight = 0.25 + 0.75 * pair_top_relevance
            weighted_score = weighted_score * top_weight
            if method == SelectionMethod.INFO_GAIN:
                expl = (
                    "Maximizes expected Fisher information gain, prioritizing "
                    "top-tier contenders and high-upside challengers."
                )

        final_scores = np.where(valid_mask, weighted_score, -np.inf)

        top_k = min(5, valid_count)
        candidate_indices = np.argpartition(-final_scores, top_k - 1)[:top_k]
        candidate_indices = candidate_indices[np.argsort(-final_scores[candidate_indices])]

        if random.random() < self.config.exploration_ratio and top_k > 1:
            chosen_idx = int(random.choice(candidate_indices))
        else:
            chosen_idx = int(candidate_indices[0])

        c1 = active_cids[int(iu[chosen_idx])]
        c2 = active_cids[int(ju[chosen_idx])]
        score = float(final_scores[chosen_idx])
        is_rep = bool(times_arr[chosen_idx] > 0)

        # Randomize order on screen (left vs right) to avoid first-choice bias
        if random.random() < 0.5:
            c1, c2 = c2, c1

        return SuggestedPair(
            char1_id=c1,
            char2_id=c2,
            information_score=score,
            method_used=method.value,
            is_repeated=is_rep,
            explanation=expl,
        )

    def _select_random(
        self,
        char_list: List[str],
        past_pair_counts: Dict[Tuple[str, str], int],
        recent_pairs: Set[Tuple[str, str]],
    ) -> SuggestedPair:
        """Select a pair randomly, respecting repeat constraints if possible."""
        all_pairs = []
        n = len(char_list)
        for i in range(n):
            for j in range(i + 1, n):
                p = tuple(sorted([char_list[i], char_list[j]]))
                all_pairs.append((char_list[i], char_list[j], p))

        random.shuffle(all_pairs)

        # 1. Uncompared pairs first
        for c1, c2, p in all_pairs:
            if p not in past_pair_counts:
                return SuggestedPair(
                    char1_id=c1,
                    char2_id=c2,
                    information_score=0.5,
                    method_used="random_uncompared",
                    is_repeated=False,
                    explanation="Randomly selected uncompared character pair.",
                )

        # 2. Pairs not in recent cooldown
        for c1, c2, p in all_pairs:
            if p not in recent_pairs:
                return SuggestedPair(
                    char1_id=c1,
                    char2_id=c2,
                    information_score=0.2,
                    method_used="random_cooldown_ok",
                    is_repeated=True,
                    explanation="Random pair outside cooldown window.",
                )

        # 3. Fallback to any random pair
        c1, c2, _ = all_pairs[0]
        return SuggestedPair(
            char1_id=c1,
            char2_id=c2,
            information_score=0.1,
            method_used="random_fallback",
            is_repeated=True,
            explanation="Random exploratory pair.",
        )

    def select_focus_pair(
        self,
        focus_char_id: str,
        character_ids: Sequence[str],
        estimation_result: Optional[EstimationResult],
        all_comparison_pairs: Sequence[Tuple[str, str]],
    ) -> Optional[SuggestedPair]:
        """Select an optimal opponent for a focused target character.

        Prioritizes:
        1. Candidates that have never been compared with focus_char_id.
        2. Candidates with high information gain (near-equal predicted probabilities,
           or candidates that resolve the target's position).
        3. Avoids immediate recent pairs unless all candidates have been compared.
        """
        char_list = [c for c in set(character_ids) if c != focus_char_id]
        if not char_list:
            return None

        past_pair_counts: Dict[str, int] = {}
        for c1, c2 in all_comparison_pairs:
            if c1 == focus_char_id:
                past_pair_counts[c2] = past_pair_counts.get(c2, 0) + 1
            elif c2 == focus_char_id:
                past_pair_counts[c1] = past_pair_counts.get(c1, 0) + 1

        recent_opponents = {
            (c2 if c1 == focus_char_id else c1)
            for c1, c2 in self.recent_history
            if c1 == focus_char_id or c2 == focus_char_id
        }

        # 1. Uncompared candidates (not yet compared with focus_char_id)
        uncompared = [c for c in char_list if past_pair_counts.get(c, 0) == 0]
        if uncompared:
            non_recent_uncompared = [c for c in uncompared if c not in recent_opponents]
            candidates = non_recent_uncompared if non_recent_uncompared else uncompared
            opponent = random.choice(candidates)
            return SuggestedPair(
                char1_id=focus_char_id,
                char2_id=opponent,
                information_score=1.0,
                method_used="focus_uncompared",
                is_repeated=False,
                explanation="Establishing first direct head-to-head observation for focused character.",
                matchup_role="Spotlight Focus",
                matchup_reason="Establishing first direct head-to-head observation",
            )

        # 2. If all have been compared, select opponent with highest discrimination value
        scored_opponents = []
        focus_theta = (
            estimation_result.estimates[focus_char_id].theta
            if estimation_result and focus_char_id in estimation_result.estimates
            else 0.0
        )

        for opp in char_list:
            times = past_pair_counts.get(opp, 0)
            is_rec = opp in recent_opponents

            # Score by similarity in theta (closest match gives highest discrimination info)
            if estimation_result and opp in estimation_result.estimates:
                opp_theta = estimation_result.estimates[opp].theta
                theta_diff = abs(focus_theta - opp_theta)
                info_score = 1.0 / (1.0 + theta_diff)
            else:
                info_score = 1.0 / (1.0 + times)

            if is_rec:
                info_score *= 0.3

            scored_opponents.append((info_score, times, opp))

        scored_opponents.sort(key=lambda x: (x[0], -x[1]), reverse=True)
        best_opponent = scored_opponents[0][2]
        times_compared = past_pair_counts.get(best_opponent, 0)

        return SuggestedPair(
            char1_id=focus_char_id,
            char2_id=best_opponent,
            information_score=scored_opponents[0][0],
            method_used="focus_adaptive",
            is_repeated=times_compared > 0,
            explanation=f"Refining ranking precision for focused character against closely-rated peer.",
            matchup_role="Spotlight Focus",
            matchup_reason=f"Refining placement against key peer ({times_compared} prior direct matchups)",
        )
