"""Unit tests for logistic rating calibration and anchor fitting."""

import math
import pytest

from character_rating.config import AnchorPoint, ReferenceCharacter
from character_rating.models.calibration import RatingCalibrator


def test_standard_logistic_calibration():
    """Verify standard default calibration curve (a=1.0, b=0.0)."""
    calibrator = RatingCalibrator(a=1.0, b=0.0, precision=1, min_comparisons=3)

    # At theta = b = 0.0, rating must be exactly 5.0
    r0 = calibrator.calibrate(theta=0.0, ci_lower=-1.0, ci_upper=1.0, comparisons_count=5)
    assert math.isclose(r0.rating, 5.0, abs_tol=1e-7)
    assert r0.display_rating == 5.0
    assert not r0.is_provisional

    # As theta increases, rating increases monotonically
    r_high = calibrator.calibrate(theta=2.2, ci_lower=1.5, ci_upper=2.9, comparisons_count=4)
    assert r_high.rating > 8.0
    assert r_high.ci_lower < r_high.rating < r_high.ci_upper

    # Monotone inverse transformation
    assert math.isclose(calibrator.rating_to_theta(5.0), 0.0, abs_tol=1e-7)
    assert math.isclose(calibrator.rating_to_theta(r_high.rating), 2.2, abs_tol=1e-5)


def test_fit_from_anchors():
    """Verify analytic fitting of parameters a and b from two target anchor points."""
    # Anchor 1: neutral point theta=0.0 -> Rating=5.0
    # Anchor 2: high tier theta=2.0 -> Rating=9.0
    ap1 = AnchorPoint(theta=0.0, rating=5.0)
    ap2 = AnchorPoint(theta=2.0, rating=9.0)

    calibrator = RatingCalibrator.fit_from_anchors(ap1, ap2, precision=2)

    # Slope must be positive
    assert calibrator.a > 0.0

    # Must reproduce target ratings at the anchor thetas
    r1 = calibrator.theta_to_rating(0.0)
    r2 = calibrator.theta_to_rating(2.0)
    assert math.isclose(r1, 5.0, rel_tol=1e-4)
    assert math.isclose(r2, 9.0, rel_tol=1e-4)


def test_fit_from_reference_characters():
    """Verify parameter calibration from designated reference characters."""
    estimates = {"char_alpha": 1.5, "char_beta": -0.8}
    ref1 = ReferenceCharacter(character_id="char_alpha", target_rating=8.0)
    ref2 = ReferenceCharacter(character_id="char_beta", target_rating=3.0)

    calibrator = RatingCalibrator.fit_from_reference_characters(ref1, ref2, estimates)

    r_alpha = calibrator.theta_to_rating(1.5)
    r_beta = calibrator.theta_to_rating(-0.8)
    assert math.isclose(r_alpha, 8.0, rel_tol=1e-4)
    assert math.isclose(r_beta, 3.0, rel_tol=1e-4)


def test_provisional_rating_threshold():
    """Characters with fewer than min_comparisons must be flagged provisional."""
    calibrator = RatingCalibrator(min_comparisons=5)
    res = calibrator.calibrate(theta=1.0, ci_lower=0.0, ci_upper=2.0, comparisons_count=2)
    assert res.is_provisional is True

    res2 = calibrator.calibrate(theta=1.0, ci_lower=0.0, ci_upper=2.0, comparisons_count=5)
    assert res2.is_provisional is False


def test_fit_from_multiple_anchors():
    """Verify least-squares fitting from 3+ anchor points."""
    # Perfectly consistent points for a=1.0, b=0.0:
    # theta=-2.0 -> R ~ 1.192, theta=0.0 -> R = 5.0, theta=2.0 -> R ~ 8.808
    r_neg2 = 10.0 / (1.0 + math.exp(2.0))
    r_pos2 = 10.0 / (1.0 + math.exp(-2.0))

    anchors = [
        AnchorPoint(theta=-2.0, rating=r_neg2),
        AnchorPoint(theta=0.0, rating=5.0),
        AnchorPoint(theta=2.0, rating=r_pos2),
    ]

    calibrator = RatingCalibrator.fit_from_anchors(anchors, precision=2)
    assert math.isclose(calibrator.a, 1.0, abs_tol=1e-3)
    assert math.isclose(calibrator.b, 0.0, abs_tol=1e-3)
    assert calibrator.fit_r_squared is not None
    assert math.isclose(calibrator.fit_r_squared, 1.0, abs_tol=1e-3)


