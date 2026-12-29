"""REST API endpoints for the Character Rating System."""

from __future__ import annotations

import json
from typing import Any, Dict

from flask import Blueprint, Response, current_app, jsonify, make_response, request, send_file

from character_rating.config import (
    AnchorPoint,
    CalibrationMode,
    ReferenceCharacter,
    RepeatPolicy,
    SelectionMethod,
    SystemConfig,
)
from character_rating.service import RatingService

api_bp = Blueprint("api", __name__, url_prefix="/api")


def get_service() -> RatingService:
    """Retrieve the initialized RatingService from Flask app context."""
    return current_app.config["RATING_SERVICE"]


@api_bp.route("/next-pair", methods=["GET"])
def get_next_pair():
    """Retrieve the next character pair (adaptive, focused, or targeted matchup)."""
    service = get_service()
    focus_char_id = request.args.get("focus_char_id")
    char1_id = request.args.get("char1_id")
    char2_id = request.args.get("char2_id")

    pair = service.get_next_pair(
        focus_char_id=focus_char_id,
        char1_id=char1_id,
        char2_id=char2_id,
    )
    if not pair:
        return jsonify({"status": "empty", "message": "Fewer than 2 characters available for comparison."}), 200

    # Ensure local image URLs are resolved for immediate offline/low-latency rendering
    c1 = pair["char1"]
    c2 = pair["char2"]
    c1["image_url"] = service.image_cache.get_cached_url(c1["id"]) or c1.get("attributes", {}).get("Image")
    c2["image_url"] = service.image_cache.get_cached_url(c2["id"]) or c2.get("attributes", {}).get("Image")

    return jsonify({"status": "ok", "pair": pair}), 200


@api_bp.route("/comparisons", methods=["POST"])
def record_comparison():
    """Record a pairwise comparison observation."""
    service = get_service()
    data = request.get_json(force=True)

    char1_id = data.get("char1_id")
    char2_id = data.get("char2_id")
    result = data.get("result")
    response_time_ms = data.get("response_time_ms")
    notes = data.get("notes")

    if not char1_id or not char2_id or not result:
        return jsonify({"error": "Missing required fields: char1_id, char2_id, result"}), 400

    try:
        record = service.record_comparison(
            char1_id=char1_id,
            char2_id=char2_id,
            result=result,
            response_time_ms=response_time_ms,
            notes=notes,
            recalculate_now=True,
        )
        return jsonify({"status": "ok", "record": record}), 201
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@api_bp.route("/comparisons/undo", methods=["POST"])
def undo_comparison():
    """Undo the most recent comparison."""
    service = get_service()
    undone = service.undo_last_comparison()
    if not undone:
        return jsonify({"status": "empty", "message": "No comparisons to undo."}), 200
    return jsonify({"status": "ok", "undone": undone}), 200


@api_bp.route("/comparisons/<comparison_id>", methods=["PATCH", "PUT"])
def update_comparison(comparison_id: str):
    """Update the outcome of an existing comparison."""
    service = get_service()
    data = request.get_json(force=True) or {}
    result = data.get("result")
    if not result:
        return jsonify({"error": "Missing required field: result"}), 400

    try:
        updated = service.update_comparison(comparison_id, result, recalculate_now=True)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    if not updated:
        return jsonify({"error": "Comparison not found"}), 404
    return jsonify({"status": "ok", "comparison": updated}), 200


@api_bp.route("/comparisons/history", methods=["GET"])
def get_comparisons_history():
    """Get paginated comparison history."""
    service = get_service()
    limit = int(request.args.get("limit", 50))
    offset = int(request.args.get("offset", 0))
    character_id = request.args.get("character_id") or None
    search_query = request.args.get("q") or None

    comps, total = service.db.get_comparisons_history(
        limit=limit,
        offset=offset,
        character_id=character_id,
        search_query=search_query,
    )
    chars = {c["id"]: c["name"] for c in service.db.get_characters(active_only=False)}

    history = []
    for c in comps:
        history.append({
            "id": c.id,
            "seq": c.seq,
            "char1_id": c.char1_id,
            "char1_name": chars.get(c.char1_id, c.char1_id),
            "char2_id": c.char2_id,
            "char2_name": chars.get(c.char2_id, c.char2_id),
            "result": c.result,
            "winner_id": c.winner_id,
            "winner_name": chars.get(c.winner_id, c.winner_id) if c.winner_id else None,
            "is_tie": c.is_tie,
            "is_skip": c.is_skip,
            "timestamp": c.timestamp,
            "response_time_ms": c.response_time_ms,
            "notes": c.notes,
        })

    return jsonify({"total": total, "history": history, "limit": limit, "offset": offset}), 200


