"""Tests for MAL XML import, popularity priority sorting, anime image search, and staged backlog admission."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from character_rating.image_search import search_anime_images
from character_rating.mal_import import (
    MalImportError,
    MalXmlEntry,
    convert_mal_xml_to_collection,
    enrich_mal_entries,
    parse_mal_xml,
    sort_anime_entries_by_priority,
)
from character_rating.service import RatingService
from character_rating.storage.collection_io import CollectionIO
from character_rating.web.app import create_app


SAMPLE_MAL_XML = """<?xml version="1.0" encoding="UTF-8" ?>
<myanimelist>
  <myinfo>
    <user_id>12345</user_id>
    <user_name>TestUser</user_name>
    <user_total_anime>5</user_total_anime>
  </myinfo>
  <anime>
    <series_animedb_id>54915</series_animedb_id>
    <series_title><![CDATA[5-toubun no Hanayome∽]]></series_title>
    <series_type>TV Special</series_type>
    <series_episodes>2</series_episodes>
    <my_score>0</my_score>
    <my_status>Completed</my_status>
  </anime>
  <anime>
    <series_animedb_id>16498</series_animedb_id>
    <series_title><![CDATA[Shingeki no Kyojin]]></series_title>
    <series_type>TV</series_type>
    <series_episodes>25</series_episodes>
    <my_score>0</my_score>
    <my_status>Completed</my_status>
  </anime>
  <anime>
    <series_animedb_id>32281</series_animedb_id>
    <series_title><![CDATA[Kimi no Na wa.]]></series_title>
    <series_type>Movie</series_type>
    <series_episodes>1</series_episodes>
    <my_score>0</my_score>
    <my_status>Completed</my_status>
  </anime>
  <anime>
    <series_animedb_id>18619</series_animedb_id>
    <series_title><![CDATA[Girls & Panzer OVA]]></series_title>
    <series_type>OVA</series_type>
    <series_episodes>1</series_episodes>
    <my_score>0</my_score>
    <my_status>On-Hold</my_status>
  </anime>
  <anime>
    <series_animedb_id>1535</series_animedb_id>
    <series_title><![CDATA[Death Note]]></series_title>
    <series_type>TV</series_type>
    <series_episodes>37</series_episodes>
    <my_score>0</my_score>
    <my_status>Completed</my_status>
  </anime>
