"""Tests for the general open-web character image search engine."""

from unittest.mock import MagicMock, patch
import json
import pytest

from character_rating.image_search import (
    derive_fandom_subdomains,
    find_best_character_image,
    score_candidate,
    search_character_images,
    search_fandom_direct,
    search_open_mediawiki_network,
    search_open_web_api,
)
from character_rating.storage.image_cache import ImageCache


def test_search_open_web_api_mocked():
    """Verify Tier 1 open-web search index extraction."""
    open_web_payload = {
        "Heading": "Eren Yeager",
        "Image": "/i/9758600fc03c0ae3.png",
        "Abstract": "Eren Yeager is the protagonist of the Attack on Titan series.",
        "AbstractURL": "https://en.wikipedia.org/wiki/Eren_Yeager",
    }
    with patch("character_rating.image_search._safe_urlopen") as mock_url:
        mock_url.return_value = json.dumps(open_web_payload).encode("utf-8")
        results = search_open_web_api("Eren Yeager", series="Attack on Titan")
        assert len(results) == 1
        assert results[0]["title"] == "Eren Yeager"
        assert "9758600fc03c0ae3.png" in results[0]["url"]
        assert "Open Web" in results[0]["source"]
        assert results[0]["score"] >= 0.85


def test_search_open_mediawiki_network_mocked():
    """Verify open MediaWiki network search across franchise and indie game wikis."""
    wiki_payload = {
        "query": {
            "pages": {
                "4941": {
                    "index": 1,
                    "title": "Lindamea",
                    "original": {
                        "source": "https://static.wikitide.net/blacksoulswiki/2/2e/Lindamea.jpg"
                    },
                }
            }
        }
    }

    with patch("character_rating.image_search._safe_urlopen") as mock_urlopen:
        mock_urlopen.return_value = json.dumps(wiki_payload).encode("utf-8")
        results = search_open_mediawiki_network("Lindamea", series="Black Souls", limit=2)
        assert len(results) >= 1
        assert results[0]["title"] == "Lindamea"
        assert "Lindamea.jpg" in results[0]["url"]
        assert "blacksouls" in results[0]["source"].lower()


def test_search_fandom_direct_mocked():
    """Verify Fandom MediaWiki generator search extraction."""
    fandom_payload = {
        "query": {
            "pages": {
                "501": {
                    "index": 1,
                    "title": "Kraft Lawrence",
                    "original": {
                        "source": "https://static.wikia.nocookie.net/spiceandwolf/images/lawrence.png"
                    },
                }
            }
        }
    }
    with patch("character_rating.image_search._safe_urlopen") as mock_url:
        mock_url.return_value = json.dumps(fandom_payload).encode("utf-8")
        results = search_fandom_direct("Kraft Lawrence", series="Spice and Wolf", limit=1)
        assert len(results) == 1
        assert "lawrence.png" in results[0]["url"]
        assert "fandom" in results[0]["source"].lower()


def test_find_best_character_image_empty_query():
    """Verify empty or whitespace query returns None safely without network calls."""
    assert find_best_character_image("") is None
    assert find_best_character_image("   ") is None
    assert search_character_images("") == []


def test_find_best_character_image_mocked():
    """Verify find_best_character_image returns the top candidate meeting threshold."""
    mock_item = {
        "title": "Geralt of Rivia",
        "url": "https://static.wikia.nocookie.net/witcher/images/geralt.jpg",
        "source": "Fandom (witcher)",
        "description": "The Witcher protagonist",
        "score": 0.88,
    }
    with patch("character_rating.image_search.search_character_images", return_value=[mock_item]):
        best = find_best_character_image("Geralt", "The Witcher")
        assert best is not None
        assert best["title"] == "Geralt of Rivia"
        assert best["url"] == "https://static.wikia.nocookie.net/witcher/images/geralt.jpg"


def test_derive_fandom_subdomains():
    """Verify series names map to candidate wiki subdomains across all fiction."""
    assert "spiceandwolf" in derive_fandom_subdomains("Spice and Wolf")
    assert "berserk" in derive_fandom_subdomains("Berserk")
    assert "masseffect" in derive_fandom_subdomains("Mass Effect")
    assert "blacksouls" in derive_fandom_subdomains("Black Souls")
    assert "classroomoftheelite" in derive_fandom_subdomains("Classroom of the Elite")
    assert "demonslayer" in derive_fandom_subdomains("Demon Slayer: Kimetsu no Yaiba")
    assert derive_fandom_subdomains("") == []