@api_bp.route("/rankings", methods=["GET"])
def get_rankings():
    """Get sorted and filtered character rankings."""
    service = get_service()
    sort_by = request.args.get("sort_by", "rating")
    reverse = request.args.get("reverse", "true").lower() == "true"
    search = request.args.get("q")
    series_filter = request.args.get("series")
    type_filter = request.args.get("type")

    attr_filters = {}
    if series_filter:
        attr_filters["Series"] = series_filter
    if type_filter:
        attr_filters["Type"] = type_filter

    rankings = service.get_rankings(
        sort_by=sort_by,
        reverse=reverse,
        attribute_filters=attr_filters if attr_filters else None,
        search_query=search,
    )
    return jsonify({"rankings": rankings}), 200


@api_bp.route("/characters/<char_id>", methods=["GET", "DELETE"])
def get_character_detail(char_id: str):
    """Get detailed character information or remove character."""
    service = get_service()
    if request.method == "DELETE":
        removed = service.remove_character(char_id)
        if not removed:
            return jsonify({"error": f"Character '{char_id}' not found."}), 404
        return jsonify({"status": "ok", "message": f"Character '{char_id}' removed."}), 200

    detail = service.get_character_detail(char_id)
    if not detail:
        return jsonify({"error": f"Character '{char_id}' not found."}), 404
    return jsonify(detail), 200


@api_bp.route("/characters/<char_id>/reset-comparisons", methods=["POST"])
def reset_character_comparisons(char_id: str):
    """Reset/delete all comparisons for a specific character and recompute ratings."""
    service = get_service()
    # Check if character exists
    detail = service.get_character_detail(char_id)
    if not detail:
        return jsonify({"error": f"Character '{char_id}' not found."}), 404

    deleted_count = service.reset_character_comparisons(char_id)
    return jsonify({
        "status": "ok",
        "message": f"Reset comparisons for '{char_id}'.",
        "deleted_count": deleted_count,
    }), 200


@api_bp.route("/characters/<char_id>/image", methods=["POST"])
def update_character_image(char_id: str):
    """Set or upload an image for a character."""
    service = get_service()
    from pathlib import Path
    import uuid
    from werkzeug.utils import secure_filename

    image_url = None
    if "file" in request.files:
        file = request.files["file"]
        if file and file.filename:
            filename = secure_filename(file.filename)
            ext = Path(filename).suffix.lower()
            if ext not in (".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"):
                return jsonify({"error": "Unsupported image format. Allowed: .png, .jpg, .jpeg, .webp, .svg, .gif"}), 400
            unique_name = f"{char_id}_{uuid.uuid4().hex[:8]}{ext}"
            upload_dir = Path("character_rating/web/static/uploads")
            upload_dir.mkdir(parents=True, exist_ok=True)
            file_path = upload_dir / unique_name
            file.save(str(file_path))
            image_url = f"/static/uploads/{unique_name}"
    else:
        data = request.get_json(silent=True) or {}
        image_url = data.get("image_url") or request.form.get("image_url")

    if not image_url:
        return jsonify({"error": "No image URL or file provided."}), 400

    updated_attrs = service.update_character_image(char_id, image_url)
    if updated_attrs is None:
        return jsonify({"error": f"Character '{char_id}' not found."}), 404

    return jsonify({"status": "ok", "image_url": image_url, "attributes": updated_attrs}), 200


@api_bp.route("/characters/<char_id>/image-file", methods=["GET"])
def get_character_image_file(char_id: str):
    """Serve locally cached character portrait file."""
    service = get_service()
    cached_path = service.image_cache.get_cached_path(char_id)
    if not cached_path or not cached_path.exists():
        # Attempt just-in-time caching
        service.ensure_character_image_cached(char_id)
        cached_path = service.image_cache.get_cached_path(char_id)

    if cached_path and cached_path.exists():
        resp = make_response(send_file(str(cached_path.resolve()), conditional=True))
        mtime = int(cached_path.stat().st_mtime)
        resp.headers["Cache-Control"] = "no-cache, must-revalidate"
        resp.headers["ETag"] = f'"{mtime}"'
        return resp
    transparent_png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06"
        b"\x00\x00\x00\x1f\x15c4\x00\x00\x00\rIDATx\x9cc`\x00\x00\x00\x02\x00\x01H\xaf"
        b"\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    return Response(transparent_png, mimetype="image/png", status=200)