def test_fit_from_multiple_reference_characters():
    """Verify parameter calibration from 3 or more reference characters."""
    estimates = {"c1": -1.5, "c2": 0.0, "c3": 1.5, "c4": 3.0}
    refs = [
        ReferenceCharacter(character_id="c1", target_rating=2.0),
        ReferenceCharacter(character_id="c2", target_rating=5.0),
        ReferenceCharacter(character_id="c3", target_rating=8.0),
        ReferenceCharacter(character_id="c4", target_rating=9.5),
    ]

    calibrator = RatingCalibrator.fit_from_reference_characters(refs, estimates, precision=2)
    assert calibrator.a > 0.0
    assert calibrator.fit_r_squared is not None
    assert calibrator.fit_r_squared > 0.95


def test_fit_multiple_anchors_errors():
    """Verify validation errors for invalid multi-anchor inputs."""
    # Fewer than 2 anchors
    with pytest.raises(ValueError, match="At least 2"):
        RatingCalibrator.fit_from_anchors([AnchorPoint(theta=0.0, rating=5.0)])

    # Identical thetas
    with pytest.raises(ValueError, match="identical"):
        RatingCalibrator.fit_from_anchors([
            AnchorPoint(theta=1.0, rating=4.0),
            AnchorPoint(theta=1.0, rating=6.0),
            AnchorPoint(theta=1.0, rating=8.0),
        ])

    # Inverted direction (negative slope)
    with pytest.raises(ValueError, match="fitted slope 'a' must be positive"):
        RatingCalibrator.fit_from_anchors([
            AnchorPoint(theta=2.0, rating=2.0),
            AnchorPoint(theta=0.0, rating=5.0),
            AnchorPoint(theta=-2.0, rating=8.0),
        ])


def test_monotone_spline_exact_anchor_hitting():
    """Verify that Monotone Spline (PCHIP) passes through 100% of anchors exactly."""
    anchors = [
        AnchorPoint(theta=-2.0, rating=1.5),
        AnchorPoint(theta=-0.5, rating=4.0),
        AnchorPoint(theta=0.8, rating=7.5),
        AnchorPoint(theta=2.5, rating=9.2),
    ]

    calibrator = RatingCalibrator.fit_from_anchors(
        anchors, precision=2, curve_type="monotone_spline"
    )
    assert calibrator.curve_type == "monotone_spline"
    assert calibrator.fit_r_squared == 1.0

    # Every anchor must be matched with zero residual error
    for ap in anchors:
        r = calibrator.theta_to_rating(ap.theta)
        assert math.isclose(r, ap.rating, abs_tol=1e-5), f"Mismatch at theta={ap.theta}: expected {ap.rating}, got {r}"

    # Strict monotonicity across whole range
    prev_r = 0.0
    for step in range(50):
        th = -5.0 + step * 0.2
        r = calibrator.theta_to_rating(th)
        assert r > prev_r, f"Monotonicity violation at theta={th}: {r} <= {prev_r}"
        assert 0.0 < r < 10.0
        prev_r = r

    # Tail asymptotic behavior
    assert calibrator.theta_to_rating(-50.0) < 0.01
    assert calibrator.theta_to_rating(100.0) > 9.95
    assert calibrator.theta_to_rating(10.0) > ap.rating

    # Inverse transformation accuracy
    for ap in anchors:
        th_recovered = calibrator.rating_to_theta(ap.rating)
        assert math.isclose(th_recovered, ap.theta, abs_tol=1e-4)


def test_monotone_spline_validation_error():
    """Verify error when target ratings contradict score ordering."""
    anchors = [
        AnchorPoint(theta=-1.0, rating=6.0),
        AnchorPoint(theta=1.0, rating=4.0),  # Inverted!
    ]
    with pytest.raises(ValueError, match="strictly map to higher target ratings"):
        RatingCalibrator.fit_from_anchors(anchors, curve_type="monotone_spline")
