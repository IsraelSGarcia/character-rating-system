"""Tests for collection I/O, database persistence, snapshots, and archive restoration."""

import json
from pathlib import Path
import pytest

from character_rating.config import SystemConfig
from character_rating.storage.archive import SystemArchive
from character_rating.storage.collection_io import CollectionIO, ParsedCollection
from character_rating.storage.database import Database


SAMPLE_JSON = """{
  "version": 2,
  "settings": {
    "sortLeavesBy": "Creation Date",
    "isReverse": false
  },
  "groupConfigs": [
    {
      "name": "Gender",
      "active": false
    },
    {
      "name": "Series",
      "active": true
    }
  ],
  "items": [
    {
      "id": "char_01_example",
      "name": "Example Character",
      "createdAt": "2025-12-12T04:38:52.553Z",
      "updatedAt": "2025-12-12T04:40:11.236Z",
      "attributes": {
        "Gender": "Male",
        "Series": "Example Series",
        "CustomTag": "Special"
      },
      "customItemField": "KeptSafe"
    }
  ],
  "customTopLevelField": "AlsoKeptSafe"
}"""


def test_collection_io_preservation():
    """Verify lossless parsing and export with Rating insertion."""
    parsed = CollectionIO.validate_and_parse(SAMPLE_JSON)
    assert parsed.version == 2
    assert parsed.settings["sortLeavesBy"] == "Creation Date"
    assert len(parsed.group_configs) == 2
    assert len(parsed.characters) == 1

    char = parsed.characters[0]
    assert char.id == "char_01_example"
    assert char.attributes["CustomTag"] == "Special"
    assert char.extra_fields["customItemField"] == "KeptSafe"
    assert parsed.extra_top_level["customTopLevelField"] == "AlsoKeptSafe"

    # Export with rating
    ratings = {"char_01_example": 8.7}
    exported_str = CollectionIO.export_collection(
        parsed, ratings, group_config_rating_active=True
    )
    exported_data = json.loads(exported_str)

    # Check that Rating attribute was added with numeric type
    item = exported_data["items"][0]
    assert item["attributes"]["Rating"] == 8.7
    assert isinstance(item["attributes"]["Rating"], float)
    assert item["attributes"]["CustomTag"] == "Special"
    assert item["customItemField"] == "KeptSafe"
    assert exported_data["customTopLevelField"] == "AlsoKeptSafe"

    # Check groupConfigs includes Rating
    gc_names = [gc["name"] for gc in exported_data["groupConfigs"]]
    assert "Rating" in gc_names
    rating_gc = next(
        gc for gc in exported_data["groupConfigs"] if gc["name"] == "Rating"
    )
    assert rating_gc["active"] is True

    # Test re-importing the exported collection produces identical results
    reparsed = CollectionIO.validate_and_parse(exported_str)
    assert reparsed.characters[0].attributes["Rating"] == 8.7


def test_database_and_snapshots(tmp_path: Path):
    """Verify database storage, comparisons, undo, snapshots, and archive."""
    db_file = tmp_path / "test.db"
    db = Database(db_file)

    parsed = CollectionIO.validate_and_parse(SAMPLE_JSON)
    inserted, updated, warnings = db.import_collection(parsed)
    assert inserted == 1
    assert updated == 0

    # Record comparisons
    c1 = db.record_comparison("char_01_example", "char_02_example", "char1")
    assert c1.seq == 1
    assert c1.winner_id == "char_01_example"

    c2 = db.record_comparison("char_01_example", "char_02_example", "tie")
    assert c2.seq == 2
    assert c2.is_tie is True

    # Test undo
    undone = db.undo_last_comparison()
    assert undone is not None
    assert undone.seq == 2
    history, total = db.get_comparisons_history()
    assert total == 1
    assert history[0].seq == 1

    # Create snapshot
    snap = db.create_snapshot(
        model_name="Bradley-Terry Davidson MAP",
        model_parameters={"nu": 1.0},
        calibration_parameters={"a": 1.0, "b": 0.0},
        convergence_diagnostics={"converged": True},
        ratings_data={"char_01_example": {"rating": 8.7, "theta": 1.5}},
    )
    assert snap.version == 1

    latest = db.get_latest_snapshot()
    assert latest is not None
    assert latest.version == 1
    assert latest.ratings_data["char_01_example"]["rating"] == 8.7

    # Export full archive
    archive_str = SystemArchive.export_archive(db)
    assert "char_01_example" in archive_str
    assert "Bradley-Terry Davidson MAP" in archive_str

    # Restore in fresh database
    db_fresh = Database(tmp_path / "fresh.db")
    chars_res, comps_res, snaps_res = SystemArchive.restore_archive(
        db_fresh, archive_str
    )
    assert chars_res == 1
    assert comps_res == 1
    assert snaps_res == 1

    restored_snap = db_fresh.get_latest_snapshot()
    assert restored_snap is not None
    assert restored_snap.ratings_data["char_01_example"]["rating"] == 8.7