@api_bp.route("/heartbeat", methods=["POST"])
def client_heartbeat():
    """Record tab heartbeat or close event for server watchdog."""
    from character_rating.web.watchdog import watchdog_instance
    data = request.get_json(silent=True) or {}
    tab_id = data.get("tab_id") or "default_tab"
    closing = bool(data.get("closing", False))

    watchdog_instance.record_heartbeat(tab_id=tab_id, closing=closing)
    return jsonify({
        "status": "ok",
        "active_tabs": len(watchdog_instance.active_tabs),
    }), 200


@api_bp.route("/characters/<char_id>/search-image", methods=["GET", "POST"])
def search_character_image(char_id: str):
    """Search images for a character and optionally apply the top candidate."""
    service = get_service()
    data = request.get_json(silent=True) or {}
    auto_apply = data.get("auto_apply", True) if request.method == "POST" else False

    candidates = service.search_character_images(char_id, limit=10)
    best = candidates[0] if candidates else None

    if best and auto_apply:
        service.update_character_image(char_id, best["url"])

    return jsonify({
        "status": "ok" if best else "not_found",
        "applied": bool(best and auto_apply),
        "image_url": best["url"] if best else None,
        "best_match": best,
        "candidates": candidates,
    }), 200


@api_bp.route("/characters/search-missing-images", methods=["POST"])
def search_missing_images():
    """Batch search and assign images for all characters without one."""
    service = get_service()
    try:
        summary = service.search_missing_character_images()
        return jsonify({"status": "ok", "summary": summary}), 200
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@api_bp.route("/characters/refresh-images", methods=["POST"])
def refresh_character_images():
    """Batch search and update character portraits using the best candidate search engine."""
    service = get_service()
    try:
        summary = service.refresh_all_character_images(force=True)
        return jsonify({"status": "ok", "summary": summary}), 200
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@api_bp.route("/reset", methods=["POST"])
def reset_system_data():
    """Reset all characters, pairwise comparisons, snapshots, and image caches."""
    service = get_service()
    try:
        summary = service.reset_all_data()
        return jsonify({"status": "ok", "summary": summary}), 200
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@api_bp.route("/head-to-head", methods=["GET"])
def get_head_to_head():
    """Get predicted and historical head-to-head matchup between two characters."""
    service = get_service()
    c1 = request.args.get("char1")
    c2 = request.args.get("char2")

    if not c1 or not c2:
        return jsonify({"error": "Missing char1 or char2 parameter"}), 400

    from character_rating.models.diagnostics import DiagnosticsEngine
    h2h = DiagnosticsEngine.compute_head_to_head(
        c1,
        c2,
        service.db.get_comparison_records_for_model(),
        service._cached_estimation,
        service.config.tie_parameter,
    )
    from dataclasses import asdict
    return jsonify(asdict(h2h)), 200


@api_bp.route("/diagnostics", methods=["GET"])
def get_diagnostics():
    """Get system diagnostics and distribution metrics."""
    service = get_service()
    diag = service.get_diagnostics()
    return jsonify(diag), 200


@api_bp.route("/comparison-stage", methods=["GET"])
def get_comparison_stage():
    """Get current comparison lifecycle stage and progress metrics."""
    service = get_service()
    stage = service.get_comparison_stage()
    return jsonify({"status": "ok", "stage": stage}), 200


@api_bp.route("/snapshots", methods=["GET"])
def get_snapshots():
    """Get list of versioned calculation snapshots (supports ?summary=true&limit=N)."""
    service = get_service()
    summary = request.args.get("summary", "").lower() in ("1", "true", "yes")
    limit_raw = request.args.get("limit")
    limit = int(limit_raw) if limit_raw and limit_raw.isdigit() else None
    if summary:
        snapshots = service.db.get_snapshot_summaries(limit=limit)
        return jsonify({"snapshots": snapshots}), 200
    snapshots = service.db.get_all_snapshots()
    from dataclasses import asdict
    return jsonify({"snapshots": [asdict(s) for s in snapshots]}), 200


@api_bp.route("/config", methods=["GET"])
def get_config():
    """Get active system configuration."""
    service = get_service()
    return jsonify(service.config.to_dict()), 200


