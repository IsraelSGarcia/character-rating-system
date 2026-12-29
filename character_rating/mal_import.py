"""MyAnimeList XML importer, popularity sorter, and metadata/image resolver.

Converts MyAnimeList XML watch-list exports (`<myanimelist>`) into standard
CollectionIO JSON structures, enriching entries with popularity rankings and
direct MyAnimeList cover image URLs from local caches or public anime APIs
(Tenrai / Jikan v4).
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

TENRAI_API_BASE = "https://api.tenrai.org/v1"
JIKAN_API_BASE = "https://api.jikan.moe/v4"
APP_USER_AGENT = "CharacterRatingApp/2.0 (Anime List Rating Importer)"

TV_AND_MOVIE_TYPES = frozenset({"tv", "movie"})
UNRANKED_POPULARITY_SENTINEL = 10**9
DEFAULT_LOCAL_MAL_CACHE_PATH = Path("data") / "cache" / "mal_metadata.json"
DEFAULT_INITIAL_ACTIVE_COUNT = 25


class MalImportError(ValueError):
    """Raised when a MyAnimeList XML file cannot be parsed or validated."""


@dataclass
class MalXmlEntry:
    """Normalized entry parsed from a MyAnimeList XML export."""

    mal_id: int
    title: str
    series_type: str
    episodes: int
    my_status: str
    my_score: int
    my_watched_episodes: int
    my_times_watched: int
    my_start_date: Optional[str] = None
    my_finish_date: Optional[str] = None
    title_english: Optional[str] = None
    popularity: Optional[int] = None
    mal_rank: Optional[int] = None
    mal_score: Optional[float] = None
    image_url: Optional[str] = None
    mal_url: Optional[str] = None
    gallery_images: List[str] = field(default_factory=list)

    @property
    def is_tv_or_movie(self) -> bool:
        """Return True if entry belongs to the primary TV/Movie tier."""
        return self.series_type.strip().lower() in TV_AND_MOVIE_TYPES


def _clean_opt_str(val: Optional[str]) -> Optional[str]:
    """Strip text and convert empty or zero-date strings to None."""
    if val is None:
        return None
    cleaned = val.strip()
    if not cleaned or cleaned == "0000-00-00":
        return None
    return cleaned


def _safe_int(val: Optional[str], default: int = 0) -> int:
    """Parse integer text safely with a fallback default."""
    if val is None:
        return default
    try:
        return int(val.strip())
    except (ValueError, AttributeError):
        return default


def parse_mal_xml(xml_content: str) -> Tuple[Dict[str, Any], List[MalXmlEntry]]:
    """Parse MyAnimeList XML content into user metadata and normalized anime entries.

    Args:
        xml_content: Raw XML text exported from MyAnimeList.

    Returns:
        Tuple of (myinfo_dict, entries_list).

    Raises:
        MalImportError: If XML is malformed, lacks `<myanimelist>`, or has no `<anime>` entries.
    """
    if not xml_content or not isinstance(xml_content, str):
        raise MalImportError("MAL XML content must be a non-empty string.")

    try:
        root = ET.fromstring(xml_content.strip())
    except ET.ParseError as exc:
        raise MalImportError(f"Malformed MAL XML syntax: {exc}") from exc

    if root.tag != "myanimelist":
        raise MalImportError(
            f"Unexpected XML root tag '{root.tag}'; expected '<myanimelist>'."
        )

    myinfo: Dict[str, Any] = {}
    info_el = root.find("myinfo")
    if info_el is not None:
        for child in info_el:
            if child.text is not None:
                myinfo[child.tag] = child.text.strip()

    entries: List[MalXmlEntry] = []
    seen_ids: set[int] = set()

    for anime_el in root.findall("anime"):
        mal_id = _safe_int(anime_el.findtext("series_animedb_id"), default=0)
        if mal_id <= 0:
            continue
        if mal_id in seen_ids:
            continue
        seen_ids.add(mal_id)

        title = (anime_el.findtext("series_title") or "").strip() or f"MAL #{mal_id}"
        series_type = (anime_el.findtext("series_type") or "Unknown").strip() or "Unknown"
        episodes = _safe_int(anime_el.findtext("series_episodes"), default=0)
        my_status = (anime_el.findtext("my_status") or "Unknown").strip() or "Unknown"
        my_score = _safe_int(anime_el.findtext("my_score"), default=0)
        my_watched_episodes = _safe_int(
            anime_el.findtext("my_watched_episodes"), default=0
        )
        my_times_watched = _safe_int(anime_el.findtext("my_times_watched"), default=0)

        entries.append(
            MalXmlEntry(
                mal_id=mal_id,
                title=title,
                series_type=series_type,
                episodes=episodes,
                my_status=my_status,
                my_score=my_score,
                my_watched_episodes=my_watched_episodes,
                my_times_watched=my_times_watched,
                my_start_date=_clean_opt_str(anime_el.findtext("my_start_date")),
                my_finish_date=_clean_opt_str(anime_el.findtext("my_finish_date")),
                mal_url=f"https://myanimelist.net/anime/{mal_id}",
            )
        )

    if not entries:
        raise MalImportError("No valid '<anime>' entries found in MAL XML.")

    return myinfo, entries


def _extract_image_from_api_payload(anime: Dict[str, Any]) -> Optional[str]:
    """Extract highest-resolution main cover URL from a Tenrai/Jikan anime object."""
    images = anime.get("images") or {}
    if isinstance(images.get("main"), str) and images["main"].startswith(("http://", "https://")):
        return images["main"].strip()

    for fmt in ("webp", "jpg"):
        fmt_obj = images.get(fmt) or {}
        for key in ("large_image_url", "image_url", "small_image_url"):
            val = fmt_obj.get(key)
            if isinstance(val, str) and val.startswith(("http://", "https://")):
                return val.strip()
    return None


def _normalize_catalog_record(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Normalize a catalog/API anime entry into a consistent cache dictionary."""
    mal_id = raw.get("mal_id")
    if not isinstance(mal_id, int):
        try:
            mal_id = int(mal_id)
        except (TypeError, ValueError):
            return None

    img = raw.get("image_url") or _extract_image_from_api_payload(raw)
    return {
        "mal_id": mal_id,
        "title": raw.get("title"),
        "title_english": raw.get("title_english"),
        "popularity": raw.get("popularity"),
        "rank": raw.get("rank"),
        "score": raw.get("score"),
        "type": raw.get("type"),
        "episodes": raw.get("episodes"),
        "url": raw.get("url") or f"https://myanimelist.net/anime/{mal_id}",
        "image_url": img,
    }


