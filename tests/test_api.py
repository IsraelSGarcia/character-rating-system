"""Unit and integration tests for the Flask REST API endpoints."""

import json
from pathlib import Path
import pytest

from character_rating.web.app import create_app


SAMPLE_PAYLOAD = {
    "version": 2,
    "settings": {"sortLeavesBy": "Creation Date", "isReverse": False},
    "groupConfigs": [{"name": "Series", "active": True}],
    "items": [
        {"id": "char_1", "name": "Hero", "attributes": {"Series": "Action"}},
        {"id": "char_2", "name": "Rival", "attributes": {"Series": "Action"}},
        {"id": "char_3", "name": "Mentor", "attributes": {"Series": "Adventure"}},
    ],
}


@pytest.fixture
def client(tmp_path: Path):
    """Create test client with isolated database."""
    db_file = tmp_path / "api_test.db"
    app = create_app(db_path=db_file, test_config={"TESTING": True})
    with app.test_client() as client:
        yield client


def test_import_and_next_pair_flow(client):
    """Test importing collection via API and fetching next comparison pair."""
    # 1. Import
    res = client.post(
        "/api/import/collection",
        data=json.dumps(SAMPLE_PAYLOAD),
        content_type="application/json",
    )
    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "ok"
    assert data["summary"]["characters_inserted"] == 3

    # 2. Next pair
    res_pair = client.get("/api/next-pair")
    assert res_pair.status_code == 200
    pair_data = res_pair.get_json()
    assert pair_data["status"] == "ok"
    assert "char1" in pair_data["pair"]
    assert "char2" in pair_data["pair"]

    c1_id = pair_data["pair"]["char1"]["id"]
    c2_id = pair_data["pair"]["char2"]["id"]

    # 3. Submit comparison
    res_comp = client.post(
        "/api/comparisons",
        json={
            "char1_id": c1_id,
            "char2_id": c2_id,
            "result": "char1",
            "response_time_ms": 950,
            "notes": "Clear preference",
        },
    )
    assert res_comp.status_code == 201
    comp_data = res_comp.get_json()
    assert comp_data["status"] == "ok"
    assert comp_data["record"]["comparison"]["winner_id"] == c1_id

    # 4. History
    res_hist = client.get("/api/comparisons/history")
    assert res_hist.status_code == 200
    hist_data = res_hist.get_json()
    assert hist_data["total"] == 1

    # 5. Undo
    res_undo = client.post("/api/comparisons/undo")
    assert res_undo.status_code == 200
    res_hist_after = client.get("/api/comparisons/history")
    assert res_hist_after.get_json()["total"] == 0


def test_export_endpoints(client):
    """Test downloading updated collection and full data archive."""
    # Import collection
    client.post(
        "/api/import/collection",
        data=json.dumps(SAMPLE_PAYLOAD),
        content_type="application/json",
    )

    # Export collection
    res_coll = client.get("/api/export/collection")
    assert res_coll.status_code == 200
    assert res_coll.headers["Content-Type"] == "application/json"
    coll_data = json.loads(res_coll.data.decode("utf-8"))
    assert coll_data["version"] == 2
    assert len(coll_data["items"]) == 3

    # Export archive
    res_arch = client.get("/api/export/archive")
    assert res_arch.status_code == 200
    arch_data = json.loads(res_arch.data.decode("utf-8"))
    assert arch_data["archive_format_version"] == 1
    assert "characters" in arch_data
    assert "snapshots" in arch_data