@api_bp.route("/config", methods=["POST"])
def update_config():
    """Update system configuration."""
    service = get_service()
    data = request.get_json(force=True)

    try:
        new_config = SystemConfig.from_dict(data)
        new_config.validate()
        service.config = new_config
        service.db.save_config(new_config)
        service.sampler = AdaptiveSampler(new_config)
        service.recalculate(create_snapshot=True)
        return jsonify({"status": "ok", "config": service.config.to_dict()}), 200
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@api_bp.route("/recalculate", methods=["POST"])
def recalculate():
    """Trigger manual model recalculation and snapshot generation."""
    service = get_service()
    snapshot = service.recalculate(create_snapshot=True)
    from dataclasses import asdict
    return jsonify({"status": "ok", "snapshot": asdict(snapshot)}), 200


@api_bp.route("/calibration", methods=["POST"])
def update_calibration():
    """Update calibration parameters (mode, anchors, or slope/midpoint)."""
    service = get_service()
    data = request.get_json(force=True)

    try:
        mode_str = data.get("mode", service.config.calibration_mode.value)
        service.config.calibration_mode = CalibrationMode(mode_str)

        if "curve_type" in data and data["curve_type"] in ("logistic", "monotone_spline"):
            service.config.calibration_curve_type = data["curve_type"]
        if "rating_precision" in data:
            service.config.rating_precision = int(data["rating_precision"])
        if "min_comparisons" in data:
            service.config.min_comparisons_for_rating = int(data["min_comparisons"])

        if service.config.calibration_mode == CalibrationMode.PARAMETERS:
            if "logistic_a" in data:
                service.config.logistic_a = float(data["logistic_a"])
            if "logistic_b" in data:
                service.config.logistic_b = float(data["logistic_b"])

        elif service.config.calibration_mode == CalibrationMode.REFERENCE_CHARACTERS:
            ref_data = data.get("reference_characters", [])
            if len(ref_data) < 2:
                return jsonify({"error": "Please provide at least 2 reference characters with target ratings."}), 400

            chars_dict = {c["id"]: c["name"] for c in service.db.get_characters(active_only=False)}
            est_map = service._cached_estimation.estimates if service._cached_estimation else {}

            ref_chars: List[ReferenceCharacter] = []
            seen_ids = set()
            thetas: List[float] = []

            for i, item in enumerate(ref_data):
                rc_id = item.get("character_id")
                if not rc_id:
                    return jsonify({"error": f"Please select a character for reference entry #{i + 1}."}), 400
                if rc_id in seen_ids:
                    char_name = chars_dict.get(rc_id, rc_id)
                    return jsonify({"error": f"Character '{char_name}' was selected more than once. All reference characters must be unique."}), 400
                seen_ids.add(rc_id)

                if rc_id not in chars_dict:
                    return jsonify({"error": f"Character ID '{rc_id}' was not found in the database."}), 400

                try:
                    r = float(item.get("target_rating", 5.0))
                except (ValueError, TypeError):
                    return jsonify({"error": f"Invalid target rating for '{chars_dict[rc_id]}'."}), 400

                if not (0.0 < r < 10.0):
                    return jsonify({"error": f"Target rating for '{chars_dict[rc_id]}' must be strictly between 0 and 10, got {r}."}), 400

                ref_chars.append(ReferenceCharacter(character_id=rc_id, target_rating=r))
                th = est_map[rc_id].theta if rc_id in est_map else service.config.prior_mean
                thetas.append(th)

            import math
            if all(math.isclose(t, thetas[0], abs_tol=1e-4) for t in thetas):
                return jsonify({
                    "error": "The selected reference characters currently have identical preference scores. To calibrate using reference characters, they must have distinct scores established through comparisons."
                }), 400

            theta_map = {rc.character_id: thetas[i] for i, rc in enumerate(ref_chars)}

            from character_rating.models.calibration import RatingCalibrator
            try:
                cal = RatingCalibrator.fit_from_reference_characters(
                    ref_chars,
                    theta_map,
                    precision=service.config.rating_precision,
                    min_comparisons=service.config.min_comparisons_for_rating,
                    curve_type=service.config.calibration_curve_type,
                )
            except ValueError as ve:
                return jsonify({"error": str(ve)}), 400

            service.config.logistic_a = cal.a
            service.config.logistic_b = cal.b
            service.config.reference_characters = ref_chars

        elif service.config.calibration_mode == CalibrationMode.ANCHOR_POINTS:
            if "anchor_points" in data:
                aps = [
                    AnchorPoint(theta=float(ap["theta"]), rating=float(ap["rating"]))
                    for ap in data["anchor_points"]
                ]
                if len(aps) >= 2:
                    from character_rating.models.calibration import RatingCalibrator
                    cal = RatingCalibrator.fit_from_anchors(
                        aps,
                        precision=service.config.rating_precision,
                        min_comparisons=service.config.min_comparisons_for_rating,
                        curve_type=service.config.calibration_curve_type,
                    )
                    service.config.logistic_a = cal.a
                    service.config.logistic_b = cal.b
                    service.config.anchor_points = aps

        service.config.validate()
        service.db.save_config(service.config)
        snapshot = service.recalculate(create_snapshot=True)

        return jsonify({
            "status": "ok",
            "calibration": {
                "logistic_a": service.config.logistic_a,
                "logistic_b": service.config.logistic_b,
                "mode": service.config.calibration_mode.value,
                "curve_type": service.config.calibration_curve_type,
                "rating_precision": service.config.rating_precision,
                "fit_r_squared": getattr(cal, "fit_r_squared", None) if "cal" in locals() else None,
                "reference_characters": [
                    {"character_id": rc.character_id, "target_rating": rc.target_rating}
                    for rc in service.config.reference_characters
                ],
            },
            "snapshot_version": snapshot.version,
        }), 200
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@api_bp.route("/export/collection", methods=["GET"])
def export_collection():
    """Download updated collection JSON with Rating category."""
    service = get_service()
    raw_active = request.args.get("rating_active")
    gc_active = raw_active.lower() == "true" if raw_active is not None else None
    exported_json = service.export_collection_json(group_config_rating_active=gc_active)
    chars = service.db.get_characters(active_only=True, include_queued=True)
    is_anime = bool(chars) and all(service._is_anime_item(c) for c in chars[:5])
    filename = "anime_rated.json" if is_anime else "characters_rated.json"

    return Response(
        exported_json,
        mimetype="application/json",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@api_bp.route("/export/archive", methods=["GET"])
def export_archive():
    """Download full data preservation archive."""
    service = get_service()
    archive_json = service.export_system_archive()

    return Response(
        archive_json,
        mimetype="application/json",
        headers={"Content-Disposition": "attachment; filename=character_rating_system_archive.json"},
    )


@api_bp.route("/import/collection", methods=["POST"])
def import_collection():
    """Upload and import collection JSON, preserving existing comparisons and archive ratings by default."""
    service = get_service()

    replace_param = request.args.get("replace")
    replace = False if replace_param is None else replace_param.lower() in ("true", "1", "yes")
    raw_init_active = request.args.get("initial_active_count")
    initial_active_count = None
    if raw_init_active is not None and raw_init_active.strip() != "":
        try:
            parsed_cnt = int(raw_init_active)
            if parsed_cnt > 0:
                initial_active_count = parsed_cnt
        except ValueError:
            pass

    if "file" in request.files:
        file = request.files["file"]
        content = file.read().decode("utf-8")
    else:
        content = request.get_data(as_text=True)

    if not content:
        return jsonify({"error": "No content provided."}), 400

    try:
        # Check if JSON payload explicitly specifies staging/replace parameters
        try:
            data = json.loads(content)
            if isinstance(data, dict):
                if "replace" in data:
                    replace = bool(data["replace"])
                if "initial_active_count" in data and data["initial_active_count"] is not None:
                    cnt = int(data["initial_active_count"])
                    initial_active_count = cnt if cnt > 0 else None
        except Exception:
            pass

        summary = service.import_collection_json(
            content,
            replace=replace,
            initial_active_count=initial_active_count,
        )
        return jsonify({"status": "ok", "summary": summary}), 200
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@api_bp.route("/import/mal-xml", methods=["POST"])
def import_mal_xml():
    """Upload and import a MyAnimeList XML export, sorted by popularity with staged admission."""
    service = get_service()

    replace_param = request.args.get("replace") or request.form.get("replace")
    replace = False if replace_param is None else str(replace_param).lower() in ("true", "1", "yes")

    fetch_param = request.args.get("fetch_missing") or request.form.get("fetch_missing")
    fetch_missing = True if fetch_param is None else str(fetch_param).lower() in ("true", "1", "yes")

    raw_init_active = request.args.get("initial_active_count") or request.form.get("initial_active_count")
    initial_active_count = 25
    if raw_init_active is not None and str(raw_init_active).strip() != "":
        raw_str = str(raw_init_active).strip().lower()
        if raw_str == "all":
            initial_active_count = None
        else:
            try:
                cnt = int(raw_str)
                initial_active_count = cnt if cnt > 0 else None
            except ValueError:
                return jsonify({"error": f"Invalid initial_active_count: {raw_init_active}"}), 400

    if "file" in request.files:
        file = request.files["file"]
        content = file.read().decode("utf-8")
    else:
        content = request.get_data(as_text=True)

    if not content:
        return jsonify({"error": "No XML content provided."}), 400

    try:
        summary = service.import_mal_xml(
            content,
            initial_active_count=initial_active_count,
            replace=replace,
            fetch_missing=fetch_missing,
        )
        return jsonify({"status": "ok", "summary": summary}), 200
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@api_bp.route("/pool/status", methods=["GET"])
def get_pool_status():
    """Get active vs queued backlog counts and upcoming items ordered by popularity."""
    service = get_service()
    try:
        preview_limit = int(request.args.get("preview_limit", 50))
    except (TypeError, ValueError):
        preview_limit = 50
    status = service.get_pool_status(preview_limit=preview_limit)
    return jsonify({"status": "ok", **status}), 200


@api_bp.route("/pool/admit", methods=["POST"])
def admit_pool_items():
    """Admit the next N queued items (or a specific item_id) into the active comparison pool."""
    service = get_service()
    data = request.get_json(silent=True) or {}
    item_id = data.get("item_id") or data.get("character_id")

    if item_id:
        res = service.admit_item(str(item_id))
        if not res:
            return jsonify({"error": f"Queued item '{item_id}' not found."}), 404
        return jsonify(res), 200

    raw_count = data.get("count", 10)
    try:
        count = int(raw_count)
        if count <= 0:
            raise ValueError("count must be positive")
    except (TypeError, ValueError):
        return jsonify({"error": "Admit count must be a positive integer."}), 400

    res = service.admit_next_items(count=count)
    return jsonify(res), 200


@api_bp.route("/pool/queue", methods=["POST"])
def queue_pool_item():
    """Move an active item back into the queued backlog."""
    service = get_service()
    data = request.get_json(silent=True) or {}
    item_id = data.get("item_id") or data.get("character_id")
    if not item_id:
        return jsonify({"error": "Missing item_id."}), 400
    if not service.queue_item(str(item_id)):
        return jsonify({"error": f"Active item '{item_id}' not found."}), 404
    return jsonify({"status": "ok", "pool_status": service.get_pool_status()}), 200


@api_bp.route("/import/archive", methods=["POST"])
def import_archive():
    """Upload and restore complete system archive."""
    service = get_service()

    if "file" in request.files:
        file = request.files["file"]
        content = file.read().decode("utf-8")
    else:
        content = request.get_data(as_text=True)

    if not content:
        return jsonify({"error": "No archive content provided."}), 400

    try:
        summary = service.restore_system_archive(content)
        return jsonify({"status": "ok", "summary": summary}), 200
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@api_bp.route("/sample/info", methods=["GET"])
def get_sample_info():
    """Get metadata about available curated sample anime characters."""
    from character_rating.sample_data import SAMPLE_ANIME_CHARACTERS, get_available_series

    series_counts = {}
    for char in SAMPLE_ANIME_CHARACTERS:
        s = char.get("attributes", {}).get("Series", "Unknown")
        series_counts[s] = series_counts.get(s, 0) + 1

    series_info = [{"name": s, "count": series_counts.get(s, 0)} for s in get_available_series()]

    return jsonify({
        "status": "ok",
        "total_available": len(SAMPLE_ANIME_CHARACTERS),
        "series": series_info,
    }), 200


@api_bp.route("/sample/load", methods=["POST"])
def load_sample_collection():
    """Load curated anime characters with customizable count and series filter."""
    service = get_service()
    data = request.get_json(silent=True) or {}

    count = data.get("count")
    if count is not None:
        try:
            count = int(count)
            if count <= 0:
                count = None
        except (ValueError, TypeError):
            count = None

    series = data.get("series")
    if series and isinstance(series, list):
        series_filter = [str(s) for s in series]
    else:
        series_filter = None

    reset_existing = bool(data.get("reset_existing", True))

    try:
        result = service.load_sample_characters(
            count=count,
            series_filter=series_filter,
            reset_existing=reset_existing,
        )
        return jsonify(result), 200
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400
