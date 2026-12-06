"""Configuration settings and data structures for the Character Rating System.

Defines the system configuration with sensible Bayesian and statistical defaults,
validation logic, and serialization helpers.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class SelectionMethod(str, Enum):
    """Comparison selection algorithm."""

    INFO_GAIN = "info_gain"  # Maximum expected Fisher information / Information gain
    UNCERTAINTY = "uncertainty"  # High marginal uncertainty sampling
    CLOSEST_SCORE = "closest_score"  # Pair characters with close current estimates
    RANDOM = "random"  # Uniform random pairing for baseline exploration


class RepeatPolicy(str, Enum):
    """Policy for repeating pairwise comparisons."""

    ALLOW = "allow"  # Allow repeats freely when informative
    AVOID_RECENT = "avoid_recent"  # Avoid repeating pairs compared within recent window
    DISALLOW = "disallow"  # Never ask for the exact same pair twice


class CalibrationMode(str, Enum):
    """Method used to determine logistic calibration parameters."""

    PARAMETERS = "parameters"  # Direct logistic parameters (a: slope, b: center)
    ANCHOR_POINTS = "anchor_points"  # Two target points (theta1, R1) and (theta2, R2)
    REFERENCE_CHARACTERS = "reference_characters"  # Anchor characters with fixed ratings


@dataclass
class AnchorPoint:
    """A target point linking latent preference score theta to calibrated rating R."""

    theta: float
    rating: float


@dataclass
class ReferenceCharacter:
    """A reference character pinned to a specific target rating."""

    character_id: str
    target_rating: float


@dataclass
class SystemConfig:
    """Master configuration for statistical estimation, calibration, and UI."""

    # Statistical Model & Priors
    prior_mean: float = 0.0
    prior_std: float = 1.0  # Weakly informative prior std: sigma_0 = 1.0
    tie_parameter: float = 1.0  # Davidson tie parameter nu (nu > 0)
    estimate_tie_param: bool = False  # Whether to jointly estimate nu via MAP
    credible_interval_level: float = 0.95  # 95% Bayesian credible interval

    # Optimization & Convergence
    convergence_tol: float = 1e-6
    max_iterations: int = 500

    # Rating Calibration (R = 10 / (1 + exp(-a * (theta - b))))
    calibration_mode: CalibrationMode = CalibrationMode.PARAMETERS
    logistic_a: float = 1.0  # Slope (steepness > 0)
    logistic_b: float = 0.0  # Midpoint center (theta where R = 5.0)
    anchor_points: List[AnchorPoint] = field(
        default_factory=lambda: [
            AnchorPoint(theta=-2.0, rating=1.19),
            AnchorPoint(theta=0.0, rating=5.0),
            AnchorPoint(theta=2.0, rating=8.81),
        ]
    )
    reference_characters: List[ReferenceCharacter] = field(default_factory=list)
    calibration_curve_type: str = "logistic"  # "logistic" or "monotone_spline"
    rating_precision: int = 1  # Number of decimals in exported rating (e.g. 8.7)
    rating_min: float = 0.0
    rating_max: float = 10.0

    # Rating Presentation & Export
    min_comparisons_for_rating: int = 3  # Minimum comparisons before assigning Rating attribute
    group_config_rating_active: bool = True  # Whether Rating groupConfig is active by default
    blind_mode_default: bool = True  # Hide current ratings during comparisons by default

    # Active Learning & Selection
    selection_method: SelectionMethod = SelectionMethod.INFO_GAIN
    repeat_policy: RepeatPolicy = RepeatPolicy.AVOID_RECENT
    repeat_cooldown: int = 10  # Number of steps before a pair may be repeated in avoid_recent mode
    exploration_ratio: float = 0.15  # Probability of choosing an uncompared / random pair

    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary."""
        data = asdict(self)
        data["selection_method"] = self.selection_method.value
        data["repeat_policy"] = self.repeat_policy.value
        data["calibration_mode"] = self.calibration_mode.value
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SystemConfig":
        """Construct configuration from dictionary with type safety."""
        cleaned = dict(data)
        if "selection_method" in cleaned and isinstance(cleaned["selection_method"], str):
            cleaned["selection_method"] = SelectionMethod(cleaned["selection_method"])
        if "repeat_policy" in cleaned and isinstance(cleaned["repeat_policy"], str):
            cleaned["repeat_policy"] = RepeatPolicy(cleaned["repeat_policy"])
        if "calibration_mode" in cleaned and isinstance(cleaned["calibration_mode"], str):
            cleaned["calibration_mode"] = CalibrationMode(cleaned["calibration_mode"])
        if "anchor_points" in cleaned:
            cleaned["anchor_points"] = [
                AnchorPoint(**ap) if isinstance(ap, dict) else ap
                for ap in cleaned["anchor_points"]
            ]
        if "reference_characters" in cleaned:
            cleaned["reference_characters"] = [
                ReferenceCharacter(**rc) if isinstance(rc, dict) else rc
                for rc in cleaned["reference_characters"]
            ]
        return cls(**cleaned)

    def validate(self) -> None:
        """Validate configuration parameters, raising ValueError on invalid values."""
        if self.prior_std <= 0:
            raise ValueError(f"prior_std must be positive, got {self.prior_std}")
        if self.tie_parameter <= 0:
            raise ValueError(f"tie_parameter must be positive, got {self.tie_parameter}")
        if not (0.5 < self.credible_interval_level < 1.0):
            raise ValueError(
                f"credible_interval_level must be in (0.5, 1.0), got {self.credible_interval_level}"
            )
        if self.logistic_a <= 0:
            raise ValueError(f"logistic_a must be positive, got {self.logistic_a}")
        if self.calibration_curve_type not in ("logistic", "monotone_spline"):
            raise ValueError(
                f"calibration_curve_type must be 'logistic' or 'monotone_spline', got {self.calibration_curve_type}"
            )
        if self.rating_precision < 0 or self.rating_precision > 6:
            raise ValueError(
                f"rating_precision must be between 0 and 6, got {self.rating_precision}"
            )
        if self.min_comparisons_for_rating < 0:
            raise ValueError("min_comparisons_for_rating cannot be negative")
        for ap in self.anchor_points:
            if not (0.0 < ap.rating < 10.0):
                raise ValueError(
                    f"Anchor point rating must be strictly between 0 and 10, got {ap.rating}"
                )
        for rc in self.reference_characters:
            if not (0.0 < rc.target_rating < 10.0):
                raise ValueError(
                    f"Reference character target rating must be strictly between 0 and 10, got {rc.target_rating}"
                )
        if self.convergence_tol <= 0:
            raise ValueError("convergence_tol must be positive")
        if self.max_iterations <= 0:
            raise ValueError("max_iterations must be positive")
