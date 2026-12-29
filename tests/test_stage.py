"""Unit tests for comparison lifecycle stage determination and progress metrics."""

import pytest

from character_rating.models.diagnostics import (
    ComparisonStage,
    DiagnosticsEngine,
    ModelDiagnostics,
)


def _make_dummy_diagnostics(
    character_count: int = 4,
    total_comparisons: int = 0,
    possible_pairs: int = 6,
    unique_pairs_compared: int = 0,
    pair_coverage_ratio: float = 0.0,
    connected_components_count: int = 4,
    is_fully_connected: bool = False,
    uncompared_characters_count: int = 4,
    undercompared_characters_count: int = 4,
    mean_uncertainty_margin: float = 2.5,
) -> ModelDiagnostics:
    return ModelDiagnostics(
        character_count=character_count,
        total_comparisons=total_comparisons,
        total_wins=0,
        total_ties=0,
        total_skips=0,
        possible_pairs=possible_pairs,
        unique_pairs_compared=unique_pairs_compared,
        pair_coverage_ratio=pair_coverage_ratio,
        connected_components_count=connected_components_count,
        is_fully_connected=is_fully_connected,
        uncompared_characters_count=uncompared_characters_count,
        undercompared_characters_count=undercompared_characters_count,
        log_likelihood=0.0,
        log_posterior=0.0,
        aic=0.0,
        bic=0.0,
        gradient_norm=0.0,
        converged=True,
        iterations=1,
        rating_mean=5.0,
        rating_median=5.0,
        rating_std=1.0,
        rating_min=4.0,
        rating_max=6.0,
        mean_uncertainty_margin=mean_uncertainty_margin,
        distribution_histogram={},
    )


def test_stage_edge_cases():
    """Fewer than 2 characters defaults safely to Stage 1 at 0%."""
    diag = _make_dummy_diagnostics(character_count=1, possible_pairs=0, uncompared_characters_count=1)
    stage = DiagnosticsEngine.compute_stage(diag)
    assert stage.stage_number == 1
    assert stage.progress_pct == 0.0


def test_stage_1_initial_discovery():
    """When characters exist with 0 comparisons, system is in Stage 1."""
    diag = _make_dummy_diagnostics(
        character_count=8,
        uncompared_characters_count=4,
        total_comparisons=4,
    )
    stage = DiagnosticsEngine.compute_stage(diag)
    assert stage.stage_number == 1
    assert stage.stage_key == "discovery"
    assert "Initial Discovery" in stage.stage_name
    assert stage.characters_uncompared == 4
    # 4/8 introduced -> 50% stage progress, 12.5% global progress
    assert stage.stage_progress_pct == 50.0
    assert stage.progress_pct == 12.5


def test_stage_2_graph_connectivity():
    """When all characters have at least 1 comparison but graph is disconnected or characters are provisional."""
    diag = _make_dummy_diagnostics(
        character_count=8,
        uncompared_characters_count=0,
        undercompared_characters_count=3,
        connected_components_count=2,
        is_fully_connected=False,
        unique_pairs_compared=6,
        possible_pairs=28,
        pair_coverage_ratio=6 / 28,
    )
    stage = DiagnosticsEngine.compute_stage(diag)
    assert stage.stage_number == 2
    assert stage.stage_key == "connectivity"
    assert "Connectivity" in stage.stage_name
    assert stage.is_fully_connected is False
    assert stage.progress_pct >= 25.0 and stage.progress_pct < 50.0


def test_stage_3_adaptive_refinement():
    """When fully connected and established but coverage is under 70%."""
    diag = _make_dummy_diagnostics(
        character_count=8,
        uncompared_characters_count=0,
        undercompared_characters_count=0,
        connected_components_count=1,
        is_fully_connected=True,
        unique_pairs_compared=14,
        possible_pairs=28,
        pair_coverage_ratio=0.50,
        mean_uncertainty_margin=1.1,
    )
    stage = DiagnosticsEngine.compute_stage(diag)
    assert stage.stage_number == 3
    assert stage.stage_key == "refinement"
    assert "Adaptive Refinement" in stage.stage_name
    assert stage.progress_pct >= 50.0 and stage.progress_pct < 85.0


def test_stage_4_stabilized_ranking():
    """When high coverage, low uncertainty, and fully connected."""
    diag = _make_dummy_diagnostics(
        character_count=8,
        uncompared_characters_count=0,
        undercompared_characters_count=0,
        connected_components_count=1,
        is_fully_connected=True,
        unique_pairs_compared=24,
        possible_pairs=28,
        pair_coverage_ratio=24 / 28,  # > 0.70
        mean_uncertainty_margin=0.6,  # <= 1.2
    )
    stage = DiagnosticsEngine.compute_stage(diag)
    assert stage.stage_number == 4
    assert stage.stage_key == "stabilized"
    assert "Stabilized" in stage.stage_name
    assert stage.progress_pct >= 85.0


def test_stage_refinement_progress_smooth_and_advances_past_85():
    """Verify that stage 3 does not freeze at 85% and progresses smoothly into stage 4."""
    # Simulate an established, fully connected roster of 12 characters (possible pairs = 66)
    n = 12
    p = 66

    last_prog = 50.0
    for total_c in range(20, 65, 5):
        diag = _make_dummy_diagnostics(
            character_count=n,
            possible_pairs=p,
            total_comparisons=total_c,
            unique_pairs_compared=min(p, total_c),
            pair_coverage_ratio=min(1.0, total_c / p),
            connected_components_count=1,
            is_fully_connected=True,
            uncompared_characters_count=0,
            undercompared_characters_count=0,
            mean_uncertainty_margin=2.8,
        )
        stage = DiagnosticsEngine.compute_stage(diag)
        # Progress must strictly increase as comparisons accumulate
        assert stage.progress_pct >= last_prog, f"Progress decreased at comps={total_c}"
        last_prog = stage.progress_pct

        if total_c >= 40:
            # Must advance past 85% into Stage 4!
            assert stage.progress_pct > 85.0, f"Progress frozen at {stage.progress_pct}% for {total_c} comparisons"
            assert stage.stage_number == 4
            assert stage.stage_key == "stabilized"

    # At 65 comparisons, must reach near or at 100%
    assert last_prog >= 98.0


def test_stage_3_exits_on_uncertainty_convergence():
    """Verify Stage 3 exits to Stage 4 when uncertainty converges below target after minimal refinement."""
    diag_high_unc = _make_dummy_diagnostics(
        character_count=10,
        possible_pairs=45,
        total_comparisons=20,
        unique_pairs_compared=20,
        pair_coverage_ratio=20 / 45,
        connected_components_count=1,
        is_fully_connected=True,
        uncompared_characters_count=0,
        undercompared_characters_count=0,
        mean_uncertainty_margin=1.2,
    )
    stage_high = DiagnosticsEngine.compute_stage(diag_high_unc)
    assert stage_high.stage_number == 3

    diag_low_unc = _make_dummy_diagnostics(
        character_count=10,
        possible_pairs=45,
        total_comparisons=20,
        unique_pairs_compared=20,
        pair_coverage_ratio=20 / 45,
        connected_components_count=1,
        is_fully_connected=True,
        uncompared_characters_count=0,
        undercompared_characters_count=0,
        mean_uncertainty_margin=0.80,
    )
    stage_low = DiagnosticsEngine.compute_stage(diag_low_unc)
    assert stage_low.stage_number == 4
