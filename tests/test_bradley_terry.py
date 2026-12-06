"""Mathematical proofs and numerical verification for the Bayesian Bradley-Terry Davidson model."""

import math
import numpy as np
import pytest

from character_rating.models.bradley_terry import (
    BradleyTerryDavidson,
    ComparisonRecord,
)


def test_probability_properties():
    """Verify probability properties of Davidson's model: sum to 1 and symmetry."""
    model = BradleyTerryDavidson(tie_parameter=1.2)

    # Identical latent scores
    p_i, p_j, p_tie = model.predict_probabilities(0.0, 0.0)
    assert math.isclose(p_i + p_j + p_tie, 1.0, rel_tol=1e-9)
    assert math.isclose(p_i, p_j, rel_tol=1e-9)
    # With theta_i = theta_j, p_tie = nu / (2 + nu)
    expected_tie = 1.2 / (2.0 + 1.2)
    assert math.isclose(p_tie, expected_tie, rel_tol=1e-9)

    # Asymmetric latent scores
    p_i2, p_j2, p_tie2 = model.predict_probabilities(2.5, -0.5)
    assert math.isclose(p_i2 + p_j2 + p_tie2, 1.0, rel_tol=1e-9)
    assert p_i2 > p_j2

    # Reverse asymmetry should be exact mirror
    p_i_rev, p_j_rev, p_tie_rev = model.predict_probabilities(-0.5, 2.5)
    assert math.isclose(p_i2, p_j_rev, rel_tol=1e-9)
    assert math.isclose(p_j2, p_i_rev, rel_tol=1e-9)
    assert math.isclose(p_tie2, p_tie_rev, rel_tol=1e-9)


def test_numerical_stability_extreme_values():
    """Verify that extreme differences do not cause NaN or Inf overflow."""
    model = BradleyTerryDavidson(tie_parameter=1.0)
    # Extreme difference of 50.0
    p_i, p_j, p_tie = model.predict_probabilities(50.0, -50.0)
    assert not math.isnan(p_i) and not math.isnan(p_j) and not math.isnan(p_tie)
    assert math.isclose(p_i, 1.0, abs_tol=1e-12)
    assert math.isclose(p_j, 0.0, abs_tol=1e-12)
    assert math.isclose(p_tie, 0.0, abs_tol=1e-12)


def test_analytic_gradient_matches_finite_differences():
    """Verify that the analytic gradient matches finite differences with high accuracy."""
    model = BradleyTerryDavidson(prior_mean=0.0, prior_std=1.5, tie_parameter=1.1)

    char_ids = ["A", "B", "C", "D"]
    comparisons = [
        ComparisonRecord("A", "B", "char1"),
        ComparisonRecord("B", "C", "tie"),
        ComparisonRecord("C", "D", "char2"),
        ComparisonRecord("A", "D", "char1"),
        ComparisonRecord("B", "D", "char2"),
    ]

    id_to_idx = {cid: idx for idx, cid in enumerate(sorted(char_ids))}
    valid_comps = [
        (id_to_idx[c.char1_id], id_to_idx[c.char2_id], c.score_for_char1())
        for c in comparisons
    ]

    theta = np.array([0.4, -0.2, 0.1, -0.5], dtype=np.float64)
    nu = 1.1
    n = 4

    _, analytic_grad, _ = model._eval_nll_grad_hess(theta, valid_comps, nu, n)

    # Numerical gradient via central differences
    eps = 1e-6
    num_grad = np.zeros_like(theta)
    for i in range(n):
        theta_plus = theta.copy()
        theta_plus[i] += eps
        theta_minus = theta.copy()
        theta_minus[i] -= eps

        nll_plus = model._eval_nll_only(theta_plus, valid_comps, nu, n)
        nll_minus = model._eval_nll_only(theta_minus, valid_comps, nu, n)

        num_grad[i] = (nll_plus - nll_minus) / (2.0 * eps)

    np.testing.assert_allclose(analytic_grad, num_grad, rtol=1e-5, atol=1e-6)


def test_analytic_hessian_matches_finite_differences():
    """Verify that the analytic Hessian matches finite differences of the gradient."""
    model = BradleyTerryDavidson(prior_mean=0.0, prior_std=1.2, tie_parameter=0.8)

    char_ids = ["A", "B", "C"]
    comparisons = [
        ComparisonRecord("A", "B", "char1"),
        ComparisonRecord("A", "C", "tie"),
        ComparisonRecord("B", "C", "char2"),
    ]

    id_to_idx = {cid: idx for idx, cid in enumerate(sorted(char_ids))}
    valid_comps = [
        (id_to_idx[c.char1_id], id_to_idx[c.char2_id], c.score_for_char1())
        for c in comparisons
    ]

    theta = np.array([0.5, -0.1, -0.3], dtype=np.float64)
    nu = 0.8
    n = 3

    _, _, analytic_hess = model._eval_nll_grad_hess(theta, valid_comps, nu, n)

    # Numerical Hessian via central differences on gradient
    eps = 1e-6
    num_hess = np.zeros((n, n), dtype=np.float64)
    for j in range(n):
        theta_plus = theta.copy()
        theta_plus[j] += eps
        theta_minus = theta.copy()
        theta_minus[j] -= eps

        _, grad_plus, _ = model._eval_nll_grad_hess(theta_plus, valid_comps, nu, n)
        _, grad_minus, _ = model._eval_nll_grad_hess(theta_minus, valid_comps, nu, n)

        num_hess[:, j] = (grad_plus - grad_minus) / (2.0 * eps)

    np.testing.assert_allclose(analytic_hess, num_hess, rtol=1e-5, atol=1e-6)


def test_disconnected_graphs_and_extreme_records():
    """Ensure that disconnected components, uncompared items, and undefeated items converge robustly."""
    model = BradleyTerryDavidson(prior_mean=0.0, prior_std=1.0, tie_parameter=1.0)

    # A beats B, but C and D are completely uncompared!
    # Also E only wins (never loses)
    char_ids = ["A", "B", "C", "D", "E"]
    comparisons = [
        ComparisonRecord("A", "B", "char1"),
        ComparisonRecord("E", "A", "char1"),
        ComparisonRecord("E", "B", "char1"),
    ]

    result = model.fit(char_ids, comparisons)
    assert result.converged
    assert result.gradient_norm < 1e-5

    # E won all its games => highest theta
    assert result.estimates["E"].theta > result.estimates["A"].theta
    assert result.estimates["A"].theta > result.estimates["B"].theta

    # C and D had 0 comparisons => theta at prior mean 0.0, standard error equal to prior std 1.0
    assert math.isclose(result.estimates["C"].theta, 0.0, abs_tol=1e-4)
    assert math.isclose(result.estimates["D"].theta, 0.0, abs_tol=1e-4)
    assert math.isclose(result.estimates["C"].standard_error, 1.0, rel_tol=1e-3)
    assert math.isclose(result.estimates["D"].standard_error, 1.0, rel_tol=1e-3)

    # Bayesian credible intervals correctly bounded
    for est in result.estimates.values():
        assert est.ci_lower < est.theta < est.ci_upper