def test_import_preserves_existing_data_and_ignores_incoming_ratings(tmp_path: Path):
    """Verify that importing a new list merges characters without wiping existing data,

    and that incoming 'Rating' attributes in the imported file are strictly ignored
    in favor of the system archive's pairwise comparison analysis.
    """
    db_file = tmp_path / "preserve_test.db"
    db = Database(db_file)

    # 1. Initial collection with char_1 and char_2
    initial_coll = {
        "version": 2,
        "settings": {"sortLeavesBy": "Creation Date", "isReverse": False},
        "groupConfigs": [{"name": "Series", "active": True}],
        "items": [
            {"id": "c1", "name": "Character 1", "attributes": {"Series": "Series A", "Role": "Lead"}},
            {"id": "c2", "name": "Character 2", "attributes": {"Series": "Series A", "Role": "Support"}},
        ],
    }
    parsed_init = CollectionIO.validate_and_parse(initial_coll)
    ins, upd, _ = db.import_collection(parsed_init, replace=False)
    assert ins == 2
    assert upd == 0

    # 2. Record comparisons
    db.record_comparison("c1", "c2", "char1")
    history, total = db.get_comparisons_history()
    assert total == 1

    # 3. Import second collection with an updated c1 and a new c3,
    # BOTH carrying an external 'Rating' attribute (which must be ignored!)
    second_coll = {
        "version": 2,
        "settings": {"sortLeavesBy": "Creation Date", "isReverse": False},
        "groupConfigs": [{"name": "Series", "active": True}, {"name": "Rating", "active": True}],
        "items": [
            {"id": "c1", "name": "Character 1 Updated", "attributes": {"Series": "Series A", "Rating": 9.9, "Weapon": "Sword"}},
            {"id": "c3", "name": "Character 3", "attributes": {"Series": "Series B", "Rating": 3.2, "Role": "Villain"}},
        ],
    }
    parsed_second = CollectionIO.validate_and_parse(second_coll)
    ins2, upd2, _ = db.import_collection(parsed_second, replace=False)
    assert ins2 == 1  # c3 inserted
    assert upd2 == 1  # c1 updated

    # 4. Verify existing comparisons were NOT deleted
    history_after, total_after = db.get_comparisons_history()
    assert total_after == 1
    assert history_after[0].winner_id == "c1"

    # 5. Verify total characters in database is 3 (c1, c2, c3 preserved together)
    chars = {c["id"]: c for c in db.get_characters()}
    assert len(chars) == 3
    assert "c1" in chars and "c2" in chars and "c3" in chars

    # 6. Verify incoming 'Rating' attributes were ignored
    # c1 attributes should have Weapon: Sword, but NOT Rating: 9.9
    assert chars["c1"]["attributes"].get("Weapon") == "Sword"
    assert "Rating" not in chars["c1"]["attributes"]
    # c3 attributes should have Role: Villain, but NOT Rating: 3.2
    assert chars["c3"]["attributes"].get("Role") == "Villain"
    assert "Rating" not in chars["c3"]["attributes"]

    # 7. Verify explicit Clear/Reset still functions
    db.reset_collection_and_history()
    assert len(db.get_characters()) == 0
    _, total_reset = db.get_comparisons_history()
    assert total_reset == 0