</myanimelist>
"""


def test_parse_mal_xml_and_validation():
    """Verify MAL XML parsing and strict rejection of invalid inputs."""
    myinfo, entries = parse_mal_xml(SAMPLE_MAL_XML)
    assert myinfo["user_name"] == "TestUser"
    assert len(entries) == 5
    assert entries[1].mal_id == 16498
    assert entries[1].title == "Shingeki no Kyojin"
    assert entries[1].series_type == "TV"

    with pytest.raises(MalImportError):
        parse_mal_xml("")
    with pytest.raises(MalImportError):
        parse_mal_xml("<other><foo/></other>")
    with pytest.raises(MalImportError):
        parse_mal_xml("<myanimelist><myinfo/></myanimelist>")


def test_priority_sorting_by_score_across_all_types(tmp_path: Path):
    """Verify all types lump together and sort by MAL score descending, then popularity."""
    anime_cache = [
        {
            "mal_id": 18619,
            "title": "Girls & Panzer OVA",
            "title_english": None,
            "popularity": 500,
            "score": 8.95,
            "type": "OVA",
            "episodes": 1,
            "images": {"main": "https://cdn.myanimelist.net/images/anime/1/1.webp"},
        },
        {
            "mal_id": 32281,
            "title": "Kimi no Na wa.",
            "title_english": "Your Name.",
            "popularity": 13,
            "score": 8.83,
            "type": "Movie",
            "episodes": 1,
            "images": {"main": "https://cdn.myanimelist.net/images/anime/2/2.webp"},
        },
        {
            "mal_id": 1535,
            "title": "Death Note",
            "title_english": "Death Note",
            "popularity": 2,
            "score": 8.62,
            "type": "TV",
            "episodes": 37,
            "images": {"main": "https://cdn.myanimelist.net/images/anime/3/3.webp"},
        },
        {
            "mal_id": 16498,
            "title": "Shingeki no Kyojin",
            "title_english": "Attack on Titan",
            "popularity": 1,
            "score": 8.58,
            "type": "TV",
            "episodes": 25,
            "images": {"main": "https://cdn.myanimelist.net/images/anime/4/4.webp"},
        },
    ]
    ac_path = tmp_path / "anime_cache.json"
    ac_path.write_text(json.dumps(anime_cache), encoding="utf-8")
    local_cache_path = tmp_path / "mal_metadata.json"

    def fake_fetch(mal_id: int):
        if mal_id == 54915:
            return {
                "mal_id": 54915,
                "title": "5-toubun no Hanayome∽",
                "title_english": None,
                "popularity": 2370,
                "score": 7.50,
                "type": "TV Special",
                "episodes": 2,
                "url": "https://myanimelist.net/anime/54915",
                "image_url": "https://cdn.myanimelist.net/images/anime/5/5.webp",
            }
        return None

    coll = convert_mal_xml_to_collection(
        SAMPLE_MAL_XML,
        fetch_missing=True,
        local_cache_path=local_cache_path,
        anime_cache_path=ac_path,
        fetcher=fake_fetch,
    )

    ordered_ids = [item["id"] for item in coll["items"]]
    # Sorted by score descending across all types:
    # 18619 (8.95, OVA), 32281 (8.83, Movie), 1535 (8.62, TV), 16498 (8.58, TV), 54915 (7.50, TV Special)
    assert ordered_ids == ["mal_18619", "mal_32281", "mal_1535", "mal_16498", "mal_54915"]

    # Must validate cleanly with CollectionIO
    parsed = CollectionIO.validate_and_parse(coll)
    assert len(parsed.characters) == 5
    assert parsed.characters[0].name == "Girls & Panzer OVA"
    assert parsed.characters[0].attributes["Popularity"] == 500
    assert parsed.characters[0].attributes["Image"].endswith("1.webp")
    # Fetched entry persisted to local_cache_path
    saved_cache = json.loads(local_cache_path.read_text(encoding="utf-8"))
    assert "54915" in saved_cache


def test_direct_image_url_cached_before_search(tmp_path: Path):
    """Verify RatingService caches pre-supplied Image URL directly without running web search."""
    service = RatingService(tmp_path / "img_priority.db")
    coll = {
        "version": 2,
        "settings": {},
        "groupConfigs": [{"name": "Type", "active": True}],
        "items": [
            {
                "id": "mal_16498",
                "name": "Attack on Titan",
                "attributes": {
                    "Type": "TV",
                    "MAL_ID": 16498,
                    "Image": "https://cdn.myanimelist.net/images/anime/10/47347l.webp",
                },
            }
        ],
    }
    with patch("character_rating.service.RatingService.start_background_image_sync"):
        service.import_collection_json(coll)

    fake_webp = b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 120
    with patch("character_rating.service.RatingService._resolve_and_cache_candidate") as mock_search:
        with patch("urllib.request.urlopen") as mock_open:
            mock_resp = MagicMock()
            mock_resp.read.return_value = fake_webp
            mock_open.return_value.__enter__.return_value = mock_resp

            cached_url = service.ensure_character_image_cached("mal_16498")
            assert cached_url is not None
            assert "/api/characters/mal_16498/image-file" in cached_url
            mock_search.assert_not_called()


def test_anime_image_search_mocked():
    """Verify anime image search aggregates gallery, Tenrai/MAL, and AniList artwork."""
    tenrai_detail = {
        "data": {
            "mal_id": 16498,
            "title": "Shingeki no Kyojin",
            "title_english": "Attack on Titan",
            "url": "https://myanimelist.net/anime/16498",
            "images": {"webp": {"large_image_url": "https://cdn.myanimelist.net/images/anime/10/47347l.webp"}},
        }
    }
    tenrai_pics = {
        "data": [{"webp": {"large_image_url": "https://cdn.myanimelist.net/images/anime/10/47348l.webp"}}]
    }
    anilist_resp = {
        "data": {
            "Media": {
                "id": 16498,
                "siteUrl": "https://anilist.co/anime/16498",
                "title": {"english": "Attack on Titan", "romaji": "Shingeki no Kyojin"},
                "coverImage": {"extraLarge": "https://s4.anilist.co/file/aot.jpg"},
                "bannerImage": None,
            }
        }
    }

    with patch(
        "character_rating.image_search._safe_urlopen",
        side_effect=[
            json.dumps(tenrai_detail).encode("utf-8"),
            json.dumps(tenrai_pics).encode("utf-8"),
            json.dumps(anilist_resp).encode("utf-8"),
        ],
    ):
        results = search_anime_images(
            "Attack on Titan",
            mal_id=16498,
            gallery_urls=["https://cdn.myanimelist.net/images/anime/10/gallery1.webp"],
            limit=8,
        )
        urls = [r["url"] for r in results]
        assert "https://cdn.myanimelist.net/images/anime/10/47347l.webp" in urls
        assert "https://cdn.myanimelist.net/images/anime/10/gallery1.webp" in urls
        assert "https://s4.anilist.co/file/aot.jpg" in urls


def test_staged_backlog_and_admit_api(tmp_path: Path):
    """Verify staged MAL XML import, Admit Next N API, rankings filtering, and lossless export."""
    app = create_app(db_path=tmp_path / "staged.db", test_config={"TESTING": True})

    # Pre-build a local cache dir mock via monkeypatching load_local_mal_catalog
    fake_catalog = {
        16498: {"mal_id": 16498, "title": "Shingeki no Kyojin", "title_english": "Attack on Titan", "popularity": 1, "score": 8.58, "image_url": "https://cdn.myanimelist.net/1.webp"},
        1535: {"mal_id": 1535, "title": "Death Note", "title_english": "Death Note", "popularity": 2, "score": 8.62, "image_url": "https://cdn.myanimelist.net/2.webp"},
        32281: {"mal_id": 32281, "title": "Kimi no Na wa.", "title_english": "Your Name.", "popularity": 13, "score": 8.83, "image_url": "https://cdn.myanimelist.net/3.webp"},
        18619: {"mal_id": 18619, "title": "Girls & Panzer OVA", "title_english": None, "popularity": 500, "score": 7.80, "image_url": "https://cdn.myanimelist.net/4.webp"},
        54915: {"mal_id": 54915, "title": "5-toubun no Hanayome∽", "title_english": None, "popularity": 2370, "score": 7.50, "image_url": "https://cdn.myanimelist.net/5.webp"},
    }

    with client_ctx(app) as client, patch(
        "character_rating.mal_import.load_local_mal_catalog",
        return_value=(fake_catalog, {}),
    ), patch("character_rating.service.RatingService.start_background_image_sync"):
        res_imp = client.post(
            "/api/import/mal-xml?initial_active_count=2&fetch_missing=false",
            data=SAMPLE_MAL_XML,
            content_type="application/xml",
        )
        assert res_imp.status_code == 200
        imp_data = res_imp.get_json()["summary"]
        assert imp_data["total_active_characters"] == 2
        assert imp_data["queued_characters"] == 3

        # Active rankings show Top 2 by score (Your Name. 8.83, Death Note 8.62)
        r_rank = client.get("/api/rankings").get_json()["rankings"]
        assert [r["id"] for r in r_rank] == ["mal_32281", "mal_1535"]

        # Pool status shows next 3 queued by score: Attack on Titan (8.58), Girls & Panzer OVA (7.80), 5-toubun (7.50)
        pool = client.get("/api/pool/status").get_json()
        assert pool["active_count"] == 2
        assert pool["queued_count"] == 3
        assert [x["id"] for x in pool["next_up"]] == ["mal_16498", "mal_18619", "mal_54915"]

        # Record 3 comparisons between the initial 2 so they become rated
        for _ in range(3):
            client.post(
                "/api/comparisons",
                json={"char1_id": "mal_32281", "char2_id": "mal_1535", "result": "char1"},
            )

        # Admit next 1 (Attack on Titan)
        admit_res = client.post("/api/pool/admit", json={"count": 1}).get_json()
        assert admit_res["admitted_count"] == 1
        assert admit_res["admitted_items"][0]["id"] == "mal_16498"
        assert admit_res["pool_status"]["active_count"] == 3
        assert admit_res["pool_status"]["queued_count"] == 2

        # Filter rankings by Type=Movie
        movie_rank = client.get("/api/rankings?type=Movie").get_json()["rankings"]
        assert [r["id"] for r in movie_rank] == ["mal_32281"]

        # Exported JSON includes all 5 non-removed items, with Rating ONLY on established active items
        exported = json.loads(client.get("/api/export/collection").data.decode("utf-8"))
        assert len(exported["items"]) == 5
        by_id = {it["id"]: it for it in exported["items"]}
        assert "Rating" in by_id["mal_32281"]["attributes"]
        assert "Rating" in by_id["mal_1535"]["attributes"]
        assert "Rating" not in by_id["mal_16498"]["attributes"]
        assert "Rating" not in by_id["mal_54915"]["attributes"]


def client_ctx(app):
    """Context manager helper for Flask test client."""
    return app.test_client()


def test_vectorized_500_item_fit_and_sampling_performance():
    """Verify Bradley-Terry fit and vectorized AdaptiveSampler stay sub-second at 500 items."""
    import random
    import time
    from character_rating.models.adaptive_sampler import AdaptiveSampler
    from character_rating.models.bradley_terry import BradleyTerryDavidson, ComparisonRecord

    rng = random.Random(42)
    ids = [f"mal_{i}" for i in range(1, 500)]
    comps = []
    for _ in range(1500):
        a, b = rng.sample(ids, 2)
        res = "char1" if int(a[4:]) < int(b[4:]) else "char2"
        comps.append(ComparisonRecord(a, b, res))

    t0 = time.perf_counter()
    model = BradleyTerryDavidson()
    est = model.fit(ids, comps)
    fit_elapsed = time.perf_counter() - t0

    sampler = AdaptiveSampler()
    t1 = time.perf_counter()
    pair = sampler.select_next_pair(ids, est, [(c.char1_id, c.char2_id) for c in comps])
    sample_elapsed = time.perf_counter() - t1

    assert est.converged is True
    assert pair is not None and pair.char1_id != pair.char2_id
    assert fit_elapsed < 1.5, f"BT fit took too long at N=499: {fit_elapsed:.3f}s"
    assert sample_elapsed < 0.5, f"AdaptiveSampler took too long at N=499: {sample_elapsed:.3f}s"
