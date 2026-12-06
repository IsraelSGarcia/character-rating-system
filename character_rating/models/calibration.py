"""Rating calibration module transforming latent preference theta into 0-10 scale.

Implements:
  R_i = 10 / (1 + exp(-a * (theta_i - b)))
Supports fixed parameters, anchor points, reference characters, and exact
monotone propagation of Bayesian credible intervals.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple, Union

from character_rating.config import AnchorPoint, CalibrationMode, ReferenceCharacter


@dataclass
class CalibratedRating:
    """Calibrated rating with exact credible interval and display precision."""

    rating: float
    display_rating: float
    ci_lower: float
    ci_upper: float
    uncertainty_margin: float
    theta: float
    is_provisional: bool  # True if character has fewer comparisons than threshold


class RatingCalibrator:
    """Transforms latent preferences to 0-10 ratings using calibrated logistic mapping."""

    def __init__(
        self,
        a: float = 1.0,
        b: float = 0.0,
        precision: int = 1,
        min_comparisons: int = 3,
        rating_min: float = 0.0,
        rating_max: float = 10.0,
        curve_type: str = "logistic",
        spline_anchors: Optional[List[AnchorPoint]] = None,
        spline_derivatives: Optional[List[float]] = None,
        spline_lower_tail: Optional[Tuple[float, float]] = None,
        spline_upper_tail: Optional[Tuple[float, float]] = None,
    ) -> None:
        if a <= 0:
            raise ValueError(f"Slope 'a' must be positive, got {a}")
        self.a = float(a)
        self.b = float(b)
        self.precision = int(precision)
        self.min_comparisons = int(min_comparisons)
        self.rating_min = float(rating_min)
        self.rating_max = float(rating_max)
        self.curve_type = curve_type if curve_type in ("logistic", "monotone_spline") else "logistic"
        self.fit_r_squared: Optional[float] = None
        self.spline_anchors: Optional[List[AnchorPoint]] = spline_anchors
        self.spline_derivatives: Optional[List[float]] = spline_derivatives
        self.spline_lower_tail: Optional[Tuple[float, float]] = spline_lower_tail
        self.spline_upper_tail: Optional[Tuple[float, float]] = spline_upper_tail

    @staticmethod
    def logit(p: float) -> float:
        """Compute standard logit ln(p / (1 - p))."""
        if not (0.0 < p < 1.0):
            raise ValueError(f"p must be strictly between 0 and 1, got {p}")
        return math.log(p / (1.0 - p))

    @classmethod
    def fit_from_anchors(
        cls,
        anchor1: Union[AnchorPoint, Sequence[AnchorPoint]],
        anchor2: Optional[AnchorPoint] = None,
        precision: int = 1,
        min_comparisons: int = 3,
        curve_type: str = "logistic",
    ) -> "RatingCalibrator":
        """Solve or regress for a and b from two or more target anchor points (theta_i, R_i).

        - curve_type == "logistic":
          Fits a standard logistic sigmoid (analytical for N=2, OLS regression for N>2).
        - curve_type == "monotone_spline":
          Fits a Piecewise Cubic Hermite Interpolating Polynomial (PCHIP) passing
          exactly through all anchor points, with C^1 continuous sigmoid tails.
        """
        if isinstance(anchor1, (list, tuple)):
            anchors = list(anchor1)
        elif anchor2 is not None:
            anchors = [anchor1, anchor2]
        else:
            raise ValueError("Must provide either a list of anchors or at least two anchor points.")

        if len(anchors) < 2:
            raise ValueError(f"At least 2 anchor points are required, got {len(anchors)}.")

        for i, ap in enumerate(anchors):
            if not (0.0 < ap.rating < 10.0):
                raise ValueError(
                    f"Anchor point #{i + 1} rating must be strictly between 0 and 10, got {ap.rating}"
                )

        # Sort anchors ascending by theta
        sorted_anchors = sorted(anchors, key=lambda ap: ap.theta)
        n = len(sorted_anchors)

        # Check for distinct thetas
        for i in range(n - 1):
            if math.isclose(sorted_anchors[i].theta, sorted_anchors[i + 1].theta, abs_tol=1e-7):
                raise ValueError("Anchor thetas must not all be identical.")

        if curve_type == "monotone_spline":
            # For exact monotone spline, check that target ratings strictly follow theta ordering
            for i in range(n - 1):
                if sorted_anchors[i + 1].rating <= sorted_anchors[i].rating:
                    raise ValueError(
                        "Target ratings contradict comparison preferences: higher preference scores must strictly map to higher target ratings for an exact monotone spline."
                    )

            # Calculate PCHIP derivative tangents
            h = [sorted_anchors[i + 1].theta - sorted_anchors[i].theta for i in range(n - 1)]
            deltas = [(sorted_anchors[i + 1].rating - sorted_anchors[i].rating) / h[i] for i in range(n - 1)]
            d = [0.0] * n

            if n == 2:
                d[0] = d[1] = deltas[0]
            else:
                for i in range(1, n - 1):
                    d[i] = 3.0 * deltas[i - 1] * deltas[i] / (max(deltas[i - 1], deltas[i]) + 2.0 * min(deltas[i - 1], deltas[i]))
                d0_raw = ((2.0 * h[0] + h[1]) * deltas[0] - h[0] * deltas[1]) / (h[0] + h[1])
                d[0] = max(1e-4, min(3.0 * deltas[0], d0_raw if d0_raw > 0 else deltas[0]))
                dn_raw = ((2.0 * h[-1] + h[-2]) * deltas[-1] - h[-1] * deltas[-2]) / (h[-1] + h[-2])
                d[-1] = max(1e-4, min(3.0 * deltas[-1], dn_raw if dn_raw > 0 else deltas[-1]))

            # Asymptotic logistic tails: match R and R' at extremes
            r0 = sorted_anchors[0].rating
            rn = sorted_anchors[-1].rating
            a_L = max(1e-4, 10.0 * d[0] / (r0 * (10.0 - r0)))
            b_L = sorted_anchors[0].theta - (1.0 / a_L) * cls.logit(r0 / 10.0)

            a_R = max(1e-4, 10.0 * d[-1] / (rn * (10.0 - rn)))
            b_R = sorted_anchors[-1].theta - (1.0 / a_R) * cls.logit(rn / 10.0)

            calibrator = cls(
                a=(a_L + a_R) / 2.0,
                b=(b_L + b_R) / 2.0,
                precision=precision,
                min_comparisons=min_comparisons,
                curve_type="monotone_spline",
                spline_anchors=sorted_anchors,
                spline_derivatives=d,
                spline_lower_tail=(a_L, b_L),
                spline_upper_tail=(a_R, b_R),
            )
            calibrator.fit_r_squared = 1.0
            return calibrator

        # Otherwise, fit standard smooth Logistic Sigmoid
        ys: List[float] = []
        thetas: List[float] = []
        for ap in sorted_anchors:
            p = min(max(ap.rating / 10.0, 1e-9), 1.0 - 1e-9)
            ys.append(cls.logit(p))
            thetas.append(float(ap.theta))

        theta_bar = sum(thetas) / n
        y_bar = sum(ys) / n

        s_theta_theta = sum((th - theta_bar) ** 2 for th in thetas)
        s_theta_y = sum((th - theta_bar) * (y - y_bar) for th, y in zip(thetas, ys))

        if s_theta_theta < 1e-7:
            raise ValueError("Anchor thetas must not all be identical.")

        a = s_theta_y / s_theta_theta
        if a <= 0:
            raise ValueError(
                "Target ratings contradict comparison preferences: fitted slope 'a' must be positive. Ensure higher preference scores generally map to higher target ratings."
            )

        c = y_bar - a * theta_bar
        b = -c / a

        ss_tot = sum((y - y_bar) ** 2 for y in ys)
        ss_res = sum((y - (a * th + c)) ** 2 for th, y in zip(thetas, ys))
        r_squared = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-9 else 1.0

        calibrator = cls(
            a=a,
            b=b,
            precision=precision,
            min_comparisons=min_comparisons,
            curve_type="logistic",
        )
        calibrator.fit_r_squared = max(0.0, min(1.0, r_squared))
        return calibrator

    @classmethod
    def fit_from_reference_characters(
        cls,
        ref1: Union[ReferenceCharacter, Sequence[ReferenceCharacter]],
        ref2_or_estimates: Union[ReferenceCharacter, Dict[str, float]],
        estimates: Optional[Dict[str, float]] = None,
        precision: int = 1,
        min_comparisons: int = 3,
        curve_type: str = "logistic",
    ) -> "RatingCalibrator":
        """Derive parameters from two or more reference characters with target ratings."""
        if isinstance(ref1, (list, tuple)):
            refs = list(ref1)
            est_dict = ref2_or_estimates if isinstance(ref2_or_estimates, dict) else (estimates or {})
        elif isinstance(ref2_or_estimates, ReferenceCharacter):
            refs = [ref1, ref2_or_estimates]
            est_dict = estimates or {}
        else:
            raise ValueError("Invalid reference character arguments.")

        if len(refs) < 2:
            raise ValueError(f"At least 2 reference characters are required, got {len(refs)}.")

        anchors: List[AnchorPoint] = []
        for rc in refs:
            if rc.character_id not in est_dict:
                raise KeyError(
                    f"Reference character '{rc.character_id}' not found in estimates."
                )
            theta = est_dict[rc.character_id]
            anchors.append(AnchorPoint(theta=theta, rating=rc.target_rating))

        return cls.fit_from_anchors(
            anchors,
            precision=precision,
            min_comparisons=min_comparisons,
            curve_type=curve_type,
        )

    def _logistic_eval(self, theta: float) -> float:
        """Apply logistic transformation R = 10 / (1 + exp(-a * (theta - b)))."""
        z = -self.a * (theta - self.b)
        if z > 100.0:
            return self.rating_min
        if z < -100.0:
            return self.rating_max
        return 10.0 / (1.0 + math.exp(z))

    def _logistic_inverse(self, rating: float) -> float:
        """Inverse logistic transformation: theta = b + (1 / a) * logit(R / 10)."""
        clamped_r = min(max(rating, 1e-4), 10.0 - 1e-4)
        p = clamped_r / 10.0
        return self.b + (1.0 / self.a) * self.logit(p)

    def _spline_eval(self, theta: float) -> float:
        """Evaluate exact Monotone Spline (PCHIP) with asymptotic sigmoid tails."""
        anchors = self.spline_anchors
        if not anchors or len(anchors) < 2:
            return self._logistic_eval(theta)

        # Lower tail: theta <= theta_0
        if theta <= anchors[0].theta:
            a_L, b_L = self.spline_lower_tail
            z = -a_L * (theta - b_L)
            if z > 100.0:
                return self.rating_min
            if z < -100.0:
                return self.rating_max
            return 10.0 / (1.0 + math.exp(z))

        # Upper tail: theta >= theta_{n-1}
        if theta >= anchors[-1].theta:
            a_R, b_R = self.spline_upper_tail
            z = -a_R * (theta - b_R)
            if z > 100.0:
                return self.rating_min
            if z < -100.0:
                return self.rating_max
            return 10.0 / (1.0 + math.exp(z))

        # Internal spline segments: find interval i where anchors[i].theta <= theta <= anchors[i+1].theta
        n = len(anchors)
        idx = 0
        for i in range(n - 1):
            if anchors[i].theta <= theta <= anchors[i + 1].theta:
                idx = i
                break

        x0 = anchors[idx].theta
        x1 = anchors[idx + 1].theta
        y0 = anchors[idx].rating
        y1 = anchors[idx + 1].rating
        d0 = self.spline_derivatives[idx]
        d1 = self.spline_derivatives[idx + 1]
        h = x1 - x0

        t = (theta - x0) / h
        h00 = (1.0 + 2.0 * t) * ((1.0 - t) ** 2)
        h10 = t * ((1.0 - t) ** 2)
        h01 = (t ** 2) * (3.0 - 2.0 * t)
        h11 = (t ** 2) * (t - 1.0)

        val = h00 * y0 + h10 * h * d0 + h01 * y1 + h11 * h * d1
        return max(self.rating_min, min(self.rating_max, val))

    def _spline_inverse(self, rating: float) -> float:
        """Inverse transformation for exact Monotone Spline."""
        anchors = self.spline_anchors
        if not anchors or len(anchors) < 2:
            return self._logistic_inverse(rating)

        r = max(1e-4, min(10.0 - 1e-4, rating))

        # Lower tail
        if r <= anchors[0].rating:
            a_L, b_L = self.spline_lower_tail
            p = r / 10.0
            return b_L + (1.0 / a_L) * self.logit(p)

        # Upper tail
        if r >= anchors[-1].rating:
            a_R, b_R = self.spline_upper_tail
            p = r / 10.0
            return b_R + (1.0 / a_R) * self.logit(p)

        # Internal segment
        n = len(anchors)
        idx = 0
        for i in range(n - 1):
            if anchors[i].rating <= r <= anchors[i + 1].rating:
                idx = i
                break

        x0 = anchors[idx].theta
        x1 = anchors[idx + 1].theta
        y0 = anchors[idx].rating
        y1 = anchors[idx + 1].rating
        d0 = self.spline_derivatives[idx]
        d1 = self.spline_derivatives[idx + 1]
        h = x1 - x0

        t_low, t_high = 0.0, 1.0
        t = (r - y0) / (y1 - y0) if (y1 - y0) > 1e-7 else 0.5
        for _ in range(8):
            h00 = (1.0 + 2.0 * t) * ((1.0 - t) ** 2)
            h10 = t * ((1.0 - t) ** 2)
            h01 = (t ** 2) * (3.0 - 2.0 * t)
            h11 = (t ** 2) * (t - 1.0)
            val = h00 * y0 + h10 * h * d0 + h01 * y1 + h11 * h * d1
            err = val - r
            if abs(err) < 1e-8:
                break
            dh00 = 6.0 * t * (t - 1.0)
            dh10 = (1.0 - t) * (1.0 - 3.0 * t)
            dh01 = 6.0 * t * (1.0 - t)
            dh11 = t * (3.0 * t - 2.0)
            val_prime = dh00 * y0 + dh10 * h * d0 + dh01 * y1 + dh11 * h * d1
            if val_prime > 1e-6:
                t = max(t_low, min(t_high, t - err / val_prime))
            else:
                if err > 0:
                    t_high = t
                else:
                    t_low = t
                t = 0.5 * (t_low + t_high)

        return x0 + t * h

    def theta_to_rating(self, theta: float) -> float:
        """Apply transformation (logistic sigmoid or exact monotone spline)."""
        if self.curve_type == "monotone_spline" and self.spline_anchors:
            return self._spline_eval(theta)
        return self._logistic_eval(theta)

    def rating_to_theta(self, rating: float) -> float:
        """Inverse transformation (logistic logit or monotone spline inversion)."""
        if self.curve_type == "monotone_spline" and self.spline_anchors:
            return self._spline_inverse(rating)
        return self._logistic_inverse(rating)

    def calibrate(
        self,
        theta: float,
        ci_lower: float,
        ci_upper: float,
        comparisons_count: int,
    ) -> CalibratedRating:
        """Calibrate a single character estimate with credible intervals.

        Args:
            theta: Latent preference MAP estimate.
            ci_lower: Lower bound of theta credible interval.
            ci_upper: Upper bound of theta credible interval.
            comparisons_count: Total comparisons involving this character.

        Returns:
            CalibratedRating with raw rating, formatted display rating, and CI bounds.
        """
        r_raw = self.theta_to_rating(theta)
        r_ci_low = self.theta_to_rating(ci_lower)
        r_ci_high = self.theta_to_rating(ci_upper)

        # Clamping to [0, 10]
        r_raw = max(self.rating_min, min(self.rating_max, r_raw))
        r_ci_low = max(self.rating_min, min(self.rating_max, r_ci_low))
        r_ci_high = max(self.rating_min, min(self.rating_max, r_ci_high))

        margin = (r_ci_high - r_ci_low) / 2.0
        display_r = round(r_raw, self.precision)

        is_provisional = comparisons_count < self.min_comparisons

        return CalibratedRating(
            rating=r_raw,
            display_rating=display_r,
            ci_lower=r_ci_low,
            ci_upper=r_ci_high,
            uncertainty_margin=margin,
            theta=theta,
            is_provisional=is_provisional,
        )