def test_import_collection_updates_metadata_and_ordering(tmp_path: Path):
    """Verify that importing a new list updates collection metadata (settings, groupConfigs)

    and preserves the incoming list's item ordering upon export.
    """
    db_file = tmp_path / "metadata_test.db"
    db = Database(db_file)

    # 1. Initial collection
    coll_1 = {
        "version": 2,
        "settings": {"sortLeavesBy": "Creation Date", "isReverse": False},
        "groupConfigs": [{"name": "Series", "active": True}],
        "items": [
            {"id": "a", "name": "Alpha"},
            {"id": "b", "name": "Beta"},
            {"id": "c", "name": "Gamma"},
        ],
    }
    db.import_collection(CollectionIO.validate_and_parse(coll_1))
    init_parsed = db.get_parsed_collection()
    assert init_parsed.settings["sortLeavesBy"] == "Creation Date"
    assert [char.id for char in init_parsed.characters] == ["a", "b", "c"]

    # 2. Re-import another JSON with updated settings, different groupConfigs, and reordered items
    coll_2 = {
        "version": 2,
        "settings": {"sortLeavesBy": "Name", "isReverse": True},
        "groupConfigs": [
            {"name": "Tier", "active": True},
            {"name": "Series", "active": False},
        ],
        "items": [
            {"id": "c", "name": "Gamma Updated"},
            {"id": "a", "name": "Alpha Updated"},
            {"id": "d", "name": "Delta New"},
        ],
    }
    db.import_collection(CollectionIO.validate_and_parse(coll_2))
    updated_parsed = db.get_parsed_collection()

    # Verify settings were updated
    assert updated_parsed.settings["sortLeavesBy"] == "Name"
    assert updated_parsed.settings["isReverse"] is True

    # Verify groupConfigs updated to match new ordering and active flags
    assert updated_parsed.group_configs[0]["name"] == "Tier"
    assert updated_parsed.group_configs[0]["active"] is True
    assert updated_parsed.group_configs[1]["name"] == "Series"
    assert updated_parsed.group_configs[1]["active"] is False

    # Verify item sequence matches the incoming JSON's order (c, a, d), with preserved b at the end
    char_order = [char.id for char in updated_parsed.characters]
    assert char_order == ["c", "a", "d", "b"]

    # Verify export retains this order
    exported_json = CollectionIO.export_collection(updated_parsed, ratings={"c": 9.0, "a": 7.5, "d": 5.0, "b": 4.0})
    exported_data = json.loads(exported_json)
    assert [item["id"] for item in exported_data["items"]] == ["c", "a", "d", "b"]
    assert exported_data["settings"]["sortLeavesBy"] == "Name"


def test_lean_archive_pruning_and_backward_compatibility(tmp_path: Path):
    """Verify that exported archive is lean (only latest snapshot, no redundant derived comparison fields)

    and that legacy v1 archives restore seamlessly.
    """
    db_file = tmp_path / "lean_test.db"
    db = Database(db_file)

    coll = {
        "version": 2,
        "settings": {"sortLeavesBy": "Creation Date", "isReverse": False},
        "groupConfigs": [{"name": "Series", "active": True}],
        "items": [
            {"id": "c1", "name": "Char 1"},
            {"id": "c2", "name": "Char 2"},
        ],
    }
    db.import_collection(CollectionIO.validate_and_parse(coll))

    # Add 5 comparisons
    for _ in range(5):
        db.record_comparison("c1", "c2", "char1")

    # Add 5 snapshots
    for v in range(1, 6):
        db.create_snapshot(
            model_name="Bradley-Terry",
            model_parameters={"nu": 0.5},
            calibration_parameters={"a": 1.0, "b": 0.0},
            convergence_diagnostics={"converged": True},
            ratings_data={
                "c1": {"rating": 8.0, "theta": 1.0, "wins_count": v, "losses_count": 0, "display_rating": 8.0},
                "c2": {"rating": 4.0, "theta": -1.0, "wins_count": 0, "losses_count": v, "display_rating": 4.0},
            },
        )

    # Export archive
    archive_str = SystemArchive.export_archive(db)
    archive_data = json.loads(archive_str)

    # Verify lean archive properties:
    assert archive_data["archive_format_version"] in (1, 2)
    # Only latest snapshot is exported, NOT all 5!
    assert len(archive_data["snapshots"]) == 1
    assert archive_data["snapshots"][0]["version"] == 5

    # Comparisons do NOT contain redundant winner_id/is_tie/is_skip
    for cmp in archive_data["comparisons"]:
        assert "winner_id" not in cmp
        assert "is_tie" not in cmp
        assert "is_skip" not in cmp

    # Restore in fresh database
    fresh_db = Database(tmp_path / "fresh_lean.db")
    c_res, comp_res, snap_res = SystemArchive.restore_archive(fresh_db, archive_str)
    assert c_res == 2
    assert comp_res == 5
    assert snap_res == 1

    # Verify restored comparisons have correctly derived winner_id
    history, _ = fresh_db.get_comparisons_history()
    assert len(history) == 5
    assert history[0].winner_id == "c1"
    assert history[0].loser_id == "c2"


def test_lightweight_snapshot_queries(tmp_path: Path):
    """Verify get_latest_snapshot_version, get_snapshot_summaries, and get_character_evolution."""
    db = Database(tmp_path / "snap_queries.db")
    assert db.get_latest_snapshot_version() == 0
    assert db.get_snapshot_summaries() == []

    for v in range(1, 5):
        db.create_snapshot(
            model_name="Bradley-Terry",
            model_parameters={"nu": 0.5},
            calibration_parameters={"a": 1.0, "b": 0.0},
            convergence_diagnostics={"converged": True},
            ratings_data={
                "char-a": {"rating": 5.0 + v * 0.5, "display_rating": 5.0 + v * 0.5, "theta": v * 0.2},
                "char-b": {"rating": 4.0, "display_rating": 4.0, "theta": -0.2},
            },
        )

    assert db.get_latest_snapshot_version() == 4
    summaries = db.get_snapshot_summaries(limit=2)
    assert [s["version"] for s in summaries] == [3, 4]
    assert "ratings_data" not in summaries[0]

    evo = db.get_character_evolution("char-a")
    assert len(evo) == 4
    assert evo[0]["version"] == 1
    assert evo[-1]["display_rating"] == 7.0
    assert db.get_character_evolution("missing-id") == []