def test_calibration_api(client):
    """Test updating calibration parameters via API."""
    client.post(
        "/api/import/collection",
        data=json.dumps(SAMPLE_PAYLOAD),
        content_type="application/json",
    )

    # 1. Direct parameters calibration
    res_cal = client.post(
        "/api/calibration",
        json={
            "mode": "parameters",
            "logistic_a": 1.5,
            "logistic_b": 0.2,
            "rating_precision": 2,
        },
    )
    assert res_cal.status_code == 200
    data = res_cal.get_json()
    assert data["calibration"]["logistic_a"] == 1.5
    assert data["calibration"]["logistic_b"] == 0.2

    # 2. Reference characters before comparisons (scores are identical 0.0) -> should give informative 400
    res_ref_identical = client.post(
        "/api/calibration",
        json={
            "mode": "reference_characters",
            "reference_characters": [
                {"character_id": "char_1", "target_rating": 8.0},
                {"character_id": "char_2", "target_rating": 4.0},
            ],
        },
    )
    assert res_ref_identical.status_code == 400
    assert "identical preference scores" in res_ref_identical.get_json()["error"]

    # 3. Add comparisons so char_1 > char_2
    client.post(
        "/api/comparisons",
        json={"char1_id": "char_1", "char2_id": "char_2", "result": "char1"},
    )
    client.post(
        "/api/comparisons",
        json={"char1_id": "char_1", "char2_id": "char_2", "result": "char1"},
    )

    # 4. Reference characters calibration succeeds
    res_ref_valid = client.post(
        "/api/calibration",
        json={
            "mode": "reference_characters",
            "reference_characters": [
                {"character_id": "char_1", "target_rating": 8.5},
                {"character_id": "char_2", "target_rating": 3.5},
            ],
        },
    )
    assert res_ref_valid.status_code == 200
    data_valid = res_ref_valid.get_json()
    assert data_valid["calibration"]["logistic_a"] > 0

    # 5. Contradictory rating (assigning lower rating to higher preference character) -> should give informative 400
    res_ref_contra = client.post(
        "/api/calibration",
        json={
            "mode": "reference_characters",
            "reference_characters": [
                {"character_id": "char_1", "target_rating": 2.0},
                {"character_id": "char_2", "target_rating": 9.0},
            ],
        },
    )
    assert res_ref_contra.status_code == 400
    assert "contradict comparison preferences" in res_ref_contra.get_json()["error"]

    # 6. Monotone Spline calibration succeeds and is returned in API response
    res_spline = client.post(
        "/api/calibration",
        json={
            "mode": "reference_characters",
            "curve_type": "monotone_spline",
            "reference_characters": [
                {"character_id": "char_1", "target_rating": 8.5},
                {"character_id": "char_2", "target_rating": 3.5},
            ],
        },
    )
    assert res_spline.status_code == 200
    data_spline = res_spline.get_json()
    assert data_spline["calibration"]["curve_type"] == "monotone_spline"


def test_character_image_api(client):
    """Test setting and retrieving character image URLs."""
    client.post(
        "/api/import/collection",
        data=json.dumps(SAMPLE_PAYLOAD),
        content_type="application/json",
    )

    res_img = client.post(
        "/api/characters/char_1/image",
        json={"image_url": "https://example.com/hero.jpg"},
    )
    assert res_img.status_code == 200
    assert res_img.get_json()["image_url"] == "https://example.com/hero.jpg"

    res_detail = client.get("/api/characters/char_1")
    assert res_detail.status_code == 200
    assert res_detail.get_json()["character"]["attributes"]["Image"] == "https://example.com/hero.jpg"


def test_character_image_search_api(client):
    """Test searching and applying character images via API."""
    from unittest.mock import patch

    client.post(
        "/api/import/collection",
        data=json.dumps(SAMPLE_PAYLOAD),
        content_type="application/json",
    )

    mock_candidates = [
        {
            "title": "Alpha Hero",
            "url": "https://upload.wikimedia.org/wikipedia/commons/alpha.jpg",
            "source": "Wikipedia",
            "description": "Main protagonist",
        },
        {
            "title": "Alpha Alternate",
            "url": "https://upload.wikimedia.org/wikipedia/commons/alpha2.jpg",
            "source": "Wikimedia Commons",
            "description": "Alternate illustration",
        },
    ]

    # 1. GET image candidates
    with patch("character_rating.service.search_character_images", return_value=mock_candidates):
        res_get = client.get("/api/characters/char_1/search-image")
        assert res_get.status_code == 200
        data_get = res_get.get_json()
        assert len(data_get["candidates"]) == 2
        assert data_get["candidates"][0]["title"] == "Alpha Hero"

    # 2. POST to auto-apply top candidate
    with patch("character_rating.service.search_character_images", return_value=mock_candidates):
        res_post = client.post(
            "/api/characters/char_1/search-image",
            json={"auto_apply": True},
        )
        assert res_post.status_code == 200
        data_post = res_post.get_json()
        assert data_post["applied"] is True
        assert data_post["image_url"] == "https://upload.wikimedia.org/wikipedia/commons/alpha.jpg"

        # Check that character attribute was saved
        res_char = client.get("/api/characters/char_1")
        assert res_char.get_json()["character"]["attributes"]["Image"] == "https://upload.wikimedia.org/wikipedia/commons/alpha.jpg"

    # 3. Batch search missing images
    with patch("character_rating.service.find_best_character_image", return_value=mock_candidates[0]):
        res_batch = client.post("/api/characters/search-missing-images")
        assert res_batch.status_code == 200
        data_batch = res_batch.get_json()
        assert data_batch["status"] == "ok"
        assert "updated_count" in data_batch["summary"]