def _discover_sibling_anime_list_data_dir() -> Optional[Path]:
    """Locate optional sibling `anime-list/data` directory if present next to workspace."""
    repo_root = Path(__file__).resolve().parent.parent
    candidate = repo_root.parent / "anime-list" / "data"
    return candidate if candidate.is_dir() else None


def load_local_mal_catalog(
    local_cache_path: Optional[str | Path] = None,
    anime_cache_path: Optional[str | Path] = None,
    image_cache_path: Optional[str | Path] = None,
) -> Tuple[Dict[int, Dict[str, Any]], Dict[int, List[str]]]:
    """Load local MAL metadata and gallery image caches from disk.

    Reads (in priority order, updating newer keys):
    1. `anime_cache.json` (explicit path or sibling `anime-list/data/anime_cache.json`)
    2. `mal_metadata.json` (explicit `local_cache_path` or `data/cache/mal_metadata.json`)
    3. `image_cache.json` (explicit path or sibling `anime-list/data/image_cache.json`)
    """
    catalog: Dict[int, Dict[str, Any]] = {}
    galleries: Dict[int, List[str]] = {}

    sibling_dir = _discover_sibling_anime_list_data_dir()

    resolved_anime_cache = (
        Path(anime_cache_path)
        if anime_cache_path
        else (sibling_dir / "anime_cache.json" if sibling_dir else None)
    )
    if resolved_anime_cache and resolved_anime_cache.exists():
        try:
            raw_list = json.loads(resolved_anime_cache.read_text(encoding="utf-8"))
            if isinstance(raw_list, list):
                for item in raw_list:
                    if isinstance(item, dict):
                        norm = _normalize_catalog_record(item)
                        if norm:
                            catalog[norm["mal_id"]] = norm
        except Exception as exc:
            logger.warning(f"Failed reading anime cache '{resolved_anime_cache}': {exc}")

    resolved_local_cache = (
        Path(local_cache_path) if local_cache_path else DEFAULT_LOCAL_MAL_CACHE_PATH
    )
    if resolved_local_cache.exists():
        try:
            raw_obj = json.loads(resolved_local_cache.read_text(encoding="utf-8"))
            items_iter = (
                raw_obj.values()
                if isinstance(raw_obj, dict)
                else (raw_obj if isinstance(raw_obj, list) else [])
            )
            for item in items_iter:
                if isinstance(item, dict):
                    norm = _normalize_catalog_record(item)
                    if norm:
                        catalog[norm["mal_id"]] = norm
        except Exception as exc:
            logger.warning(f"Failed reading local MAL cache '{resolved_local_cache}': {exc}")

    resolved_image_cache = (
        Path(image_cache_path)
        if image_cache_path
        else (sibling_dir / "image_cache.json" if sibling_dir else None)
    )
    if resolved_image_cache and resolved_image_cache.exists():
        try:
            raw_gal = json.loads(resolved_image_cache.read_text(encoding="utf-8"))
            if isinstance(raw_gal, dict):
                for k, urls in raw_gal.items():
                    try:
                        mid = int(k)
                    except (TypeError, ValueError):
                        continue
                    if isinstance(urls, list):
                        clean_urls = [
                            u.strip()
                            for u in urls
                            if isinstance(u, str) and u.strip().startswith(("http://", "https://"))
                        ]
                        if clean_urls:
                            galleries[mid] = clean_urls
        except Exception as exc:
            logger.warning(f"Failed reading image cache '{resolved_image_cache}': {exc}")

    return catalog, galleries


