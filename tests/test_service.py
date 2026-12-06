"""Integration test for the central RatingService."""

import json
from pathlib import Path
import pytest

from character_rating.config import SystemConfig
from character_rating.service import RatingService


SAMPLE_COLLECTION = """{
  "version": 2,
  "settings": { "sortLeavesBy": "Creation Date", "isReverse": false },
  "groupConfigs": [{ "name": "Series", "active": true }],
  "items": [
    {
      "id": "char_a",
      "name": "Alpha",
      "attributes": { "Series": "S1" }
    },
    {
      "id": "char_b",
      "name": "Beta",
      "attributes": { "Series": "S1" }
    },
    {
      "id": "char_c",
      "name": "Gamma",
      "attributes": { "Series": "S2" }
    }
  ]
}"""


def test_service_full_workflow(tmp_path: Path):
    """Test full cycle: import, compare, recalculate, rankings, export."""
    db_path = tmp_path / "system.db"
    service = RatingService(db_path)

    # 1. Import
    import_res = service.import_collection_json(SAMPLE_COLLECTION)
    assert import_res["characters_inserted"] == 3
    assert import_res["total_active_characters"] == 3

    # 2. Get next pair
    pair_info = service.get_next_pair()
    assert pair_info is not None
    assert pair_info["char1"]["id"] != pair_info["char2"]["id"]

    # 3. Explicit comparisons so char_a clearly dominates:
    # char_a beats char_b twice, char_a beats char_c twice, char_b beats char_c
    service.record_comparison("char_a", "char_b", "char1")
    service.record_comparison("char_a", "char_b", "char1")
    service.record_comparison("char_a", "char_c", "char1")
    service.record_comparison("char_a", "char_c", "char1")
    service.record_comparison("char_b", "char_c", "char1")

    # 4. Rankings
    rankings = service.get_rankings()
    assert len(rankings) == 3
    assert rankings[0]["id"] == "char_a"
    # char_a has 3 comparisons => not provisional!
    assert rankings[0]["is_provisional"] is False
    assert rankings[0]["display_rating"] is not None

    # 6. Character detail
    detail = service.get_character_detail("char_a")
    assert detail is not None
    assert detail["character"]["name"] == "Alpha"
    assert len(detail["matchups"]) >= 2
    assert len(detail["evolution"]) >= 1

    # 7. Diagnostics
    diag = service.get_diagnostics()
    assert diag["character_count"] == 3
    assert diag["total_comparisons"] == 5
    assert diag["total_wins"] == 5

    # 8. Export collection JSON
    exported_json = service.export_collection_json()
    exported_obj = json.loads(exported_json)
    char_a_item = next(it for it in exported_obj["items"] if it["id"] == "char_a")
    assert "Rating" in char_a_item["attributes"]
    assert isinstance(char_a_item["attributes"]["Rating"], float)

    # 9. Undo last comparison
    undone = service.undo_last_comparison()
    assert undone is not None
    diag_after_undo = service.get_diagnostics()
    assert diag_after_undo["total_comparisons"] == 4


def test_service_import_merging_and_rating_isolation(tmp_path: Path):
    """Verify service merges new collections without deleting current data,

    and that incoming ratings are ignored so only the archive's pairwise comparison
    analysis governs character ratings.
    """
    db_path = tmp_path / "service_merge.db"
    service = RatingService(db_path)

    # 1. Initial collection
    init_res = service.import_collection_json(SAMPLE_COLLECTION)
    assert init_res["characters_inserted"] == 3
    assert init_res["total_active_characters"] == 3

    # 2. Record 4 comparisons
    service.record_comparison("char_a", "char_b", "char1")
    service.record_comparison("char_a", "char_b", "char1")
    service.record_comparison("char_a", "char_c", "char1")
    service.record_comparison("char_b", "char_c", "char1")
    diag = service.get_diagnostics()
    assert diag["total_comparisons"] == 4

    # char_a has 3 comparisons and 3 wins -> high rating
    rankings_before = {r["id"]: r for r in service.get_rankings()}
    rating_a_before = rankings_before["char_a"]["rating"]
    assert rating_a_before is not None

    # 3. Import a second collection containing a new character 'char_d' and an update to 'char_a'
    # where char_a has a fake incoming 'Rating': 1.0 (which must be ignored!)
    # and char_d has a fake incoming 'Rating': 10.0 (which must also be ignored!)
    second_collection = {
        "version": 2,
        "settings": {"sortLeavesBy": "Creation Date", "isReverse": False},
        "groupConfigs": [{"name": "Series", "active": True}],
        "items": [
            {
                "id": "char_a",
                "name": "Alpha Prime",
                "attributes": {"Series": "Series Alpha", "Role": "Leader", "Rating": 1.0},
            },
            {
                "id": "char_d",
                "name": "Delta",
                "attributes": {"Series": "Series Delta", "Role": "Newcomer", "Rating": 10.0},
            },
        ],
    }

    merge_res = service.import_collection_json(second_collection)
    assert merge_res["characters_inserted"] == 1  # char_d
    assert merge_res["characters_updated"] == 1   # char_a
    assert merge_res["total_active_characters"] == 4

    # 4. Diagnostics verify existing comparisons were NOT deleted
    diag_after = service.get_diagnostics()
    assert diag_after["character_count"] == 4
    assert diag_after["total_comparisons"] == 4  # All 4 comparisons intact!

    # 5. Verify ratings:
    # char_a rating remains based strictly on the 3 wins from comparisons, NOT the fake 1.0
    rankings_after = {r["id"]: r for r in service.get_rankings()}
    assert rankings_after["char_a"]["rating"] == rating_a_before
    assert rankings_after["char_a"]["rating"] > 5.0

    # char_d has 0 comparisons, so it is provisional and has NO valid rating despite the fake 10.0
    assert rankings_after["char_d"]["is_provisional"] is True
    assert rankings_after["char_d"]["display_rating"] is None
    assert rankings_after["char_d"]["rating"] != 10.0

    # Export collection: char_d must NOT have a Rating attribute
    exported_json = service.export_collection_json()
    exported_obj = json.loads(exported_json)
    char_d_item = next(it for it in exported_obj["items"] if it["id"] == "char_d")
    assert "Rating" not in char_d_item["attributes"]

    # 6. Test Clear/Reset Data button
    reset_summary = service.reset_all_data()
    assert reset_summary["status"] == "ok"
    assert len(service.db.get_characters()) == 0
    assert len(service.get_rankings()) == 0