def test_heartbeat_api(client):
    """Test server watchdog heartbeat registration and disconnect."""
    res = client.post("/api/heartbeat", json={"tab_id": "test_tab_1"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "ok"
    assert data["active_tabs"] >= 1

    # Disconnect beacon
    res_close = client.post("/api/heartbeat", json={"tab_id": "test_tab_1", "closing": True})
    assert res_close.status_code == 200


def test_character_image_file_endpoint(client, tmp_path):
    """Test serving local image files via /api/characters/<id>/image-file."""
    client.post(
        "/api/import/collection",
        data=json.dumps(SAMPLE_PAYLOAD),
        content_type="application/json",
    )

    # Fake cache file
    app = client.application
    service = app.config["RATING_SERVICE"]
    fake_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 150
    cache_file = service.image_cache.cache_dir / "char_1.png"
    cache_file.write_bytes(fake_png)

    res = client.get("/api/characters/char_1/image-file")
    assert res.status_code == 200
    assert res.data == fake_png
    assert res.headers.get("Cache-Control") == "no-cache, must-revalidate"
    assert "ETag" in res.headers


def test_comparison_stage_api(client):
    """Test /api/comparison-stage endpoint and stage progression."""
    # Import collection
    client.post(
        "/api/import/collection",
        data=json.dumps(SAMPLE_PAYLOAD),
        content_type="application/json",
    )

    # 1. Check initial stage is Stage 1 (Initial Discovery)
    res_stage = client.get("/api/comparison-stage")
    assert res_stage.status_code == 200
    stage = res_stage.get_json()["stage"]
    assert stage["stage_number"] == 1
    assert stage["stage_key"] == "discovery"
    assert stage["characters_total"] == 3
    assert stage["characters_uncompared"] == 3

    # 2. Check /api/next-pair includes stage info and character comparison status
    res_pair = client.get("/api/next-pair")
    assert res_pair.status_code == 200
    pair_data = res_pair.get_json()["pair"]
    assert "stage" in pair_data
    assert pair_data["stage"]["stage_number"] == 1
    assert "comparisons_count" in pair_data["char1"]
    assert "is_provisional" in pair_data["char1"]
    assert pair_data["char1"]["is_provisional"] is True
    assert pair_data["acquisition"]["matchup_role"] == "Initial Discovery"


def test_sample_api_endpoints(client):
    """Test /api/sample/info and /api/sample/load endpoints."""
    # 1. Info endpoint
    res_info = client.get("/api/sample/info")
    assert res_info.status_code == 200
    info = res_info.get_json()
    assert info["status"] == "ok"
    assert info["total_available"] == 30
    assert len(info["series"]) == 3

    # 2. Load with custom count = 6
    res_load = client.post(
        "/api/sample/load",
        json={"count": 6, "reset_existing": True},
    )
    assert res_load.status_code == 200
    load_data = res_load.get_json()
    assert load_data["status"] == "ok"
    assert load_data["characters_loaded"] == 6

    # Verify characters were loaded
    res_rankings = client.get("/api/rankings")
    assert res_rankings.status_code == 200
    assert len(res_rankings.get_json()["rankings"]) == 6


def test_refresh_images_and_reset_api(client):
    """Test /api/characters/refresh-images and /api/reset endpoints."""
    from unittest.mock import patch

    # Load 6 sample characters
    client.post(
        "/api/sample/load",
        json={"count": 6, "reset_existing": True},
    )

    # 1. Test refresh images
    mock_best = {
        "title": "Eren Yeager",
        "url": "https://s4.anilist.co/eren.jpg",
        "source": "AniList",
        "score": 0.90,
    }
    with patch("character_rating.service.find_best_character_image", return_value=mock_best):
        res_refresh = client.post("/api/characters/refresh-images")
        assert res_refresh.status_code == 200
        data_ref = res_refresh.get_json()
        assert data_ref["status"] == "ok"
        assert data_ref["summary"]["total_characters"] == 6

    # 2. Test reset system data
    res_reset = client.post("/api/reset")
    assert res_reset.status_code == 200
    data_reset = res_reset.get_json()
    assert data_reset["status"] == "ok"

    # Verify database is now completely empty
    res_rankings_empty = client.get("/api/rankings")
    assert len(res_rankings_empty.get_json()["rankings"]) == 0
    res_stage_empty = client.get("/api/comparison-stage")
    assert res_stage_empty.get_json()["stage"]["characters_total"] == 0


def test_focus_and_targeted_pairs(client):
    """Test targeted pairs and spotlight focus mode via /api/next-pair."""
    client.post(
        "/api/import/collection",
        data=json.dumps(SAMPLE_PAYLOAD),
        content_type="application/json",
    )

    # 1. Custom targeted matchup: request exact char_1 vs char_3
    res_targeted = client.get("/api/next-pair?char1_id=char_1&char2_id=char_3")
    assert res_targeted.status_code == 200
    p_targeted = res_targeted.get_json()["pair"]
    assert p_targeted["char1"]["id"] == "char_1"
    assert p_targeted["char2"]["id"] == "char_3"
    assert p_targeted["acquisition"]["matchup_role"] == "Targeted Duel"

    # 2. Invalid targeted matchup (same character) should return empty status
    res_invalid = client.get("/api/next-pair?char1_id=char_1&char2_id=char_1")
    assert res_invalid.status_code == 200
    assert res_invalid.get_json()["status"] == "empty"

    # 3. Focus mode: pin char_2
    res_focus = client.get("/api/next-pair?focus_char_id=char_2")
    assert res_focus.status_code == 200
    p_focus = res_focus.get_json()["pair"]
    assert p_focus["char1"]["id"] == "char_2"
    assert p_focus["char2"]["id"] in ("char_1", "char_3")
    assert p_focus["acquisition"]["matchup_role"] == "Spotlight Focus"


def test_update_comparison_api(client):
    """Test editing an existing comparison's outcome via PATCH /api/comparisons/<id>."""
    client.post(
        "/api/import/collection",
        data=json.dumps(SAMPLE_PAYLOAD),
        content_type="application/json",
    )

    # Record a comparison where char_1 wins
    res_rec = client.post(
        "/api/comparisons",
        json={"char1_id": "char_1", "char2_id": "char_2", "result": "char1"},
    )
    assert res_rec.status_code == 201
    comp_id = res_rec.get_json()["record"]["comparison"]["id"]

    # Update the comparison to char2
    res_upd = client.patch(
        f"/api/comparisons/{comp_id}",
        json={"result": "char2"},
    )
    assert res_upd.status_code == 200
    updated = res_upd.get_json()["comparison"]
    assert updated["result"] == "char2"
    assert updated["winner_id"] == "char_2"
    assert updated["loser_id"] == "char_1"
    assert updated["is_tie"] is False
    assert updated["is_skip"] is False

    # Invalid result returns 400
    res_bad = client.patch(
        f"/api/comparisons/{comp_id}",
        json={"result": "invalid"},
    )
    assert res_bad.status_code == 400

    # Non-existent comparison returns 404
    res_missing = client.patch(
        "/api/comparisons/nonexistent-id",
        json={"result": "tie"},
    )
    assert res_missing.status_code == 404


def test_comparisons_history_filtering(client):
    """Test filtering comparison history by character_id and search query q."""
    client.post(
        "/api/import/collection",
        data=json.dumps(SAMPLE_PAYLOAD),
        content_type="application/json",
    )

    client.post(
        "/api/comparisons",
        json={"char1_id": "char_1", "char2_id": "char_2", "result": "char1"},
    )
    client.post(
        "/api/comparisons",
        json={"char1_id": "char_2", "char2_id": "char_3", "result": "tie"},
    )

    # Filter by character_id=char_1 -> only 1 comparison
    res_c1 = client.get("/api/comparisons/history?character_id=char_1")
    assert res_c1.status_code == 200
    data_c1 = res_c1.get_json()
    assert data_c1["total"] == 1
    assert len(data_c1["history"]) == 1

    # Filter by search query matching "tie"
    res_q = client.get("/api/comparisons/history?q=tie")
    assert res_q.status_code == 200
    data_q = res_q.get_json()
    assert data_q["total"] == 1
    assert data_q["history"][0]["is_tie"] is True