def save_local_mal_catalog(
    catalog: Dict[int, Dict[str, Any]],
    local_cache_path: Optional[str | Path] = None,
) -> None:
    """Persist normalized MAL metadata cache dictionary to JSON."""
    target = Path(local_cache_path) if local_cache_path else DEFAULT_LOCAL_MAL_CACHE_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    serializable = {str(k): v for k, v in sorted(catalog.items())}
    target.write_text(json.dumps(serializable, indent=2, ensure_ascii=False), encoding="utf-8")


def _http_get_json(url: str, timeout: float = 8.0) -> Optional[Dict[str, Any]]:
    """Fetch JSON object from URL with standard headers."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": APP_USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_anime_metadata_by_id(
    mal_id: int,
    timeout: float = 8.0,
    max_retries: int = 3,
) -> Optional[Dict[str, Any]]:
    """Fetch anime metadata and cover URL by MAL ID (Tenrai first, Jikan v4 fallback)."""
    endpoints = (
        f"{TENRAI_API_BASE}/anime/{mal_id}",
        f"{JIKAN_API_BASE}/anime/{mal_id}",
    )
    for base_url in endpoints:
        delay = 0.6
        for attempt in range(max_retries):
            try:
                payload = _http_get_json(base_url, timeout=timeout)
                data = (payload or {}).get("data")
                if isinstance(data, dict):
                    norm = _normalize_catalog_record(data)
                    if norm:
                        return norm
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 429 and attempt < max_retries - 1:
                    time.sleep(delay)
                    delay = min(delay * 2.0, 4.0)
                    continue
                if exc.code == 404:
                    break
                logger.debug(f"HTTP {exc.code} fetching MAL ID {mal_id} from {base_url}")
                break
            except Exception as exc:
                logger.debug(f"Failed fetching MAL ID {mal_id} from {base_url}: {exc}")
                if attempt < max_retries - 1:
                    time.sleep(0.3)
                    continue
                break
    return None


def enrich_mal_entries(
    entries: Sequence[MalXmlEntry],
    fetch_missing: bool = True,
    local_cache_path: Optional[str | Path] = None,
    anime_cache_path: Optional[str | Path] = None,
    image_cache_path: Optional[str | Path] = None,
    fetcher: Optional[Callable[[int], Optional[Dict[str, Any]]]] = None,
    throttle_seconds: float = 0.25,
) -> List[MalXmlEntry]:
    """Enrich parsed MAL XML entries with popularity, English titles, and cover URLs.

    Uses local catalog caches first, then queries Tenrai/Jikan only for missing IDs
    when `fetch_missing` is True, persisting fetched records back to `local_cache_path`.
    """
    catalog, galleries = load_local_mal_catalog(
        local_cache_path=local_cache_path,
        anime_cache_path=anime_cache_path,
        image_cache_path=image_cache_path,
    )
    resolve_fn = fetcher or fetch_anime_metadata_by_id
    cache_dirty = False

    enriched: List[MalXmlEntry] = []
    for entry in entries:
        meta = catalog.get(entry.mal_id)
        if meta is None and fetch_missing:
            fetched = resolve_fn(entry.mal_id)
            if fetched:
                catalog[entry.mal_id] = fetched
                meta = fetched
                cache_dirty = True
            if throttle_seconds > 0:
                time.sleep(throttle_seconds)

        if meta:
            entry.title_english = meta.get("title_english") or entry.title_english
            if meta.get("popularity"):
                entry.popularity = int(meta["popularity"])
            if meta.get("rank"):
                entry.mal_rank = int(meta["rank"])
            if meta.get("score") is not None:
                try:
                    entry.mal_score = float(meta["score"])
                except (TypeError, ValueError):
                    pass
            if meta.get("image_url"):
                entry.image_url = meta["image_url"]
            if meta.get("url"):
                entry.mal_url = meta["url"]
            if entry.episodes <= 0 and meta.get("episodes"):
                try:
                    entry.episodes = int(meta["episodes"])
                except (TypeError, ValueError):
                    pass

        gal = galleries.get(entry.mal_id, [])
        if gal:
            entry.gallery_images = list(gal)
            if not entry.image_url:
                entry.image_url = gal[0]

        enriched.append(entry)

    if cache_dirty:
        try:
            save_local_mal_catalog(catalog, local_cache_path=local_cache_path)
        except Exception as exc:
            logger.warning(f"Could not save MAL metadata cache: {exc}")

    return enriched


def sort_anime_entries_by_priority(entries: Sequence[MalXmlEntry]) -> List[MalXmlEntry]:
    """Sort anime entries across all types by MAL score descending, then popularity ascending."""
    return sorted(
        entries,
        key=lambda e: (
            -(e.mal_score if (e.mal_score is not None and e.mal_score > 0) else -1.0),
            e.popularity if (e.popularity is not None and e.popularity > 0) else UNRANKED_POPULARITY_SENTINEL,
            e.mal_id,
        ),
    )


def build_anime_collection_dict(
    entries: Sequence[MalXmlEntry],
    myinfo: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Convert enriched, ordered MAL entries into a standard CollectionIO JSON dictionary."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    items: List[Dict[str, Any]] = []

    for entry in entries:
        display_name = (entry.title_english or entry.title).strip()
        attributes: Dict[str, Any] = {
            "Type": entry.series_type,
            "Episodes": entry.episodes,
            "Status": entry.my_status,
            "MAL_ID": entry.mal_id,
        }
        if entry.popularity is not None and entry.popularity > 0:
            attributes["Popularity"] = entry.popularity
        if entry.title and entry.title.strip().lower() != display_name.lower():
            attributes["Romaji"] = entry.title.strip()
        if entry.image_url:
            attributes["Image"] = entry.image_url

        item: Dict[str, Any] = {
            "id": f"mal_{entry.mal_id}",
            "name": display_name,
            "createdAt": now_iso,
            "updatedAt": now_iso,
            "attributes": attributes,
        }
        if entry.mal_url:
            item["malUrl"] = entry.mal_url
        if entry.gallery_images:
            item["galleryImages"] = entry.gallery_images
        if entry.mal_score is not None:
            item["malScore"] = entry.mal_score

        items.append(item)

    result: Dict[str, Any] = {
        "version": 2,
        "settings": {
            "sortLeavesBy": "Creation Date",
            "isReverse": False,
        },
        "groupConfigs": [
            {"name": "Type", "active": True},
            {"name": "Status", "active": False},
        ],
        "items": items,
    }
    if myinfo:
        result["malUserInfo"] = myinfo
    return result


def convert_mal_xml_to_collection(
    xml_content: str,
    fetch_missing: bool = True,
    local_cache_path: Optional[str | Path] = None,
    anime_cache_path: Optional[str | Path] = None,
    image_cache_path: Optional[str | Path] = None,
    fetcher: Optional[Callable[[int], Optional[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    """Parse, enrich, popularity-sort, and build a standard CollectionIO dict from MAL XML."""
    myinfo, entries = parse_mal_xml(xml_content)
    enriched = enrich_mal_entries(
        entries,
        fetch_missing=fetch_missing,
        local_cache_path=local_cache_path,
        anime_cache_path=anime_cache_path,
        image_cache_path=image_cache_path,
        fetcher=fetcher,
    )
    sorted_entries = sort_anime_entries_by_priority(enriched)
    return build_anime_collection_dict(sorted_entries, myinfo=myinfo)