def test_image_cache_filesystem(tmp_path):
    """Verify local image caching and retrieval."""
    cache = ImageCache(cache_dir=tmp_path / "img_cache")
    assert cache.get_cached_path("char_123") is None

    # Mock download and cache
    fake_png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 200
    with patch("urllib.request.urlopen") as mock_open:
        mock_resp = MagicMock()
        mock_resp.read.return_value = fake_png_bytes
        mock_open.return_value.__enter__.return_value = mock_resp

        cached_url = cache.cache_image_from_url("char_123", "https://example.com/portrait.png")
        assert cached_url == "/api/characters/char_123/image-file"

    local_path = cache.get_cached_path("char_123")
    assert local_path is not None
    assert local_path.exists()
    assert local_path.read_bytes() == fake_png_bytes
    assert cache.get_cached_url("char_123").startswith("/api/characters/char_123/image-file?v=")

    # Test clear_cache
    removed = cache.clear_cache()
    assert removed == 1
    assert cache.get_cached_path("char_123") is None


def test_score_candidate_penalties_and_franchise():
    """Verify multi-candidate scoring: franchise matching, transliterations, and negative penalties."""
    # 1. Authentic character vs live action
    anime_spike = {
        "title": "Spike Spiegel",
        "media_titles": ["Cowboy Bebop"],
        "source": "Fandom (cowboybebop)",
        "url": "https://static.wikia.nocookie.net/cowboybebop/spike.jpg",
    }
    live_action_spike = {
        "title": "Spike Spiegel (Netflix)",
        "description": "Portrayed by John Cho in live-action adaptation",
        "source": "Fandom",
        "url": "https://static.wikia.nocookie.net/netflix_spike.jpg",
    }
    s_anime = score_candidate(anime_spike, "Spike Spiegel", "Cowboy Bebop")
    s_live = score_candidate(live_action_spike, "Spike Spiegel", "Cowboy Bebop")
    assert s_anime >= 0.85
    assert s_live < 0.20
    assert s_anime > s_live

    # 2. Authentic character vs city/geographical place
    holo_char = {
        "title": "Holo",
        "media_titles": ["Spice and Wolf"],
        "source": "Fandom (spiceandwolf)",
        "url": "https://static.wikia.nocookie.net/holo.jpg",
    }
    holo_city = {
        "title": "Holo (city)",
        "description": "Holo is a municipality and city in Rogaland, Norway",
        "source": "Wikipedia",
        "url": "https://upload.wikimedia.org/holo_map.png",
    }
    s_char = score_candidate(holo_char, "Holo", "Spice and Wolf")
    s_city = score_candidate(holo_city, "Holo", "Spice and Wolf")
    assert s_char >= 0.85
    assert s_city < 0.0
    assert s_char > s_city

    # 3. Transliteration matching (Gojo / Gojou, Tanjiro / Tanjirou)
    gojo_cand = {
        "title": "Satoru Gojou",
        "media_titles": ["JUJUTSU KAISEN"],
        "source": "Fandom (jujutsu-kaisen)",
        "url": "https://static.wikia.nocookie.net/gojo.png",
    }
    s_gojo = score_candidate(gojo_cand, "Satoru Gojo", "Jujutsu Kaisen")
    assert s_gojo >= 0.85

    tanjiro_cand = {
        "title": "Tanjirou Kamado",
        "media_titles": ["Demon Slayer: Kimetsu no Yaiba"],
        "source": "Fandom (kimetsu-no-yaiba)",
        "url": "https://static.wikia.nocookie.net/tanjiro.png",
    }
    s_tanjiro = score_candidate(tanjiro_cand, "Tanjiro Kamado", "Demon Slayer")
    assert s_tanjiro >= 0.85

    # 4. Single-token mismatch penalty on multi-word name
    # e.g. "Black" matched against "Black Vanguard Lindamea"
    black_pokemon = {
        "title": "Black",
        "description": "Black is a young man who aspires to be Champion of Unova",
        "source": "Wikipedia",
        "url": "https://upload.wikimedia.org/black_pokemon.jpg",
    }
    s_wrong_black = score_candidate(black_pokemon, "Black Vanguard Lindamea", "Black Souls")
    assert s_wrong_black < 0.30