def test_restore_lean_archive_preserves_counts_and_spline_calibration(tmp_path: Path):
    """Restoring a lean archive (and restarting) must preserve comparison counts and monotone spline calibration."""
    from character_rating.config import CalibrationMode, ReferenceCharacter
    from character_rating.service import RatingService

    src_service = RatingService(tmp_path / "src.db")
    src_service.import_collection_json({
        "version": 2,
        "settings": {},
        "groupConfigs": [],
        "items": [
            {"id": "c1", "name": "Alpha"},
            {"id": "c2", "name": "Beta"},
            {"id": "c3", "name": "Gamma"},
            {"id": "c4", "name": "Delta"},
        ],
    })

    # Record wins, losses, tie, and a skip so every character has >= min_comparisons
    pairs = [
        ("c1", "c2", "char1"),
        ("c1", "c3", "char1"),
        ("c1", "c4", "char1"),
        ("c2", "c3", "char1"),
        ("c2", "c4", "char1"),
        ("c3", "c4", "char1"),
        ("c2", "c3", "tie"),
        ("c1", "c4", "skip"),
    ]
    for c1, c2, res in pairs:
        src_service.record_comparison(c1, c2, res)

    # Configure non-logistic monotone spline calibration with 3 reference characters
    src_service.config.calibration_mode = CalibrationMode.REFERENCE_CHARACTERS
    src_service.config.calibration_curve_type = "monotone_spline"
    src_service.config.rating_precision = 3
    src_service.config.min_comparisons_for_rating = 3
    src_service.config.reference_characters = [
        ReferenceCharacter(character_id="c4", target_rating=2.0),
        ReferenceCharacter(character_id="c2", target_rating=6.8),
        ReferenceCharacter(character_id="c1", target_rating=9.2),
    ]
    src_service.db.save_config(src_service.config)
    src_service.recalculate(create_snapshot=True)

    original_rankings = {r["id"]: r for r in src_service.get_rankings()}
    assert abs(original_rankings["c4"]["rating"] - 2.0) < 1e-3
    assert abs(original_rankings["c2"]["rating"] - 6.8) < 1e-3
    assert abs(original_rankings["c1"]["rating"] - 9.2) < 1e-3

    # Export lean archive and confirm derived count fields were pruned
    archive_json = src_service.export_system_archive()
    archive_data = json.loads(archive_json)
    snap_entry = archive_data["snapshots"][0]["ratings_data"]["c1"]
    assert "comparisons_count" not in snap_entry
    assert "wins_count" not in snap_entry

    # Restore into a fresh service with a different DB
    dst_db_path = tmp_path / "dst.db"
    dst_service = RatingService(dst_db_path)
    summary = dst_service.restore_system_archive(archive_json)
    assert summary == {
        "characters_restored": 4,
        "comparisons_restored": 8,
        "snapshots_restored": 1,
    }

    # Check both immediate post-restore state and fresh cold-start restart
    for label, svc in [("post-restore", dst_service), ("after-restart", RatingService(dst_db_path))]:
        restored = {r["id"]: r for r in svc.get_rankings()}
        assert svc.config.calibration_mode == CalibrationMode.REFERENCE_CHARACTERS, label
        assert svc.config.calibration_curve_type == "monotone_spline", label
        for cid, orig in original_rankings.items():
            got = restored[cid]
            assert got["comparisons_count"] == orig["comparisons_count"], (label, cid)
            assert got["wins_count"] == orig["wins_count"], (label, cid)
            assert got["losses_count"] == orig["losses_count"], (label, cid)
            assert got["ties_count"] == orig["ties_count"], (label, cid)
            assert got["is_provisional"] == orig["is_provisional"], (label, cid)
            assert abs(got["rating"] - orig["rating"]) < 1e-3, (label, cid, got["rating"], orig["rating"])

    # Restoring an empty archive must clear stale in-memory state
    empty_archive = json.dumps({
        "archive_format_version": 1,
        "characters": [],
        "comparisons": [],
        "snapshots": [],
    })
    dst_service.restore_system_archive(empty_archive)
    assert dst_service.get_rankings() == []
    assert dst_service._cached_estimation is None
    assert dst_service._cached_ratings == {}
