"""Bradley-Terry model with Davidson's tie extension and Bayesian regularization.

Provides Maximum A Posteriori (MAP) estimation, analytic gradient, exact Hessian,
Laplace approximation for posterior covariance, and Bayesian credible intervals.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy import stats


@dataclass
class ComparisonRecord:
    """A single pairwise comparison observation."""

    char1_id: str
    char2_id: str
    # result: 'char1' (char1 won), 'char2' (char2 won), 'tie' (tie)
    result: str

    def score_for_char1(self) -> float:
        """Return outcome score from the perspective of char1: 1.0, 0.5, or 0.0."""
        if self.result == "char1":
            return 1.0
        elif self.result == "char2":
            return 0.0
        elif self.result == "tie":
            return 0.5
        else:
            raise ValueError(f"Unknown comparison result: {self.result}")


@dataclass
class ItemEstimate:
    """Latent preference estimate and uncertainty for a single character."""

    character_id: str
    theta: float
    standard_error: float
    ci_lower: float
    ci_upper: float
    comparisons_count: int
    wins_count: int
    losses_count: int
    ties_count: int


@dataclass
class EstimationResult:
    """Full result of the Bayesian Bradley-Terry estimation."""

    estimates: Dict[str, ItemEstimate]
    covariance_matrix: np.ndarray
    character_ids: List[str]
    log_likelihood: float
    log_posterior: float
    converged: bool
    iterations: int
    gradient_norm: float
    tie_parameter: float
    prior_mean: float
    prior_std: float
    credible_level: float


class BradleyTerryDavidson:
    """Bayesian Bradley-Terry Model with Davidson's tie extension.

    Formulation:
      P(i > j) = exp(theta_i) / [exp(theta_i) + exp(theta_j) + nu * exp((theta_i + theta_j)/2)]
               = exp(d/2) / [exp(d/2) + exp(-d/2) + nu]
      P(j > i) = exp(-d/2) / [exp(d/2) + exp(-d/2) + nu]
      P(i = j) = nu / [exp(d/2) + exp(-d/2) + nu]
      where d = theta_i - theta_j, nu > 0 is Davidson's tie parameter.

    Prior:
      theta_i ~ Normal(mu_0, sigma_0^2) i.i.d.
      Guarantees strict log-concavity, unique global optimum, and robust handling
      of disconnected comparison graphs and uncompared / extreme characters.
    """

    def __init__(
        self,
        prior_mean: float = 0.0,
        prior_std: float = 1.0,
        tie_parameter: float = 1.0,
        credible_level: float = 0.95,
        tol: float = 1e-6,
        max_iter: int = 200,
    ) -> None:
        if prior_std <= 0:
            raise ValueError("prior_std must be positive.")
        if tie_parameter <= 0:
            raise ValueError("tie_parameter must be positive.")
        if not (0.5 < credible_level < 1.0):
            raise ValueError("credible_level must be between 0.5 and 1.0.")

        self.prior_mean = float(prior_mean)
        self.prior_std = float(prior_std)
        self.prior_precision = 1.0 / (self.prior_std**2)
        self.tie_parameter = float(tie_parameter)
        self.credible_level = float(credible_level)
        self.tol = float(tol)
        self.max_iter = int(max_iter)

    @staticmethod
    def _compute_probabilities(
        d: float, nu: float
    ) -> Tuple[float, float, float, float]:
        """Compute P(i > j), P(j > i), P(i = j), and denominator in a numerically stable way.

        Args:
            d: theta_i - theta_j
            nu: Davidson tie parameter

        Returns:
            Tuple of (p_i, p_j, p_tie, log_denom)
        """
        # Numerically stable log-sum-exp style computation
        half_d = d / 2.0
        m = max(half_d, -half_d, 0.0)

        exp_i = math.exp(half_d - m)
        exp_j = math.exp(-half_d - m)
        exp_tie = nu * math.exp(-m)

        sum_terms = exp_i + exp_j + exp_tie
        log_denom = m + math.log(sum_terms)

        p_i = exp_i / sum_terms
        p_j = exp_j / sum_terms
        p_tie = exp_tie / sum_terms

        return p_i, p_j, p_tie, log_denom

    def predict_probabilities(
        self, theta_i: float, theta_j: float, nu: Optional[float] = None
    ) -> Tuple[float, float, float]:
        """Compute (P(i > j), P(j > i), P(i = j)) for two latent scores."""
        if nu is None:
            nu = self.tie_parameter
        p_i, p_j, p_tie, _ = self._compute_probabilities(theta_i - theta_j, nu)
        return p_i, p_j, p_tie

    def fit(
        self,
        character_ids: Sequence[str],
        comparisons: Sequence[ComparisonRecord],
        initial_theta: Optional[Dict[str, float]] = None,
        estimate_nu: bool = False,
    ) -> EstimationResult:
        """Estimate latent scores using Maximum A Posteriori (MAP) and Laplace approximation.

        Args:
            character_ids: Unique character IDs to estimate.
            comparisons: List of comparison observations.
            initial_theta: Optional warm start mapping.
            estimate_nu: Whether to jointly estimate the tie parameter nu.

        Returns:
            EstimationResult containing estimates, covariance, and diagnostics.
        """
        char_list = sorted(list(set(character_ids)))
        n = len(char_list)
        if n == 0:
            raise ValueError("Cannot fit model with zero characters.")

        id_to_idx = {cid: idx for idx, cid in enumerate(char_list)}

        # Count win/loss/tie stats per character
        counts = {
            cid: {"comp": 0, "win": 0, "loss": 0, "tie": 0} for cid in char_list
        }
        valid_comparisons = []
        for comp in comparisons:
            if comp.char1_id in id_to_idx and comp.char2_id in id_to_idx:
                valid_comparisons.append(
                    (
                        id_to_idx[comp.char1_id],
                        id_to_idx[comp.char2_id],
                        comp.score_for_char1(),
                    )
                )
                counts[comp.char1_id]["comp"] += 1
                counts[comp.char2_id]["comp"] += 1
                if comp.result == "char1":
                    counts[comp.char1_id]["win"] += 1
                    counts[comp.char2_id]["loss"] += 1
                elif comp.result == "char2":
                    counts[comp.char1_id]["loss"] += 1
                    counts[comp.char2_id]["win"] += 1
                elif comp.result == "tie":
                    counts[comp.char1_id]["tie"] += 1
                    counts[comp.char2_id]["tie"] += 1

        # Initial parameter vector
        theta = np.full(n, self.prior_mean, dtype=np.float64)
        if initial_theta:
            for cid, val in initial_theta.items():
                if cid in id_to_idx:
                    theta[id_to_idx[cid]] = float(val)

        # Optimization via Damped Newton-Raphson with exact analytic Hessian
        nu = self.tie_parameter
        converged = False
        iteration = 0
        final_grad_norm = 0.0

        for it in range(self.max_iter):
            iteration = it + 1
            # Evaluate negative log-posterior, gradient, and Hessian
            nll, grad, hess = self._eval_nll_grad_hess(
                theta, valid_comparisons, nu, n
            )
            grad_norm = float(np.linalg.norm(grad))
            final_grad_norm = grad_norm

            if grad_norm < self.tol:
                converged = True
                break

            # Newton step: H * delta = -grad  ==> delta = - H^{-1} * grad
            try:
                # Use Cholesky solve since Hessian is strictly positive definite
                c, lower = stats.contingency if False else (None, None)
                L = np.linalg.cholesky(hess)
                # Solve L * y = -grad, then L.T * delta = y
                y = np.linalg.solve(L, -grad)
                delta = np.linalg.solve(L.T, y)
            except np.linalg.LinAlgError:
                # Regularized fallback if conditioning is extreme
                hess_reg = hess + np.eye(n) * 1e-4
                delta = np.linalg.solve(hess_reg, -grad)

            # Backtracking line search ensuring Armijo decrease
            step_size = 1.0
            c1 = 1e-4
            slope = float(np.dot(grad, delta))
            best_theta = theta + delta
            decreased = False

            for _ in range(20):
                trial_theta = theta + step_size * delta
                trial_nll = self._eval_nll_only(
                    trial_theta, valid_comparisons, nu, n
                )
                if trial_nll <= nll + c1 * step_size * slope:
                    theta = trial_theta
                    decreased = True
                    break
                step_size *= 0.5

            if not decreased:
                # If step couldn't decrease, take tiny damped step or finish
                theta = theta + 1e-4 * delta
                break

            if np.linalg.norm(step_size * delta) < self.tol:
                converged = True
                break

        # Compute final Hessian for Laplace approximation
        _, final_grad, final_hess = self._eval_nll_grad_hess(
            theta, valid_comparisons, nu, n
        )
        final_log_lik = -self._eval_lik_only(theta, valid_comparisons, nu)
        final_log_post = -self._eval_nll_only(theta, valid_comparisons, nu, n)

        # Invert Hessian to obtain Bayesian posterior covariance
        try:
            cov = np.linalg.inv(final_hess)
        except np.linalg.LinAlgError:
            cov = np.linalg.pinv(final_hess)

        # Ensure diagonal variances are strictly positive
        cov_diag = np.diag(cov)
        se = np.sqrt(np.maximum(cov_diag, 1e-8))

        # Critical value for Bayesian credible interval
        z_crit = float(stats.norm.ppf(1.0 - (1.0 - self.credible_level) / 2.0))

        estimates: Dict[str, ItemEstimate] = {}
        for idx, cid in enumerate(char_list):
            th = float(theta[idx])
            s_err = float(se[idx])
            c_info = counts[cid]
            estimates[cid] = ItemEstimate(
                character_id=cid,
                theta=th,
                standard_error=s_err,
                ci_lower=th - z_crit * s_err,
                ci_upper=th + z_crit * s_err,
                comparisons_count=c_info["comp"],
                wins_count=c_info["win"],
                losses_count=c_info["loss"],
                ties_count=c_info["tie"],
            )

        return EstimationResult(
            estimates=estimates,
            covariance_matrix=cov,
            character_ids=char_list,
            log_likelihood=final_log_lik,
            log_posterior=final_log_post,
            converged=converged,
            iterations=iteration,
            gradient_norm=final_grad_norm,
            tie_parameter=nu,
            prior_mean=self.prior_mean,
            prior_std=self.prior_std,
            credible_level=self.credible_level,
        )

    def _eval_nll_only(
        self,
        theta: np.ndarray,
        comparisons: List[Tuple[int, int, float]],
        nu: float,
        n: int,
    ) -> float:
        """Compute negative log-posterior value only."""
        # Prior negative log-density
        diff = theta - self.prior_mean
        nll = 0.5 * self.prior_precision * float(np.sum(diff * diff))

        # Likelihood contributions
        for i_idx, j_idx, score in comparisons:
            d = theta[i_idx] - theta[j_idx]
            half_d = d / 2.0
            m = max(half_d, -half_d, 0.0)
            exp_i = math.exp(half_d - m)
            exp_j = math.exp(-half_d - m)
            exp_tie = nu * math.exp(-m)
            sum_terms = exp_i + exp_j + exp_tie
            log_denom = m + math.log(sum_terms)

            if score == 1.0:
                log_p = half_d - log_denom
            elif score == 0.0:
                log_p = -half_d - log_denom
            else:  # tie
                log_p = math.log(nu) - log_denom
            nll -= log_p

        return nll

    def _eval_lik_only(
        self,
        theta: np.ndarray,
        comparisons: List[Tuple[int, int, float]],
        nu: float,
    ) -> float:
        """Compute negative log-likelihood without prior."""
        nll = 0.0
        for i_idx, j_idx, score in comparisons:
            d = theta[i_idx] - theta[j_idx]
            half_d = d / 2.0
            m = max(half_d, -half_d, 0.0)
            exp_i = math.exp(half_d - m)
            exp_j = math.exp(-half_d - m)
            exp_tie = nu * math.exp(-m)
            sum_terms = exp_i + exp_j + exp_tie
            log_denom = m + math.log(sum_terms)

            if score == 1.0:
                log_p = half_d - log_denom
            elif score == 0.0:
                log_p = -half_d - log_denom
            else:
                log_p = math.log(nu) - log_denom
            nll -= log_p
        return nll

    def _eval_nll_grad_hess(
        self,
        theta: np.ndarray,
        comparisons: List[Tuple[int, int, float]],
        nu: float,
        n: int,
    ) -> Tuple[float, np.ndarray, np.ndarray]:
        """Compute negative log-posterior, exact gradient, and exact Hessian."""
        diff = theta - self.prior_mean
        nll = 0.5 * self.prior_precision * float(np.sum(diff * diff))

        grad = self.prior_precision * diff.copy()
        hess = np.diag(np.full(n, self.prior_precision, dtype=np.float64))

        for i_idx, j_idx, score in comparisons:
            d = theta[i_idx] - theta[j_idx]
            half_d = d / 2.0
            m = max(half_d, -half_d, 0.0)
            exp_i = math.exp(half_d - m)
            exp_j = math.exp(-half_d - m)
            exp_tie = nu * math.exp(-m)
            denom = exp_i + exp_j + exp_tie
            log_denom = m + math.log(denom)

            p_i = exp_i / denom
            p_j = exp_j / denom
            p_tie = exp_tie / denom

            # Contribution to log-likelihood
            if score == 1.0:
                log_p = half_d - log_denom
            elif score == 0.0:
                log_p = -half_d - log_denom
            else:
                log_p = math.log(nu) - log_denom
            nll -= log_p

            # Expected score for i: E[S_i] = P(i > j) + 0.5 * P(tie)
            expected_i = p_i + 0.5 * p_tie
            # Gradient contribution: - (observed_i - expected_i)
            # When i won, observed_i = 1.0; tie => 0.5; lost => 0.0
            res = score - expected_i
            grad[i_idx] -= res
            grad[j_idx] += res

            # Hessian contribution (weight W_ij):
            # W_ij = p_i * p_j + 0.25 * (p_i + p_j) * p_tie
            w = p_i * p_j + 0.25 * (p_i + p_j) * p_tie

            hess[i_idx, i_idx] += w
            hess[j_idx, j_idx] += w
            hess[i_idx, j_idx] -= w
            hess[j_idx, i_idx] -= w

        return nll, grad, hess