def test_score_candidate_contradiction_rejection_and_unicode():
    """Verify Unicode NFKD macron handling and rejection of conflicting family members."""
    # 1. Shōya Ishida must score high for Ishida Shouya
    shoya_cand = {
        "title": "Shōya Ishida",
        "media_titles": ["Koe no Katachi"],
        "source": "Fandom (koenokatachi)",
        "url": "https://static.wikia.nocookie.net/koenokatachi/images/0/01/IshidaTemplate.png",
    }
    s_shoya = score_candidate(shoya_cand, "Ishida Shouya", "Koe no Katachi")
    assert s_shoya >= 0.85

    # 2. Maria Ishida (relative sharing surname but contradictory given name) must be rejected
    maria_cand = {
        "title": "Maria Ishida",
        "media_titles": ["Koe no Katachi"],
        "source": "Fandom (koenokatachi)",
        "url": "https://static.wikia.nocookie.net/koenokatachi/images/4/43/Maria_Ishida.jpg",
    }
    s_maria = score_candidate(maria_cand, "Ishida Shouya", "Koe no Katachi")
    assert s_maria < 0.0

    # 3. Alphonse Elric vs Edward Elric must be rejected
    alphonse_cand = {
        "title": "Alphonse Elric",
        "media_titles": ["Fullmetal Alchemist"],
        "source": "Fandom (fma)",
        "url": "https://static.wikia.nocookie.net/fma/alphonse.png",
    }
    s_alphonse = score_candidate(alphonse_cand, "Edward Elric", "Fullmetal Alchemist")
    assert s_alphonse < 0.0

    # 4. Unicode macron equivalence: Kiyotaka Ayanokōji vs Ayanokouji Kiyotaka
    ayanokoji_cand = {
        "title": "Kiyotaka Ayanokōji",
        "media_titles": ["Classroom of the Elite"],
        "source": "Fandom (you-zitsu)",
        "url": "https://static.wikia.nocookie.net/you-zitsu/ayanokoji.png",
    }
    s_ayanokoji = score_candidate(ayanokoji_cand, "Ayanokouji Kiyotaka", "Classroom of the Elite")
    assert s_ayanokoji >= 0.85


def test_quality_penalties_and_anilist_wikipedia_mocked():
    """Verify curated AniList/Wikipedia retrieval and penalties on fanart/merch/covers/thumbnails."""
    from character_rating.image_search import search_anilist_character, search_wikipedia_images

    # 1. Penalize fanart, merch, character sheets, and YouTube thumbnails
    merch = {
        "title": "Naoya Zenin Nendoroid Figure",
        "source": "Open Web Images (DuckDuckGo)",
        "url": "https://www.gundamplanet.com/nendoroid.jpg",
    }
    fanart = {
        "title": "Makise Kurisu by artist on DeviantArt",
        "source": "Open Web Images (DuckDuckGo)",
        "url": "https://images-wixmp.com/kurisu.jpg",
    }
    yt_thumb = {
        "title": "Vivien Hugo Blue Lock",
        "source": "Open Web Images (DuckDuckGo)",
        "url": "https://i.ytimg.com/vi/abc/hqdefault.jpg",
    }
    figurine = {
        "title": "Gojou Satoru Jujutsu Kaisen",
        "source": "Open Web Images (DuckDuckGo)",
        "url": "https://images.example.com/figurine-jujutsu-kaisen-gojo-satoru.jpg",
    }
    assert score_candidate(merch, "Zen'in Naoya", "Jujutsu Kaisen") < 0.45
    assert score_candidate(fanart, "Makise Kurisu", "Steins;Gate") < 0.45
    assert score_candidate(yt_thumb, "Vivien Hugo", "Blue Lock") < 0.45
    assert score_candidate(figurine, "Gojou Satoru", "Jujutsu Kaisen") < 0.45

    # 2. AniList alias + spelling variant + popularity matching
    anilist_payload = {
        "data": {
            "Page": {
                "characters": [
                    {
                        "id": 319339,
                        "name": {"full": "Yatsuka no Tsurugi Ikaishinshou Makora", "alternative": ["Mahoraga"]},
                        "favourites": 192,
                        "siteUrl": "https://anilist.co/character/319339",
                        "image": {"large": "https://s4.anilist.co/file/anilistcdn/character/large/b319339.png"},
                        "media": {"nodes": [{"title": {"romaji": "Jujutsu Kaisen", "english": "Jujutsu Kaisen"}, "synonyms": []}]},
                    }
                ]
            }
        }
    }
    with patch("character_rating.image_search._safe_urlopen", return_value=json.dumps(anilist_payload).encode("utf-8")):
        res = search_anilist_character("Mahoraga", series="Jujutsu Kaisen", limit=4)
        assert len(res) == 1
        assert res[0]["source"] == "AniList"
        assert res[0]["score"] >= 0.90

    # 3. Wikipedia REST summary retrieval
    wp_search = {"query": {"search": [{"title": "Nightwing"}]}}
    wp_summary = {
        "title": "Nightwing",
        "description": "DC Comics superhero",
        "extract": "Nightwing is a superhero in DC Comics.",
        "originalimage": {"source": "https://upload.wikimedia.org/wikipedia/en/8/8b/Nightwing.png", "width": 250, "height": 400},
        "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Nightwing"}},
    }
    with patch(
        "character_rating.image_search._safe_urlopen",
        side_effect=[json.dumps(wp_search).encode("utf-8"), json.dumps(wp_summary).encode("utf-8")],
    ):
        wp_res = search_wikipedia_images("Nightwing", series="Nightwing", limit=4)
        assert len(wp_res) == 1
        assert wp_res[0]["source"] == "Wikipedia"
        assert wp_res[0]["score"] >= 0.90
