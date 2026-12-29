"""Model diagnostics, graph coverage analysis, and statistical summary utilities."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

from character_rating.models.bradley_terry import (
    BradleyTerryDavidson,
    ComparisonRecord,
    EstimationResult,
)
from character_rating.models.calibration import CalibratedRating, RatingCalibrator


@dataclass
class HeadToHeadStats:
    """Historical and model-predicted matchup statistics between two characters."""

    char1_id: str
    char2_id: str
    char1_wins: int
    char2_wins: int
    ties: int
    total_matchups: int
    prob_char1_wins: float
    prob_char2_wins: float
    prob_tie: float
    theta_diff: float


@dataclass
class ComparisonStage:
    """Statistical lifecycle stage of the comparison and rating process."""

    stage_number: int  # 1 to 4
    total_stages: int  # 4
    stage_key: str  # "discovery", "connectivity", "refinement", "stabilized"
    stage_name: str  # e.g. "Initial Discovery", "Graph Connectivity & Calibration"
    description: str  # Rationale / objective of the current stage
    target_summary: str  # Concise metric summary (e.g. "6/8 characters established")
    progress_pct: float  # Global rating progress (0.0 - 100.0)
    stage_progress_pct: float  # Progress within current stage (0.0 - 100.0)
    unique_pairs_compared: int
    possible_pairs: int
    pair_coverage_ratio: float
    characters_total: int
    characters_uncompared: int
    characters_undercompared: int
    characters_established: int
    is_fully_connected: bool
    connected_components: int
    mean_uncertainty_margin: float


@dataclass
class ModelDiagnostics:
    """Comprehensive diagnostics of the rating model and dataset."""

    character_count: int
    total_comparisons: int
    total_wins: int
    total_ties: int
    total_skips: int
    possible_pairs: int
    unique_pairs_compared: int
    pair_coverage_ratio: float
    connected_components_count: int
    is_fully_connected: bool
    uncompared_characters_count: int
    undercompared_characters_count: int
    log_likelihood: float
    log_posterior: float
    aic: float
    bic: float
    gradient_norm: float
    converged: bool
    iterations: int
    rating_mean: float
    rating_median: float
    rating_std: float
    rating_min: float
    rating_max: float
    mean_uncertainty_margin: float
    distribution_histogram: Dict[str, int]  # e.g. "8-9": 5
    stage: Optional[ComparisonStage] = None
    effective_refinement_comparisons: Optional[int] = None


class DiagnosticsEngine:
    """Computes graph coverage, model information criteria, and head-to-head predictions."""

    @staticmethod
    def compute_head_to_head(
        char1_id: str,
        char2_id: str,
        comparisons: List[ComparisonRecord],
        estimation_result: Optional[EstimationResult],
        tie_parameter: float = 1.0,
    ) -> HeadToHeadStats:
        """Analyze head-to-head record and predicted preference probabilities."""
        c1_wins = 0
        c2_wins = 0
        ties = 0

        for comp in comparisons:
            if comp.char1_id == char1_id and comp.char2_id == char2_id:
                if comp.result == "char1":
                    c1_wins += 1
                elif comp.result == "char2":
                    c2_wins += 1
                elif comp.result == "tie":
                    ties += 1
            elif comp.char1_id == char2_id and comp.char2_id == char1_id:
                if comp.result == "char1":
                    c2_wins += 1
                elif comp.result == "char2":
                    c1_wins += 1
                elif comp.result == "tie":
                    ties += 1

        total = c1_wins + c2_wins + ties

        if estimation_result and char1_id in estimation_result.estimates and char2_id in estimation_result.estimates:
            th1 = estimation_result.estimates[char1_id].theta
            th2 = estimation_result.estimates[char2_id].theta
            nu = estimation_result.tie_parameter
            p1, p2, pt = BradleyTerryDavidson._compute_probabilities(th1 - th2, nu)[:3]
            diff = th1 - th2
        else:
            diff = 0.0
            p1, p2, pt = BradleyTerryDavidson._compute_probabilities(0.0, tie_parameter)[:3]

        return HeadToHeadStats(
            char1_id=char1_id,
            char2_id=char2_id,
            char1_wins=c1_wins,
            char2_wins=c2_wins,
            ties=ties,
            total_matchups=total,
            prob_char1_wins=p1,
            prob_char2_wins=p2,
            prob_tie=pt,
            theta_diff=diff,
        )

    @staticmethod
    def compute_diagnostics(
        character_ids: List[str],
        comparisons: List[ComparisonRecord],
        skips_count: int,
        estimation_result: Optional[EstimationResult],
        calibrated_ratings: Dict[str, CalibratedRating],
        min_comparisons: int = 3,
    ) -> ModelDiagnostics:
        """Compute full suite of diagnostics and coverage metrics."""
        n = len(character_ids)
        total_comps = len(comparisons)
        possible_pairs = n * (n - 1) // 2 if n >= 2 else 0

        # Build adjacency graph
        adj: Dict[str, Set[str]] = {cid: set() for cid in character_ids}
        unique_pairs: Set[Tuple[str, str]] = set()
        c_counts: Dict[str, int] = {cid: 0 for cid in character_ids}
        total_wins = 0
        total_ties = 0

        for comp in comparisons:
            if comp.char1_id in adj and comp.char2_id in adj:
                adj[comp.char1_id].add(comp.char2_id)
                adj[comp.char2_id].add(comp.char1_id)
                pair = tuple(sorted([comp.char1_id, comp.char2_id]))
                unique_pairs.add(pair)
                c_counts[comp.char1_id] += 1
                c_counts[comp.char2_id] += 1
                if comp.result in ("char1", "char2"):
                    total_wins += 1
                elif comp.result == "tie":
                    total_ties += 1

        # Connected components via BFS
        visited: Set[str] = set()
        components = 0
        for cid in character_ids:
            if cid not in visited:
                components += 1
                queue = [cid]
                visited.add(cid)
                while queue:
                    curr = queue.pop(0)
                    for neighbor in adj.get(curr, []):
                        if neighbor not in visited:
                            visited.add(neighbor)
                            queue.append(neighbor)

        is_connected = (components == 1) if n > 0 else True
        coverage_ratio = (
            len(unique_pairs) / possible_pairs if possible_pairs > 0 else 0.0
        )

        uncompared = sum(1 for cid in character_ids if c_counts[cid] == 0)
        undercompared = sum(
            1 for cid in character_ids if c_counts[cid] < min_comparisons
        )
        refinement_cap = max(6, min_comparisons * 2)
        effective_refinement_comps = sum(
            min(c_counts[cid], refinement_cap) for cid in character_ids
        ) // 2

        # Rating distribution metrics
        active_ratings = [
            cr.rating
            for cid, cr in calibrated_ratings.items()
            if not cr.is_provisional
        ]
        all_ratings = [cr.rating for cr in calibrated_ratings.values()]
        active_margins = [
            cr.uncertainty_margin
            for cr in calibrated_ratings.values()
        ]

        if active_ratings:
            r_mean = float(np.mean(active_ratings))
            r_median = float(np.median(active_ratings))
            r_std = float(np.std(active_ratings))
            r_min = float(np.min(active_ratings))
            r_max = float(np.max(active_ratings))
        elif all_ratings:
            r_mean = float(np.mean(all_ratings))
            r_median = float(np.median(all_ratings))
            r_std = float(np.std(all_ratings))
            r_min = float(np.min(all_ratings))
            r_max = float(np.max(all_ratings))
        else:
            r_mean = 5.0
            r_median = 5.0
            r_std = 0.0
            r_min = 5.0
            r_max = 5.0

        mean_margin = float(np.mean(active_margins)) if active_margins else 0.0

        # Histogram (10 bins: 0-1, 1-2, ..., 9-10)
        histogram: Dict[str, int] = {f"{i}-{i+1}": 0 for i in range(10)}
        for cr in calibrated_ratings.values():
            bin_idx = min(9, max(0, int(math.floor(cr.rating))))
            histogram[f"{bin_idx}-{bin_idx+1}"] += 1

        # Model fit criteria: AIC = 2k - 2ln(L), BIC = k*ln(M) - 2ln(L)
        # where k = n parameters, M = number of comparisons
        if estimation_result:
            k = n
            m = max(1, total_comps)
            ll = estimation_result.log_likelihood
            lp = estimation_result.log_posterior
            aic = 2.0 * k - 2.0 * ll
            bic = k * math.log(m) - 2.0 * ll
            grad_norm = estimation_result.gradient_norm
            converged = estimation_result.converged
            iterations = estimation_result.iterations
        else:
            ll = 0.0
            lp = 0.0
            aic = 0.0
            bic = 0.0
            grad_norm = 0.0
            converged = True
            iterations = 0

        diag = ModelDiagnostics(
            character_count=n,
            total_comparisons=total_comps,
            total_wins=total_wins,
            total_ties=total_ties,
            total_skips=skips_count,
            possible_pairs=possible_pairs,
            unique_pairs_compared=len(unique_pairs),
            pair_coverage_ratio=coverage_ratio,
            connected_components_count=components,
            is_fully_connected=is_connected,
            uncompared_characters_count=uncompared,
            undercompared_characters_count=undercompared,
            log_likelihood=ll,
            log_posterior=lp,
            aic=aic,
            bic=bic,
            gradient_norm=grad_norm,
            converged=converged,
            iterations=iterations,
            rating_mean=r_mean,
            rating_median=r_median,
            rating_std=r_std,
            rating_min=r_min,
            rating_max=r_max,
            mean_uncertainty_margin=mean_margin,
            distribution_histogram=histogram,
            effective_refinement_comparisons=effective_refinement_comps,
        )
        diag.stage = DiagnosticsEngine.compute_stage(diag)
        return diag

    @staticmethod
    def compute_stage(diagnostics: ModelDiagnostics) -> ComparisonStage:
        """Compute the current comparison lifecycle stage and progress metrics."""
        n = diagnostics.character_count
        p = diagnostics.possible_pairs
        u = diagnostics.unique_pairs_compared
        cov = diagnostics.pair_coverage_ratio
        uncompared = diagnostics.uncompared_characters_count
        undercompared = diagnostics.undercompared_characters_count
        established = max(0, n - undercompared)
        components = diagnostics.connected_components_count
        is_conn = diagnostics.is_fully_connected
        unc_margin = diagnostics.mean_uncertainty_margin
        total_comps = diagnostics.total_comparisons

        if n < 2:
            return ComparisonStage(
                stage_number=1,
                total_stages=4,
                stage_key="discovery",
                stage_name="Initial Discovery",
                description="Add characters to begin pairwise comparisons.",
                target_summary="Awaiting characters (minimum 2 needed)",
                progress_pct=0.0,
                stage_progress_pct=0.0,
                unique_pairs_compared=0,
                possible_pairs=0,
                pair_coverage_ratio=0.0,
                characters_total=n,
                characters_uncompared=uncompared,
                characters_undercompared=undercompared,
                characters_established=0,
                is_fully_connected=False,
                connected_components=components,
                mean_uncertainty_margin=unc_margin,
            )

        if uncompared > 0:
            stage_num = 1
            stage_key = "discovery"
            stage_name = "Initial Discovery"
            description = "Introducing unrated characters to establish initial observations across the roster."
            introduced = n - uncompared
            stg_prog = min(100.0, max(0.0, (introduced / n) * 100.0))
            overall_prog = stg_prog * 0.25
            target_summary = f"{introduced} of {n} characters introduced ({uncompared} remaining)"
        elif not is_conn or undercompared > 0:
            stage_num = 2
            stage_key = "connectivity"
            stage_name = "Graph Connectivity & Calibration"
            description = "Connecting isolated character clusters and bringing all ratings past the provisional threshold."
            estab_ratio = established / n if n > 0 else 0.0
            conn_ratio = 1.0 if is_conn else max(0.0, (n - components) / max(1, n - 1))
            stg_prog = min(100.0, max(0.0, (0.5 * estab_ratio + 0.5 * conn_ratio) * 100.0))
            overall_prog = 25.0 + stg_prog * 0.25
            cluster_str = "fully connected" if is_conn else f"{components} separate clusters"
            target_summary = f"{established}/{n} characters established • {cluster_str}"
        else:
            # Baseline comparisons to establish all characters (Stage 2 completion)
            m_stage2_complete = math.ceil((n * 3) / 2)
            # Refinement comparisons target (~6 comparisons per character)
            k_refine = 6
            m_stage3_target = max(m_stage2_complete + n, math.ceil((n * k_refine) / 2))
            target_uncertainty = 0.85
            baseline_uncertainty = 1.6

            # Condition to exit Stage 3 into Stage 4:
            # Either uncertainty has converged below target (after minimal refinement),
            # total comparisons reached the refinement target, or pair coverage >= 70%.
            cov_min_comps = m_stage2_complete + max(2, n // 2)
            is_uncertainty_converged = (
                unc_margin <= target_uncertainty and max(total_comps, u) >= cov_min_comps
            )
            is_refinement_complete = (
                is_uncertainty_converged
                or (total_comps >= m_stage3_target)
                or (cov >= 0.70 and max(total_comps, u) >= cov_min_comps)
            )

            if not is_refinement_complete:
                stage_num = 3
                stage_key = "refinement"
                stage_name = "Adaptive Refinement"
                description = "Actively matching close contenders to shrink Bayesian credible intervals and eliminate ranking ambiguities."
                
                comps_prog = (total_comps - m_stage2_complete) / max(1, m_stage3_target - m_stage2_complete) if total_comps > m_stage2_complete else 0.0
                cov_prog = (cov / 0.70) if 0.70 > 0 else 0.0
                unc_prog = (baseline_uncertainty - unc_margin) / (baseline_uncertainty - target_uncertainty) if unc_margin < baseline_uncertainty else 0.0
                stg_ratio = min(0.99, max(0.0, max(comps_prog, cov_prog, unc_prog)))
                stg_prog = stg_ratio * 100.0
                overall_prog = 50.0 + stg_ratio * 35.0
                remaining = max(1, m_stage3_target - total_comps)
                target_summary = f"{total_comps} comparisons completed • up to {remaining} to stabilization • uncertainty ±{unc_margin:.2f} (target ±{target_uncertainty:.2f})"
            else:
                stage_num = 4
                stage_key = "stabilized"
                stage_name = "Stabilized Ranking"
                description = "Ratings are well-calibrated with high statistical confidence and narrow credible intervals."
                
                # In Stage 4, progress advances from 85% to 100% as further confidence accumulates (~10 comps/char)
                k_final = k_refine + 4
                m_final = math.ceil((n * k_final) / 2)
                comps_ratio = (total_comps - m_stage3_target) / max(1, m_final - m_stage3_target) if total_comps > m_stage3_target else 0.0
                cov_ratio = (cov - 0.70) / 0.30 if cov > 0.70 else 0.0
                unc_ratio = (target_uncertainty - unc_margin) / (target_uncertainty - 0.50) if unc_margin < target_uncertainty else 0.0
                stg_ratio = min(1.0, max(0.0, max(comps_ratio, cov_ratio, unc_ratio)))
                stg_prog = stg_ratio * 100.0
                overall_prog = 85.0 + stg_ratio * 15.0
                if stg_prog >= 100.0:
                    target_summary = f"Fully stabilized • {total_comps} comparisons • high statistical confidence"
                else:
                    target_summary = f"Stabilizing • {total_comps} comparisons ({u}/{p} pairs) • uncertainty ±{unc_margin:.2f}"

        return ComparisonStage(
            stage_number=stage_num,
            total_stages=4,
            stage_key=stage_key,
            stage_name=stage_name,
            description=description,
            target_summary=target_summary,
            progress_pct=round(overall_prog, 1),
            stage_progress_pct=round(stg_prog, 1),
            unique_pairs_compared=u,
            possible_pairs=p,
            pair_coverage_ratio=round(cov, 3),
            characters_total=n,
            characters_uncompared=uncompared,
            characters_undercompared=undercompared,
            characters_established=established,
            is_fully_connected=is_conn,
            connected_components=components,
            mean_uncertainty_margin=round(unc_margin, 2),
        )
