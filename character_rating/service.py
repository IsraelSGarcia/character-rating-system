"""Central application service coordinating estimation, storage, calibration, and UI state."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

from character_rating.config import (
    AnchorPoint,
    CalibrationMode,
    ReferenceCharacter,
    SystemConfig,
)
from character_rating.image_search import (
    find_best_anime_image,
    find_best_character_image,
    search_anime_images,
    search_character_images,
)
from character_rating.mal_import import (
    DEFAULT_INITIAL_ACTIVE_COUNT,
    convert_mal_xml_to_collection,
)
from character_rating.models.adaptive_sampler import AdaptiveSampler, SuggestedPair
from character_rating.models.bradley_terry import (
    BradleyTerryDavidson,
    ComparisonRecord,
    EstimationResult,
    ItemEstimate,
)
from character_rating.models.calibration import CalibratedRating, RatingCalibrator
from character_rating.models.diagnostics import (
    DiagnosticsEngine,
    HeadToHeadStats,
    ModelDiagnostics,
)
from character_rating.storage.archive import SystemArchive
from character_rating.storage.collection_io import CollectionIO, ParsedCollection
from character_rating.storage.database import Database, RatingSnapshot, StoredComparison
from character_rating.storage.image_cache import ImageCache


class RatingService:
    """Master service unifying models, database, calibration, and export workflows."""

    IMAGE_ATTR_KEYS = (
        "Image", "ImageUrl", "image", "imageUrl",
        "Avatar", "avatar", "Photo", "photo", "Picture", "picture",
    )
    ANIME_TYPE_VALUES = frozenset({"tv", "movie", "ova", "special", "tv special", "ona", "music"})
    SEARCH_EXCLUDED_ATTR_KEYS = frozenset({
        "rating", "image", "imageurl", "image_url", "avatar",
        "photo", "picture", "url", "malurl",
    })

    def __init__(
        self,
        db_path: str | Path,
        config: Optional[SystemConfig] = None,
        image_cache_dir: Optional[str | Path] = None,
    ) -> None:
        self.db = Database(db_path)
        self.config = config or self.db.load_config()
        self.sampler = AdaptiveSampler(self.config)
        if image_cache_dir is not None:
            resolved_cache_dir = Path(image_cache_dir)
        else:
            default_prod_db = (Path("data") / "characters.db").resolve()
            resolved_db = Path(db_path).resolve()
            resolved_cache_dir = (
                Path("data") / "cache" / "images"
                if resolved_db == default_prod_db
                else resolved_db.parent / "cache" / "images"
            )
        self.image_cache = ImageCache(cache_dir=resolved_cache_dir)

        # Current cached estimation & calibration state
        self._cached_estimation: Optional[EstimationResult] = None
        self._cached_ratings: Dict[str, CalibratedRating] = {}
        self._load_or_compute_latest_state()

    def _load_or_compute_latest_state(self) -> None:
        """Load state from latest snapshot if available; otherwise compute if data exists."""
        latest_snap = self.db.get_latest_snapshot()
        char_ids = self.db.get_character_ids()

        if not char_ids:
            return

        comps = self.db.get_comparison_records_for_model()

        if latest_snap and latest_snap.comparison_count == len(comps):
            # Snapshot is already up-to-date with comparison count
            self._reconstruct_state_from_snapshot(latest_snap, char_ids, comps=comps)
        else:
            # Recompute model and create initial/updated snapshot
            self.recalculate(create_snapshot=True)

    def _reconstruct_state_from_snapshot(
        self,
        snapshot: RatingSnapshot,
        char_ids: List[str],
        comps: Optional[List[ComparisonRecord]] = None,
    ) -> None:
        """Reconstruct in-memory estimation and calibrated ratings from snapshot data."""
        counts_by_id: Optional[Dict[str, Dict[str, int]]] = None
        if comps is not None:
            char_id_set = set(char_ids)
            counts_by_id = {
                cid: {"comp": 0, "win": 0, "loss": 0, "tie": 0} for cid in char_ids
            }
            for comp in comps:
                if comp.char1_id in char_id_set and comp.char2_id in char_id_set:
                    counts_by_id[comp.char1_id]["comp"] += 1
                    counts_by_id[comp.char2_id]["comp"] += 1
                    if comp.result == "char1":
                        counts_by_id[comp.char1_id]["win"] += 1
                        counts_by_id[comp.char2_id]["loss"] += 1
                    elif comp.result == "char2":
                        counts_by_id[comp.char1_id]["loss"] += 1
                        counts_by_id[comp.char2_id]["win"] += 1
                    elif comp.result == "tie":
                        counts_by_id[comp.char1_id]["tie"] += 1
                        counts_by_id[comp.char2_id]["tie"] += 1

        estimates: Dict[str, ItemEstimate] = {}
        for cid in char_ids:
            s_data = snapshot.ratings_data.get(cid)
            c_counts = counts_by_id[cid] if counts_by_id is not None else None
            if s_data:
                th = float(s_data.get("theta", 0.0))
                se = float(s_data.get("standard_error", 1.0))
                low = float(s_data.get("ci_lower", th - 1.96 * se))
                high = float(s_data.get("ci_upper", th + 1.96 * se))
                comp_cnt = c_counts["comp"] if c_counts is not None else int(s_data.get("comparisons_count", 0))
                wins_cnt = c_counts["win"] if c_counts is not None else int(s_data.get("wins_count", 0))
                losses_cnt = c_counts["loss"] if c_counts is not None else int(s_data.get("losses_count", 0))
                ties_cnt = c_counts["tie"] if c_counts is not None else int(s_data.get("ties_count", 0))

                estimates[cid] = ItemEstimate(
                    character_id=cid,
                    theta=th,
                    standard_error=se,
                    ci_lower=low,
                    ci_upper=high,
                    comparisons_count=comp_cnt,
                    wins_count=wins_cnt,
                    losses_count=losses_cnt,
                    ties_count=ties_cnt,
                )
            else:
                estimates[cid] = ItemEstimate(
                    character_id=cid,
                    theta=self.config.prior_mean,
                    standard_error=self.config.prior_std,
                    ci_lower=self.config.prior_mean - 1.96 * self.config.prior_std,
                    ci_upper=self.config.prior_mean + 1.96 * self.config.prior_std,
                    comparisons_count=c_counts["comp"] if c_counts is not None else 0,
                    wins_count=c_counts["win"] if c_counts is not None else 0,
                    losses_count=c_counts["loss"] if c_counts is not None else 0,
                    ties_count=c_counts["tie"] if c_counts is not None else 0,
                )

        import numpy as np
        cov = np.diag([estimates[c].standard_error ** 2 for c in char_ids])

        self._cached_estimation = EstimationResult(
            estimates=estimates,
            covariance_matrix=cov,
            character_ids=char_ids,
            log_likelihood=float(snapshot.convergence_diagnostics.get("log_likelihood", 0.0)),
            log_posterior=float(snapshot.convergence_diagnostics.get("log_posterior", 0.0)),
            converged=bool(snapshot.convergence_diagnostics.get("converged", True)),
            iterations=int(snapshot.convergence_diagnostics.get("iterations", 0)),
            gradient_norm=float(snapshot.convergence_diagnostics.get("gradient_norm", 0.0)),
            tie_parameter=float(snapshot.model_parameters.get("tie_parameter", 1.0)),
            prior_mean=self.config.prior_mean,
            prior_std=self.config.prior_std,
            credible_level=self.config.credible_interval_level,
        )

        # Rebuild active calibrator (respecting reference_characters / anchor_points / monotone_spline)
        calibrator = self._get_active_calibrator(self._cached_estimation, persist_config=False)
        self._cached_ratings = {
            cid: calibrator.calibrate(
                est.theta, est.ci_lower, est.ci_upper, est.comparisons_count
            )
            for cid, est in estimates.items()
        }

    # -------------------------------------------------------------------------
    # Recalculation & Calibration Workflows
    # -------------------------------------------------------------------------

    def recalculate(
        self,
        config_override: Optional[SystemConfig] = None,
        create_snapshot: bool = True,
    ) -> RatingSnapshot:
        """Fit Bayesian Bradley-Terry model and create a versioned snapshot."""
        if config_override:
            self.config = config_override
            self.db.save_config(self.config)
            self.sampler = AdaptiveSampler(self.config)

        char_ids = self.db.get_character_ids()
        comps = self.db.get_comparison_records_for_model()

        if not char_ids:
            empty_snap = self.db.create_snapshot(
                model_name="Bradley-Terry Davidson MAP",
                model_parameters=self.config.to_dict(),
                calibration_parameters={"a": self.config.logistic_a, "b": self.config.logistic_b},
                convergence_diagnostics={"converged": True, "iterations": 0},
                ratings_data={},
            )
            return empty_snap

        # Fit Bradley-Terry Davidson model
        model = BradleyTerryDavidson(
            prior_mean=self.config.prior_mean,
            prior_std=self.config.prior_std,
            tie_parameter=self.config.tie_parameter,
            credible_level=self.config.credible_interval_level,
            tol=self.config.convergence_tol,
            max_iter=self.config.max_iterations,
        )

        initial_theta = None
        if self._cached_estimation and not config_override:
            initial_theta = {
                cid: est.theta for cid, est in self._cached_estimation.estimates.items()
            }

        est_result = model.fit(
            character_ids=char_ids,
            comparisons=comps,
            initial_theta=initial_theta,
            estimate_nu=self.config.estimate_tie_param,
        )
        self._cached_estimation = est_result

        # Fit/update calibrator
        calibrator = self._get_active_calibrator(est_result)

        calibrated_ratings: Dict[str, CalibratedRating] = {}
        ratings_data: Dict[str, Dict[str, Any]] = {}

        for cid, item in est_result.estimates.items():
            cr = calibrator.calibrate(
                theta=item.theta,
                ci_lower=item.ci_lower,
                ci_upper=item.ci_upper,
                comparisons_count=item.comparisons_count,
            )
            calibrated_ratings[cid] = cr

            ratings_data[cid] = {
                "theta": item.theta,
                "standard_error": item.standard_error,
                "ci_lower": item.ci_lower,
                "ci_upper": item.ci_upper,
                "rating": cr.rating,
                "display_rating": cr.display_rating,
                "rating_ci_lower": cr.ci_lower,
                "rating_ci_upper": cr.ci_upper,
                "uncertainty_margin": cr.uncertainty_margin,
                "is_provisional": cr.is_provisional,
                "comparisons_count": item.comparisons_count,
                "wins_count": item.wins_count,
                "losses_count": item.losses_count,
                "ties_count": item.ties_count,
            }

        self._cached_ratings = calibrated_ratings

        diagnostics = {
            "converged": est_result.converged,
            "iterations": est_result.iterations,
            "gradient_norm": est_result.gradient_norm,
            "log_likelihood": est_result.log_likelihood,
            "log_posterior": est_result.log_posterior,
        }

        calib_params = {
            "mode": self.config.calibration_mode.value,
            "logistic_a": calibrator.a,
            "logistic_b": calibrator.b,
            "precision": self.config.rating_precision,
            "min_comparisons": self.config.min_comparisons_for_rating,
        }

        model_params = {
            "prior_mean": self.config.prior_mean,
            "prior_std": self.config.prior_std,
            "tie_parameter": est_result.tie_parameter,
            "credible_interval_level": self.config.credible_interval_level,
            "convergence_tol": self.config.convergence_tol,
            "max_iterations": self.config.max_iterations,
        }

        if create_snapshot:
            snapshot = self.db.create_snapshot(
                model_name="Bradley-Terry Davidson MAP (Laplace)",
                model_parameters=model_params,
                calibration_parameters=calib_params,
                convergence_diagnostics=diagnostics,
                ratings_data=ratings_data,
            )
            return snapshot
        else:
            return RatingSnapshot(
                id="preview",
                version=-1,
                timestamp=datetime.now(timezone.utc).isoformat(),
                comparison_count=len(comps),
                model_name="Bradley-Terry Davidson MAP",
                model_parameters=model_params,
                calibration_parameters=calib_params,
                convergence_diagnostics=diagnostics,
                ratings_data=ratings_data,
            )

    def _get_active_calibrator(
        self,
        estimation_result: EstimationResult,
        persist_config: bool = True,
    ) -> RatingCalibrator:
        """Build calibrator based on active configuration mode."""
        mode = self.config.calibration_mode

        if (
            mode == CalibrationMode.REFERENCE_CHARACTERS
            and len(self.config.reference_characters) >= 2
        ):
            theta_map = {
                cid: item.theta
                for cid, item in estimation_result.estimates.items()
            }
            valid_refs = [
                rc for rc in self.config.reference_characters
                if rc.character_id in theta_map
            ]
            if len(valid_refs) >= 2:
                try:
                    cal = RatingCalibrator.fit_from_reference_characters(
                        valid_refs,
                        theta_map,
                        precision=self.config.rating_precision,
                        min_comparisons=self.config.min_comparisons_for_rating,
                        curve_type=self.config.calibration_curve_type,
                    )
                    self.config.logistic_a = cal.a
                    self.config.logistic_b = cal.b
                    if persist_config:
                        self.db.save_config(self.config)
                    return cal
                except Exception:
                    pass

        elif (
            mode == CalibrationMode.ANCHOR_POINTS
            and len(self.config.anchor_points) >= 2
        ):
            try:
                cal = RatingCalibrator.fit_from_anchors(
                    self.config.anchor_points,
                    precision=self.config.rating_precision,
                    min_comparisons=self.config.min_comparisons_for_rating,
                    curve_type=self.config.calibration_curve_type,
                )
                self.config.logistic_a = cal.a
                self.config.logistic_b = cal.b
                if persist_config:
                    self.db.save_config(self.config)
                return cal
            except Exception:
                pass

        return RatingCalibrator(
            a=self.config.logistic_a,
            b=self.config.logistic_b,
            precision=self.config.rating_precision,
            min_comparisons=self.config.min_comparisons_for_rating,
            curve_type=self.config.calibration_curve_type,
        )

    # -------------------------------------------------------------------------
    # Comparison Queries & Actions
    # -------------------------------------------------------------------------

    def get_next_pair(
        self,
        focus_char_id: Optional[str] = None,
        char1_id: Optional[str] = None,
        char2_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Get character pair for next comparison (targeted, focused, or adaptively selected)."""
        char_ids = self.db.get_character_ids()
        if len(char_ids) < 2:
            return None

        all_pairs = self.db.get_all_comparison_pairs()
        diag: Optional[Dict[str, Any]] = None

        # 1. Custom targeted matchup between two specific characters
        if char1_id and char2_id:
            if char1_id == char2_id or char1_id not in char_ids or char2_id not in char_ids:
                return None
            pair_key = tuple(sorted([char1_id, char2_id]))
            is_repeated = any(tuple(sorted([c1, c2])) == pair_key for c1, c2 in all_pairs)
            times_compared = sum(1 for c1, c2 in all_pairs if tuple(sorted([c1, c2])) == pair_key)
            suggested = SuggestedPair(
                char1_id=char1_id,
                char2_id=char2_id,
                information_score=1.0,
                method_used="targeted_manual",
                is_repeated=is_repeated,
                explanation="Direct user-selected head-to-head matchup.",
                matchup_role="Targeted Duel",
                matchup_reason=f"Direct custom matchup ({times_compared} prior direct matchups)" if times_compared > 0 else "First direct matchup between chosen characters",
            )
        # 2. Spotlight focus on one character
        elif focus_char_id:
            if focus_char_id not in char_ids:
                return None
            suggested = self.sampler.select_focus_pair(
                focus_char_id, char_ids, self._cached_estimation, all_pairs
            )
            if not suggested:
                return None
        # 3. Default adaptive selection
        else:
            diag = self.get_diagnostics()
            stage_key = diag.get("stage", {}).get("stage_key")
            suggested = self.sampler.select_next_pair(
                char_ids, self._cached_estimation, all_pairs, stage_key=stage_key
            )
            if not suggested:
                return None

        # Look up character full details
        chars_by_id = {c["id"]: c for c in self.db.get_characters(active_only=True)}
        char1 = chars_by_id.get(suggested.char1_id)
        char2 = chars_by_id.get(suggested.char2_id)

        if not char1 or not char2:
            return None

        # Character comparison counts and provisional status
        min_comps = self.config.min_comparisons_for_rating
        c1_est = self._cached_estimation.estimates.get(char1["id"]) if self._cached_estimation else None
        c2_est = self._cached_estimation.estimates.get(char2["id"]) if self._cached_estimation else None

        c1_comps = c1_est.comparisons_count if c1_est else 0
        c2_comps = c2_est.comparisons_count if c2_est else 0

        char1["comparisons_count"] = c1_comps
        char1["is_provisional"] = c1_comps < min_comps
        char1["min_comparisons"] = min_comps

        char2["comparisons_count"] = c2_comps
        char2["is_provisional"] = c2_comps < min_comps
        char2["min_comparisons"] = min_comps

        # Determine pair matchup context (respecting explicit roles from focus/targeted modes)
        if suggested.matchup_role:
            matchup_role = suggested.matchup_role
            matchup_reason = suggested.matchup_reason or suggested.explanation
        elif suggested.is_repeated:
            matchup_role = "Validation Repeat"
            matchup_reason = "Re-evaluating pair to verify rating stability and consistency."
        elif c1_comps == 0 or c2_comps == 0:
            unrated = char1["name"] if c1_comps == 0 else char2["name"]
            matchup_role = "Initial Discovery"
            matchup_reason = f"Gathering baseline comparison for unrated character ({unrated})."
        elif char1["is_provisional"] or char2["is_provisional"]:
            prov_char = char1["name"] if char1["is_provisional"] else char2["name"]
            matchup_role = "Baseline Calibration"
            matchup_reason = f"Establishing ratings for provisional character ({prov_char})."
        else:
            matchup_role = "Adaptive Refinement"
            matchup_reason = "Comparing close contenders to maximize Fisher information and sharpen ratings."

        stage_info = (diag.get("stage") or {}) if diag is not None else self.get_comparison_stage()

        # Previous head-to-head records
        h2h = DiagnosticsEngine.compute_head_to_head(
            suggested.char1_id,
            suggested.char2_id,
            self.db.get_comparison_records_for_model(),
            self._cached_estimation,
            self.config.tie_parameter,
        )

        return {
            "char1": char1,
            "char2": char2,
            "char1_rating": (
                self._cached_ratings[char1["id"]].display_rating
                if char1["id"] in self._cached_ratings
                and not self._cached_ratings[char1["id"]].is_provisional
                else None
            ),
            "char2_rating": (
                self._cached_ratings[char2["id"]].display_rating
                if char2["id"] in self._cached_ratings
                and not self._cached_ratings[char2["id"]].is_provisional
                else None
            ),
            "acquisition": {
                "score": suggested.information_score,
                "method": suggested.method_used,
                "is_repeated": suggested.is_repeated,
                "explanation": suggested.explanation,
                "matchup_role": matchup_role,
                "matchup_reason": matchup_reason,
            },
            "stage": stage_info,
            "head_to_head": asdict(h2h),
        }

    def record_comparison(
        self,
        char1_id: str,
        char2_id: str,
        result: str,
        response_time_ms: Optional[int] = None,
        notes: Optional[str] = None,
        recalculate_now: bool = True,
    ) -> Dict[str, Any]:
        """Record comparison response and update model."""
        stored = self.db.record_comparison(
            char1_id=char1_id,
            char2_id=char2_id,
            result=result,
            response_time_ms=response_time_ms,
            notes=notes,
        )
        self.sampler.record_comparison(char1_id, char2_id)

        snapshot_created = None
        if recalculate_now and result != "skip":
            self.recalculate(create_snapshot=False)

        return {
            "comparison": asdict(stored),
            "snapshot_version": snapshot_created,
        }

    def undo_last_comparison(self) -> Optional[Dict[str, Any]]:
        """Undo the most recent comparison and recalculate model."""
        undone = self.db.undo_last_comparison()
        if undone:
            self.recalculate(create_snapshot=True)
            return asdict(undone)
        return None

    def update_comparison(
        self, comparison_id: str, result: str, recalculate_now: bool = True
    ) -> Optional[Dict[str, Any]]:
        """Update an existing comparison's outcome and recalculate ratings."""
        updated = self.db.update_comparison(comparison_id, result)
        if not updated:
            return None
        if recalculate_now:
            self.recalculate(create_snapshot=False)
        return asdict(updated)

    def remove_character(self, character_id: str) -> bool:
        """Remove/deactivate a character, clear its cached image, and recompute ratings."""
        removed = self.db.remove_character(character_id)
        if not removed:
            return False

        self.image_cache.remove_cached_image(character_id)
        # Flush recent history of comparisons involving this character
        self.sampler.recent_history = deque(
            (
                (c1, c2)
                for c1, c2 in self.sampler.recent_history
                if c1 != character_id and c2 != character_id
            ),
            maxlen=self.config.repeat_cooldown,
        )
        # Recompute ratings on remaining characters and create fresh snapshot
        self.recalculate(create_snapshot=True)
        return True

    def reset_character_comparisons(self, character_id: str) -> int:
        """Reset all comparisons involving a specific character and recompute ratings."""
        deleted_count = self.db.reset_character_comparisons(character_id)
        # Flush recent history of comparisons involving this character
        self.sampler.recent_history = deque(
            (
                (c1, c2)
                for c1, c2 in self.sampler.recent_history
                if c1 != character_id and c2 != character_id
            ),
            maxlen=self.config.repeat_cooldown,
        )
        # Recompute ratings and create fresh snapshot
        self.recalculate(create_snapshot=True)
        return deleted_count

    @classmethod
    def _is_anime_item(cls, item: Dict[str, Any]) -> bool:
        """Return True if collection item represents an anime entry rather than a character."""
        if str(item.get("id", "")).startswith("mal_"):
            return True
        attrs = item.get("attributes") or {}
        if "MAL_ID" in attrs or "mal_id" in attrs:
            return True
        extra = item.get("extra_fields") or {}
        if "malUrl" in extra or "galleryImages" in extra:
            return True
        item_type = str(attrs.get("Type") or "").strip().lower()
        return item_type in cls.ANIME_TYPE_VALUES and "Series" not in attrs

    @staticmethod
    def _extract_anime_search_params(item: Dict[str, Any]) -> Tuple[Optional[int], Optional[str], Optional[List[str]]]:
        """Extract MAL ID, alternative Romaji title, and cached gallery URLs from an item."""
        attrs = item.get("attributes") or {}
        extra = item.get("extra_fields") or {}
        raw_mal_id = attrs.get("MAL_ID") or attrs.get("mal_id") or extra.get("mal_id")
        if raw_mal_id is None and str(item.get("id", "")).startswith("mal_"):
            raw_mal_id = str(item["id"])[4:]
        mal_id: Optional[int] = None
        if raw_mal_id is not None:
            try:
                mal_id = int(raw_mal_id)
            except (TypeError, ValueError):
                mal_id = None
        alt_title = attrs.get("Romaji") or attrs.get("OriginalTitle")
        gallery_urls = extra.get("galleryImages")
        if not isinstance(gallery_urls, list):
            gallery_urls = None
        return mal_id, str(alt_title) if alt_title else None, gallery_urls

    @classmethod
    def _extract_existing_image_url(cls, item: Dict[str, Any]) -> Optional[str]:
        """Extract first non-empty image URL stored on item attributes."""
        attrs = item.get("attributes") or {}
        for k in cls.IMAGE_ATTR_KEYS:
            v = attrs.get(k)
            if v and str(v).strip():
                return str(v).strip()
        return None

    def update_character_image(
        self, character_id: str, image_url: str
    ) -> Optional[Dict[str, Any]]:
        """Update or set the Image attribute for a character and cache locally."""
        stripped_url = image_url.strip()
        if stripped_url.startswith(("http://", "https://")):
            # Pre-cache local file asynchronously or synchronously
            self.image_cache.cache_image_from_url(character_id, stripped_url)
        return self.db.update_character_attributes(
            character_id, {"Image": stripped_url}
        )

    def search_character_images(
        self, character_id: str, limit: int = 8
    ) -> List[Dict[str, Any]]:
        """Search image candidates for an item (anime-aware or character-aware)."""
        chars_by_id = {c["id"]: c for c in self.db.get_characters(active_only=False)}
        if character_id not in chars_by_id:
            return []
        char = chars_by_id[character_id]
        name = char.get("name", "")
        if self._is_anime_item(char):
            mal_id, alt_title, gallery_urls = self._extract_anime_search_params(char)
            return search_anime_images(
                name,
                mal_id=mal_id,
                alt_title=alt_title,
                gallery_urls=gallery_urls,
                limit=limit,
            )
        series = char.get("attributes", {}).get("Series")
        return search_character_images(name, series=series, limit=limit)

    def _resolve_and_cache_candidate(
        self,
        character_id: str,
        name: str,
        series: Optional[str],
        item: Optional[Dict[str, Any]] = None,
    ) -> Optional[Tuple[Dict[str, Any], str]]:
        """Find the highest-scoring downloadable image candidate, cache it locally, and save its URL."""
        from character_rating.image_search import (
            search_anilist_anime,
            search_anilist_character,
            search_jikan_anime,
            search_jikan_character,
            search_kitsu_character,
            search_wikipedia_images,
        )

        def _try_pool(pool: List[Dict[str, Any]], min_score: float = 0.40) -> Optional[Tuple[Dict[str, Any], str]]:
            for cand in pool:
                if cand.get("score", 0.0) < min_score or not cand.get("url"):
                    continue
                local_url = self.image_cache.cache_image_from_url(character_id, cand["url"])
                if local_url:
                    self.db.update_character_attributes(character_id, {"Image": cand["url"]})
                    return cand, local_url
            return None

        if item and self._is_anime_item(item):
            mal_id, alt_title, gallery_urls = self._extract_anime_search_params(item)
            resolved = _try_pool(
                search_anime_images(
                    name,
                    mal_id=mal_id,
                    alt_title=alt_title,
                    gallery_urls=gallery_urls,
                    limit=10,
                ),
                min_score=0.35,
            )
            if resolved:
                return resolved
            for anime_fallback in (search_anilist_anime, search_jikan_anime):
                resolved = _try_pool(anime_fallback(name, mal_id=mal_id, limit=6), min_score=0.35)
                if resolved:
                    return resolved
            return None

        resolved = _try_pool(search_character_images(name, series=series, limit=12))
        if resolved:
            return resolved

        # If all primary Open Web hits failed to download (403/404/invalid bytes), try fallback providers
        for fallback_fn in (
            search_wikipedia_images,
            search_anilist_character,
            search_jikan_character,
            search_kitsu_character,
        ):
            resolved = _try_pool(fallback_fn(name, series=series, limit=6))
            if resolved:
                return resolved
        return None

    def search_and_set_character_image(
        self, character_id: str, auto_apply: bool = True
    ) -> Optional[Dict[str, Any]]:
        """Search for best image, cache locally, and optionally apply it to the item."""
        chars_by_id = {c["id"]: c for c in self.db.get_characters(active_only=False)}
        if character_id not in chars_by_id:
            return None
        char = chars_by_id[character_id]
        name = char.get("name", "")
        series = char.get("attributes", {}).get("Series")
        if auto_apply:
            resolved = self._resolve_and_cache_candidate(character_id, name, series, item=char)
            return resolved[0] if resolved else None
        if self._is_anime_item(char):
            mal_id, alt_title, gallery_urls = self._extract_anime_search_params(char)
            return find_best_anime_image(name, mal_id=mal_id, alt_title=alt_title, gallery_urls=gallery_urls)
        return find_best_character_image(name, series=series)

    def ensure_character_image_cached(self, character_id: str) -> Optional[str]:
        """Ensure item has a local cached image, prioritizing pre-supplied Image URLs."""
        # 1. If already locally cached, return local URL
        cached_url = self.image_cache.get_cached_url(character_id)
        if cached_url:
            return cached_url

        chars_by_id = {c["id"]: c for c in self.db.get_characters(active_only=False)}
        if character_id not in chars_by_id:
            return None
        char = chars_by_id[character_id]
        name = char.get("name", "")
        series = char.get("attributes", {}).get("Series")

        # 2. If item already supplies a direct remote Image URL (e.g. MAL cover), cache it directly first
        existing_url = self._extract_existing_image_url(char)
        if existing_url and existing_url.startswith(("http://", "https://")):
            local_url = self.image_cache.cache_image_from_url(character_id, existing_url)
            if local_url:
                return local_url

        # 3. Search using multi-candidate engine and try candidates until one caches cleanly
        resolved = self._resolve_and_cache_candidate(character_id, name, series, item=char)
        if resolved:
            return resolved[1]

        return None

    def refresh_all_character_images(self, force: bool = True) -> Dict[str, Any]:
        """Batch search and update active item images sequentially to avoid rate-limit bursts."""
        chars = self.db.get_characters(active_only=True)
        updated: List[Dict[str, Any]] = []

        for c in chars:
            if not force:
                existing = self.image_cache.get_cached_path(c["id"])
                if existing and existing.exists():
                    continue
            name = c.get("name", "")
            series = c.get("attributes", {}).get("Series")
            resolved = self._resolve_and_cache_candidate(c["id"], name, series, item=c)
            if resolved:
                cand = resolved[0]
                updated.append({
                    "id": c["id"],
                    "name": name,
                    "url": cand["url"],
                    "score": cand.get("score"),
                    "source": cand.get("source"),
                })

        return {
            "status": "ok",
            "total_characters": len(chars),
            "updated_count": len(updated),
            "updated_characters": updated,
        }

    def _clear_stale_calibration_refs(self) -> None:
        """Reset calibration reference characters when they no longer exist in the collection."""
        valid_ids = set(self.db.get_character_ids(include_queued=True))
        if not self.config.reference_characters:
            return
        remaining_refs = [
            rc for rc in self.config.reference_characters if rc.character_id in valid_ids
        ]
        if len(remaining_refs) < len(self.config.reference_characters):
            self.config.reference_characters = remaining_refs
            if (
                self.config.calibration_mode == CalibrationMode.REFERENCE_CHARACTERS
                and len(remaining_refs) < 2
            ):
                self.config.calibration_mode = CalibrationMode.PARAMETERS
                self.config.logistic_a = 1.0
                self.config.logistic_b = 0.0
                self.config.calibration_curve_type = "logistic"
            self.db.save_config(self.config)

    def reset_all_data(self) -> Dict[str, Any]:
        """Reset all characters, pairwise comparisons, snapshots, and image caches."""
        self.db.reset_collection_and_history()
        removed_images = self.image_cache.clear_cache()
        self._cached_estimation = None
        self._cached_ratings = {}
        self.sampler = AdaptiveSampler(self.config)
        self._clear_stale_calibration_refs()
        return {
            "status": "ok",
            "message": "All characters, comparisons, snapshots, and cached portraits have been reset.",
            "images_cleared": removed_images,
        }

    def start_background_image_sync(self) -> threading.Thread:
        """Start a daemon thread that pre-fetches and caches images for all characters."""
        thread = threading.Thread(
            target=self._background_image_sync_worker,
            daemon=True,
            name="ImageSyncWorker",
        )
        thread.start()
        return thread

    def _background_image_sync_worker(self) -> None:
        """Background routine resolving missing portraits quietly without user intervention."""
        chars = self.db.get_characters(active_only=True)
        for c in chars:
            try:
                if not self.image_cache.get_cached_path(c["id"]):
                    self.ensure_character_image_cached(c["id"])
                    time.sleep(0.3)
            except Exception as exc:
                logger.debug(f"Background image sync error for {c.get('name')}: {exc}")

    def search_missing_character_images(self) -> Dict[str, Any]:
        """Batch search images for all active characters currently missing one."""
        chars = self.db.get_characters(active_only=True)
        img_keys = {
            "Image", "ImageUrl", "image", "imageUrl",
            "Avatar", "avatar", "Photo", "photo", "Picture", "picture"
        }
        missing = []
        for c in chars:
            attrs = c.get("attributes", {})
            has_img = any(attrs.get(k) and str(attrs[k]).strip() for k in img_keys)
            if not has_img:
                missing.append(c)

        updated: List[Dict[str, Any]] = []
        for c in missing:
            res = self.search_and_set_character_image(c["id"], auto_apply=True)
            if res:
                updated.append({"id": c["id"], "name": c["name"], "url": res["url"]})

        return {
            "total_missing": len(missing),
            "updated_count": len(updated),
            "updated_characters": updated,
        }

    # -------------------------------------------------------------------------
    # Rankings & Detailed Analysis
    # -------------------------------------------------------------------------

    def get_rankings(
        self,
        sort_by: str = "rating",
        reverse: bool = True,
        attribute_filters: Optional[Dict[str, str]] = None,
        search_query: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Retrieve full sortable character rankings with ratings and statistics."""
        chars = self.db.get_characters(active_only=True)
        items: List[Dict[str, Any]] = []

        for c in chars:
            cid = c["id"]
            attrs = c.get("attributes", {})

            # Apply filters
            if search_query:
                q = search_query.lower()
                name_match = q in c["name"].lower()
                attr_match = any(
                    q in str(v).lower()
                    for k, v in attrs.items()
                    if str(k).lower().strip() not in self.SEARCH_EXCLUDED_ATTR_KEYS
                    and not str(v).strip().startswith(("http://", "https://", "data:"))
                )
                if not (name_match or attr_match):
                    continue

            if attribute_filters:
                skip = False
                for k, v in attribute_filters.items():
                    if v and attrs.get(k) != v:
                        skip = True
                        break
                if skip:
                    continue

            est = (
                self._cached_estimation.estimates.get(cid)
                if self._cached_estimation
                else None
            )
            cal = self._cached_ratings.get(cid)

            item = {
                "id": cid,
                "name": c["name"],
                "created_at": c.get("created_at"),
                "updated_at": c.get("updated_at"),
                "attributes": attrs,
                "image_url": self.image_cache.get_cached_url(cid) or attrs.get("Image") or attrs.get("ImageUrl"),
                "raw_score": est.theta if est else 0.0,
                "standard_error": est.standard_error if est else 1.0,
                "theta_ci_lower": est.ci_lower if est else -1.96,
                "theta_ci_upper": est.ci_upper if est else 1.96,
                "rating": cal.rating if cal else 5.0,
                "display_rating": (
                    cal.display_rating
                    if cal and not cal.is_provisional
                    else None
                ),
                "rating_ci_lower": cal.ci_lower if cal else 1.19,
                "rating_ci_upper": cal.ci_upper if cal else 8.81,
                "uncertainty_margin": cal.uncertainty_margin if cal else 3.81,
                "is_provisional": cal.is_provisional if cal else True,
                "comparisons_count": est.comparisons_count if est else 0,
                "wins_count": est.wins_count if est else 0,
                "losses_count": est.losses_count if est else 0,
                "ties_count": est.ties_count if est else 0,
                "win_rate": (
                    round(est.wins_count / max(1, est.comparisons_count), 3)
                    if est
                    else 0.0
                ),
            }
            items.append(item)

        # Sorting
        if sort_by == "rating":
            items.sort(key=lambda x: (not x["is_provisional"], x["rating"]), reverse=reverse)
        elif sort_by == "raw_score":
            items.sort(key=lambda x: x["raw_score"], reverse=reverse)
        elif sort_by == "name":
            items.sort(key=lambda x: x["name"].lower(), reverse=reverse)
        elif sort_by == "comparisons":
            items.sort(key=lambda x: x["comparisons_count"], reverse=reverse)
        elif sort_by == "uncertainty":
            items.sort(key=lambda x: x["uncertainty_margin"], reverse=reverse)

        # Assign ranks
        for idx, item in enumerate(items):
            item["rank"] = idx + 1

        return items

    def get_character_detail(self, character_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve extensive item inspection data, matchups, and rating evolution."""
        all_non_removed = {
            c["id"]: c for c in self.db.get_characters(active_only=True, include_queued=True)
        }
        if character_id not in all_non_removed:
            return None

        char = all_non_removed[character_id]
        chars_by_id = {
            cid: c for cid, c in all_non_removed.items()
            if c.get("pool_status", "active") == "active"
        }
        est = (
            self._cached_estimation.estimates.get(character_id)
            if self._cached_estimation
            else None
        )
        cal = self._cached_ratings.get(character_id)

        # Matchups involving this character
        all_comps = self.db.get_comparison_records_for_model()
        matchups: List[Dict[str, Any]] = []

        for other_id, other_char in chars_by_id.items():
            if other_id == character_id:
                continue
            h2h = DiagnosticsEngine.compute_head_to_head(
                character_id,
                other_id,
                all_comps,
                self._cached_estimation,
                self.config.tie_parameter,
            )
            if h2h.total_matchups > 0 or other_id in self._cached_ratings:
                matchups.append(
                    {
                        "opponent_id": other_id,
                        "opponent_name": other_char["name"],
                        "opponent_rating": (
                            self._cached_ratings[other_id].display_rating
                            if other_id in self._cached_ratings
                            and not self._cached_ratings[other_id].is_provisional
                            else None
                        ),
                        "head_to_head": asdict(h2h),
                    }
                )

        matchups.sort(key=lambda m: m["head_to_head"]["total_matchups"], reverse=True)

        # Rating evolution across snapshots
        evolution = self.db.get_character_evolution(character_id)

        return {
            "character": char,
            "image_url": self.image_cache.get_cached_url(character_id) or char.get("attributes", {}).get("Image"),
            "estimate": asdict(est) if est else None,
            "calibrated": asdict(cal) if cal else None,
            "matchups": matchups,
            "evolution": evolution,
        }

    def get_diagnostics(self) -> Dict[str, Any]:
        """Compute full system diagnostics."""
        char_ids = self.db.get_character_ids()
        comps = self.db.get_comparison_records_for_model()
        skips = self.db.get_skips_count()

        diag = DiagnosticsEngine.compute_diagnostics(
            character_ids=char_ids,
            comparisons=comps,
            skips_count=skips,
            estimation_result=self._cached_estimation,
            calibrated_ratings=self._cached_ratings,
            min_comparisons=self.config.min_comparisons_for_rating,
        )
        res = asdict(diag)
        parsed = self.db.get_parsed_collection()
        res["collection_meta"] = {
            "version": parsed.version,
            "settings": parsed.settings,
            "group_configs": parsed.group_configs,
        }
        res["pool_counts"] = self.db.get_pool_counts()
        res["latest_snapshot_version"] = self.db.get_latest_snapshot_version()
        return res

    def get_comparison_stage(self) -> Dict[str, Any]:
        """Compute the current comparison lifecycle stage and progress metrics."""
        diag = self.get_diagnostics()
        return diag.get("stage") or {}

    # -------------------------------------------------------------------------
    # Gradual Pool Admission (Backlog Queue)
    # -------------------------------------------------------------------------

    def get_pool_status(self, preview_limit: int = 50) -> Dict[str, Any]:
        """Return active/queued pool counts and ordered preview of queued backlog items."""
        counts = self.db.get_pool_counts()
        queued = self.db.get_queued_characters()
        preview = [
            {
                "id": item["id"],
                "name": item["name"],
                "attributes": item.get("attributes", {}),
                "order_index": item.get("order_index", 0),
                "image_url": (
                    self.image_cache.get_cached_url(item["id"])
                    or self._extract_existing_image_url(item)
                ),
            }
            for item in queued[:max(0, int(preview_limit))]
        ]
        return {
            "active_count": counts["active"],
            "queued_count": counts["queued"],
            "removed_count": counts["removed"],
            "total_in_collection": counts["active"] + counts["queued"],
            "next_up": preview,
        }

    def admit_next_items(self, count: int = 10) -> Dict[str, Any]:
        """Promote the next `count` queued items (in priority order) into the active pool."""
        if count <= 0:
            raise ValueError("Admit count must be a positive integer.")
        admitted = self.db.admit_next_items(count)
        if admitted:
            self.recalculate(create_snapshot=True)
            self.start_background_image_sync()
        status = self.get_pool_status()
        return {
            "status": "ok",
            "admitted_count": len(admitted),
            "admitted_items": [{"id": it["id"], "name": it["name"], "attributes": it.get("attributes", {})} for it in admitted],
            "pool_status": status,
        }

    def admit_item(self, character_id: str) -> Optional[Dict[str, Any]]:
        """Promote a specific queued item into the active pool."""
        admitted = self.db.admit_item(character_id)
        if not admitted:
            return None
        self.recalculate(create_snapshot=True)
        self.start_background_image_sync()
        return {
            "status": "ok",
            "item": admitted,
            "pool_status": self.get_pool_status(),
        }

    def queue_item(self, character_id: str) -> bool:
        """Move an active item back into the queued backlog."""
        queued = self.db.queue_item(character_id)
        if not queued:
            return False
        self.recalculate(create_snapshot=True)
        return True

    # -------------------------------------------------------------------------
    # Import / Export
    # -------------------------------------------------------------------------

    def export_collection_json(
        self,
        group_config_rating_active: Optional[bool] = None,
        include_rating_group_config: bool = True,
    ) -> str:
        """Export collection JSON with Rating attribute and groupConfigs."""
        parsed = self.db.get_parsed_collection()

        # Build mapping of character_id -> display_rating (or None if provisional)
        ratings_map: Dict[str, Optional[float]] = {}
        for char in parsed.characters:
            cal = self._cached_ratings.get(char.id)
            if cal and not cal.is_provisional:
                ratings_map[char.id] = cal.display_rating
            else:
                ratings_map[char.id] = None

        return CollectionIO.export_collection(
            parsed_collection=parsed,
            ratings=ratings_map,
            group_config_rating_active=group_config_rating_active,
            include_rating_group_config=include_rating_group_config,
            precision=self.config.rating_precision,
        )

    def import_collection_json(
        self,
        json_content: str | Dict[str, Any],
        replace: bool = False,
        initial_active_count: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Validate, parse, and import collection JSON into database.

        Args:
            json_content: Collection JSON string or dictionary.
            replace: If True, replaces existing characters and comparisons.
                     Defaults to False so importing a new list merges characters
                     without deleting current comparison history or archive ratings.
            initial_active_count: Optional limit on initially active items; remaining
                     items are stored in the queued backlog for gradual admission.
        """
        parsed = CollectionIO.validate_and_parse(json_content)
        if replace:
            self._cached_estimation = None
            self._cached_ratings = {}
            self.sampler = AdaptiveSampler(self.config)

        inserted, updated, warnings = self.db.import_collection(
            parsed,
            replace=replace,
            initial_active_count=initial_active_count,
        )
        if replace:
            self._clear_stale_calibration_refs()
        self.recalculate(create_snapshot=True)
        # Automatically prefetch & cache active item images in the background
        self.start_background_image_sync()
        pool_counts = self.db.get_pool_counts()
        return {
            "characters_inserted": inserted,
            "characters_updated": updated,
            "warnings": warnings,
            "total_active_characters": pool_counts["active"],
            "queued_characters": pool_counts["queued"],
        }

    def import_mal_xml(
        self,
        xml_content: str,
        initial_active_count: Optional[int] = DEFAULT_INITIAL_ACTIVE_COUNT,
        replace: bool = False,
        fetch_missing: bool = True,
        anime_cache_path: Optional[str | Path] = None,
        image_cache_path: Optional[str | Path] = None,
    ) -> Dict[str, Any]:
        """Parse a MyAnimeList XML export, enrich with popularity & MAL covers, and import."""
        collection_dict = convert_mal_xml_to_collection(
            xml_content,
            fetch_missing=fetch_missing,
            anime_cache_path=anime_cache_path,
            image_cache_path=image_cache_path,
        )
        summary = self.import_collection_json(
            collection_dict,
            replace=replace,
            initial_active_count=initial_active_count,
        )
        summary["total_mal_entries"] = len(collection_dict["items"])
        return summary

    def load_sample_characters(
        self,
        count: Optional[int] = None,
        series_filter: Optional[List[str]] = None,
        reset_existing: bool = True,
    ) -> Dict[str, Any]:
        """Load curated anime sample characters (Attack on Titan, Demon Slayer, Jujutsu Kaisen).

        Args:
            count: Number of characters to select (defaults to all).
            series_filter: Optional list of series to include.
            reset_existing: Whether to clear existing characters and duels.

        Returns:
            Summary dictionary with imported count and character metadata.
        """
        from character_rating.sample_data import get_sample_collection

        coll = get_sample_collection(count=count, series_filter=series_filter)

        if reset_existing:
            self.reset_all_data()

        res = self.import_collection_json(coll, replace=reset_existing)
        return {
            "status": "ok",
            "characters_loaded": len(coll["items"]),
            "series": series_filter or ["Attack on Titan", "Demon Slayer", "Jujutsu Kaisen"],
            "import_summary": res,
        }

    def export_system_archive(self) -> str:
        """Export complete historical system archive."""
        return SystemArchive.export_archive(self.db)

    def restore_system_archive(self, archive_json: str) -> Dict[str, Any]:
        """Restore complete system archive."""
        c_count, comp_count, snap_count = SystemArchive.restore_archive(
            self.db, archive_json
        )
        self.config = self.db.load_config()
        self.sampler = AdaptiveSampler(self.config)
        self._cached_estimation = None
        self._cached_ratings = {}
        self._load_or_compute_latest_state()
        return {
            "characters_restored": c_count,
            "comparisons_restored": comp_count,
            "snapshots_restored": snap_count,
        }
