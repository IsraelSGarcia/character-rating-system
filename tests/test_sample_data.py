"""Unit tests for the curated anime sample collection (AoT, Demon Slayer, JJK)."""

import pytest

from character_rating.sample_data import (
    SAMPLE_ANIME_CHARACTERS,
    get_available_series,
    get_sample_collection,
    select_sample_characters,
)
from character_rating.service import RatingService
from character_rating.storage.collection_io import CollectionIO


def test_sample_characters_count_and_series():
    """Verify total character count and series distribution."""
    assert len(SAMPLE_ANIME_CHARACTERS) == 30
    series = get_available_series()
    assert series == ["Attack on Titan", "Demon Slayer", "Jujutsu Kaisen"]

    for s in series:
        chars = [c for c in SAMPLE_ANIME_CHARACTERS if c["attributes"]["Series"] == s]
        assert len(chars) == 10
        for c in chars:
            assert c["name"]
            assert c["attributes"]["Series"] == s
            assert c["attributes"]["Role"]


def test_select_sample_characters_balanced_selection():
    """Verify selecting N characters balances evenly across series."""
    # 6 characters -> 2 from each series
    sel_6 = select_sample_characters(count=6)
    assert len(sel_6) == 6
    counts_6 = {s: sum(1 for c in sel_6 if c["attributes"]["Series"] == s) for s in get_available_series()}
    assert counts_6 == {"Attack on Titan": 2, "Demon Slayer": 2, "Jujutsu Kaisen": 2}

    # 12 characters -> 4 from each series
    sel_12 = select_sample_characters(count=12)
    assert len(sel_12) == 12
    counts_12 = {s: sum(1 for c in sel_12 if c["attributes"]["Series"] == s) for s in get_available_series()}
    assert counts_12 == {"Attack on Titan": 4, "Demon Slayer": 4, "Jujutsu Kaisen": 4}

    # Custom series filter
    sel_custom = select_sample_characters(count=8, series_filter=["Attack on Titan", "Jujutsu Kaisen"])
    assert len(sel_custom) == 8
    series_present = set(c["attributes"]["Series"] for c in sel_custom)
    assert series_present == {"Attack on Titan", "Jujutsu Kaisen"}


def test_sample_collection_schema_validation():
    """Verify sample collection conforms strictly to collection schema."""
    coll = get_sample_collection()
    assert coll["version"] == 2
    assert len(coll["items"]) == 30

    import json
    parsed = CollectionIO.validate_and_parse(json.dumps(coll))
    assert len(parsed.characters) == 30
    assert len(parsed.warnings) == 0


def test_service_load_sample_characters(tmp_path):
    """Verify service can load configurable sample characters into database."""
    db_file = tmp_path / "test_sample.db"
    service = RatingService(db_file)

    # Load 9 characters (3 from each series)
    res = service.load_sample_characters(count=9, reset_existing=True)
    assert res["status"] == "ok"
    assert res["characters_loaded"] == 9

    chars = service.db.get_characters()
    assert len(chars) == 9

    # Check next pair is ready
    pair = service.get_next_pair()
    assert pair is not None
    assert pair["char1"]["id"]
    assert pair["char2"]["id"]
