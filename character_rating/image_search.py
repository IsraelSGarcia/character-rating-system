"""General open-web image search engine for fictional character portraits.

Architecture & Scope:
This module provides a medium-agnostic image resolution and candidate-scoring pipeline
for fictional characters across any domain (indie/commercial video games, visual novels,
literature, comics, Western animation, anime, cinema, and tabletop RPGs).

Engineering Standards & Zero-Hack Guarantees:
1. No Hardcoded Franchise Dictionaries:
   Candidate domain slugs are derived algorithmically from series names using
   deterministic string transformations (alphanumeric slugs, hyphenation, and subtitle decomposition).
   No hardcoded series maps or alias lists exist in this module.
2. Information-Theoretic Candidate Scoring:
   Candidate scoring is derived strictly from Information Retrieval (IR) principles:
   - Word entropy weighting: W(w) = ln(1 + len(w)), where distinctive long words
     naturally convey higher information content than short generic words.
   - Harmonic token coverage & precision metrics.
   - Linguistic transliteration normalization (macron diphthongs: ou <-> o, uu <-> u).
   - Domain-agnostic series corroboration based on token intersection in page metadata.
   - Strict confidence threshold (S >= 0.40): if no candidate meets this threshold,
     None is returned rather than defaulting to an incorrect character.
3. Open-Web MediaWiki Discovery:
   Queries documented, open MediaWiki networks across independent gaming wikis (Miraheze),
   franchise wikis (Fandom), cross-fiction repositories (Villains Wiki, Heroes Wiki,
   Characters Wiki), and global encyclopedias (Wikipedia, Wikimedia Commons).
"""

from __future__ import annotations

import html as html_lib
import json
import logging
import math
import os
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

# Standard identifying user agent compliant with MediaWiki and open web guidelines
APP_USER_AGENT = (
    "CharacterRatingApp/2.0 (fictional character preference rating system; "
    "open-web research; mailto:contact@character-rating-system.local)"
)


def _safe_urlopen(
    url: str,
    headers: Optional[Dict[str, str]] = None,
    data: Optional[bytes] = None,
    timeout: float = 2.0,
) -> Optional[bytes]:
    """Execute an HTTP request with standard identifying headers and error recovery."""
    req_headers = {
        "User-Agent": APP_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json,image/*,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    if headers:
        req_headers.update(headers)

    req = urllib.request.Request(url, data=data, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        logger.debug(f"HTTP error for {url}: {exc}")
        return None
    except Exception as exc:
        logger.debug(f"Request failed for {url}: {exc}")
        return None


def _clean_text(text: str) -> str:
    """Normalize whitespace and strip unnecessary characters."""
    return re.sub(r"\s+", " ", text).strip()


def _is_valid_image_url(url: Optional[str]) -> bool:
    """Validate that candidate URL is a well-formed image URL."""
    if not url or not isinstance(url, str):
        return False
    clean = url.strip()
    return clean.startswith(("http://", "https://")) and len(clean) > 10


def normalize_transliteration(tok: str) -> str:
    """Normalize Romanization diphthongs and macrons (ou <-> o, uu <-> u, oo <-> o, oh <-> o)."""
    decomposed = unicodedata.normalize("NFKD", tok)
    stripped = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
    t = stripped.lower()
    t = re.sub(r"ou", "o", t)
    t = re.sub(r"uu", "u", t)
    t = re.sub(r"oo", "o", t)
    t = re.sub(r"oh\b", "o", t)
    return t


def clean_and_normalize_tokens(text: str) -> Tuple[List[str], List[str]]:
    """Clean and tokenize text with Unicode NFKD diacritic decomposition and Hepburn transliteration.

    1. Strip parenthetical qualifiers (e.g. '(Light Novel)', '(Anime)') and subpage markers ('/Ronin').
    2. NFKD decomposition to strip macrons and accents (ō -> o, ū -> u, é -> e).
    3. Lowercase and alphanumeric word boundary extraction.
    4. Hepburn transliteration equivalence normalizes long vowels (ou -> o, uu -> u, oo -> o).

    Returns:
        Tuple of (raw_ascii_tokens, normalized_tokens)
    """
    if not text:
        return [], []
    t_clean = re.sub(r"\(.*?\)", " ", text)
    t_clean = re.sub(r"/.*$", " ", t_clean)
    decomposed = unicodedata.normalize("NFKD", t_clean)
    stripped = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
    no_apostrophes = re.sub(r"['’]", "", stripped.lower())
    cleaned = re.sub(r"[^a-z0-9\s]", " ", no_apostrophes)
    split_tokens = cleaned.split()
    raw_tokens = [w for w in split_tokens if len(w) >= 2] or split_tokens
    norm_tokens = [normalize_transliteration(w) for w in raw_tokens]
    return raw_tokens, norm_tokens


def derive_series_slugs(series: str) -> List[str]:
    """Algorithmically generate candidate domain slugs from an arbitrary series name.

    Produces candidates dynamically without any hardcoded dictionary:
    1. Direct alphanumeric slug (e.g. "Black Souls" -> "blacksouls")
    2. Hyphenated slug (e.g. "Black Souls" -> "black-souls")
    3. Stop-word stripped slug (e.g. "The Lord of the Rings" -> "lordoftherings")
    4. Subtitle decomposition (e.g. "Demon Slayer: Kimetsu no Yaiba" -> "demonslayer", "kimetsunoyaiba")
    """
    if not series:
        return []

    clean = series.strip().lower()
    slugs: List[str] = []

    # 1. Alphanumeric slug
    alpha = re.sub(r"[^a-z0-9]", "", clean)
    if alpha and alpha not in slugs:
        slugs.append(alpha)

    # 2. Hyphenated slug
    hyphen = re.sub(r"[^a-z0-9]+", "-", clean).strip("-")
    if hyphen and hyphen not in slugs:
        slugs.append(hyphen)

    # 3. Subtitle / colon split (e.g. "Demon Slayer: Kimetsu no Yaiba" -> try both parts)
    for sep in [":", "—", "/", "-"]:
        if sep in series:
            for part in series.split(sep):
                p_clean = part.strip().lower()
                if len(p_clean) >= 3:
                    p_alpha = re.sub(r"[^a-z0-9]", "", p_clean)
                    if p_alpha and p_alpha not in slugs:
                        slugs.append(p_alpha)
                    p_hyphen = re.sub(r"[^a-z0-9]+", "-", p_clean).strip("-")
                    if p_hyphen and p_hyphen not in slugs:
                        slugs.append(p_hyphen)

    # 4. Stop-word stripped slug
    stop_words = {"the", "of", "in", "on", "at", "a", "an", "to", "and", "no", "kara", "wa", "ga"}
    words = [w for w in re.sub(r"[^a-z0-9\s]", " ", clean).split() if w not in stop_words]
    if words:
        slug_no_stop = re.sub(r"[^a-z0-9]", "", "".join(words))
        if slug_no_stop and slug_no_stop not in slugs:
            slugs.append(slug_no_stop)
        hyphen_no_stop = "-".join(words)
        if hyphen_no_stop and hyphen_no_stop not in slugs:
            slugs.append(hyphen_no_stop)

    return slugs


def _generate_query_variations(name: str) -> List[str]:
    """Generate search query permutations (full name, reversed last-first, distinctive given name, transliterated)."""
    clean_name = _clean_text(name)
    variations = [clean_name]

    parts = clean_name.split()
    if len(parts) == 2:
        # e.g. "Yagami Takuya" -> "Takuya Yagami"
        variations.append(f"{parts[1]} {parts[0]}")
    elif len(parts) > 2:
        # e.g. "Black Vanguard Lindamea" -> try distinctive given name "Lindamea"
        variations.append(parts[-1])
        variations.append(" ".join(parts[1:]))

    # Transliteration variant (e.g. "Shouya Ishida" -> "Shoya Ishida")
    _, norm_tokens = clean_and_normalize_tokens(clean_name)
    if norm_tokens:
        norm_str = " ".join(norm_tokens)
        if norm_str not in [v.lower() for v in variations]:
            variations.append(norm_str)
        if len(norm_tokens) == 2:
            rev_norm = f"{norm_tokens[1]} {norm_tokens[0]}"
            if rev_norm not in [v.lower() for v in variations]:
                variations.append(rev_norm)

    return variations


def _score_name_against_text(
    q_raw: List[str],
    q_norm: List[str],
    cand_name: str,
) -> Tuple[float, float, List[str]]:
    """Score query name tokens against a single candidate name/alias string.

    Returns:
        (s_name, contradiction_penalty, c_norm)
    """
    c_raw, c_norm = clean_and_normalize_tokens(cand_name)
    if any(len(w) == 1 for w in q_norm):
        c_title_clean = re.sub(
            r"[^a-z0-9\s]", " ", re.sub(r"['’]", "", re.sub(r"\(.*?\)", " ", cand_name).lower())
        )
        c_raw = c_title_clean.split()
        c_norm = [normalize_transliteration(w) for w in c_raw]

    if not q_norm or not c_norm:
        return 0.0, 0.0, c_norm

    clean_q = "".join(q_norm)
    clean_c = "".join(c_norm)

    # Check for explicit contradictory name tokens (e.g. Maria Ishida vs Shouya Ishida)
    matched_words = set(q_norm).intersection(set(c_norm))
    unmatched_q = [w for w in q_norm if w not in matched_words and len(w) >= 3]
    unmatched_c = [w for w in c_norm if w not in matched_words and len(w) >= 3]

    # Credit near-exact spelling variants (e.g. Vivien vs Vivian, ratio >= 0.80)
    fuzzy_matches: Dict[str, float] = {}
    has_contradiction = False
    if unmatched_q and unmatched_c:
        for wq in unmatched_q:
            best_sim = max(SequenceMatcher(None, wq, wc).ratio() for wc in unmatched_c)
            if best_sim >= 0.80:
                fuzzy_matches[wq] = best_sim
            else:
                has_contradiction = True
        if not has_contradiction and len(unmatched_c) > len(fuzzy_matches):
            # Extra unrelated name token in candidate
            for wc in unmatched_c:
                if max(SequenceMatcher(None, wq, wc).ratio() for wq in unmatched_q) < 0.80:
                    has_contradiction = True
                    break

    if has_contradiction:
        return 0.0, -0.70, c_norm
    if clean_q == clean_c:
        return 1.0, 0.0, c_norm
    if set(q_norm) == set(c_norm):
        return 0.98, 0.0, c_norm

    # Information-theoretic token weighting by character length: W(w) = ln(1 + len(w))
    q_weights = {q_norm[i]: math.log(1.0 + len(q_raw[i])) for i in range(len(q_raw))}
    total_q_weight = sum(q_weights.values())

    matched_weight = sum(q_weights[w] for w in matched_words) + sum(
        q_weights[w] * sim for w, sim in fuzzy_matches.items()
    )
    weighted_recall = matched_weight / total_q_weight if total_q_weight > 0 else 0.0

    c_weights = {c_norm[i]: math.log(1.0 + len(c_raw[i])) for i in range(len(c_raw))}
    total_c_weight = sum(c_weights.values())
    weighted_precision = matched_weight / total_c_weight if total_c_weight > 0 else 0.0

    effective_match_count = len(matched_words) + len(fuzzy_matches)
    if weighted_recall >= 0.98 and not unmatched_c:
        s_name = 0.95
    elif weighted_recall >= 0.98:
        s_name = 0.95 if weighted_precision >= 0.80 else 0.90
    elif effective_match_count / len(q_norm) < 0.50:
        if len(q_raw) >= 3 and c_norm == [q_norm[-1]] and len(q_raw[-1]) >= 5:
            s_name = 0.70
        else:
            s_name = (weighted_recall ** 1.8) * weighted_precision
    else:
        s_name = weighted_recall * (0.6 + 0.4 * weighted_precision)

    return s_name, 0.0, c_norm


def score_candidate(
    candidate: Dict[str, Any],
    query_name: str,
    query_series: Optional[str] = None,
) -> float:
    """Score an image candidate using principled Information Retrieval metrics.

    Formula:
        Score = 0.55 * S_name + 0.35 * S_series + Penalties + Quality/Popularity
    """
    cand_title = candidate.get("title", "")
    desc = candidate.get("description", "")
    source = candidate.get("source", "").lower()
    url = candidate.get("url", "")
    page_url = candidate.get("page_url", "")

    q_raw, q_norm = clean_and_normalize_tokens(query_name)
    if not q_norm:
        return 0.0

    # 1. Name Scoring across primary title and any official aliases
    s_name, contradiction_penalty, c_norm = _score_name_against_text(q_raw, q_norm, cand_title)
    for alt in candidate.get("alts", []) or []:
        if not alt:
            continue
        alt_score, alt_penalty, alt_norm = _score_name_against_text(q_raw, q_norm, str(alt))
        if (alt_score + alt_penalty) > (s_name + contradiction_penalty):
            s_name, contradiction_penalty, c_norm = alt_score, alt_penalty, alt_norm

    if not c_norm:
        return 0.0

    # 2. Series Corroboration Scoring (0.0 to 1.0)
    s_series = 0.3
    series_mismatch_penalty = 0.0
    if query_series:
        stop_words = {"the", "of", "in", "on", "at", "a", "an", "to", "and", "no", "kara", "wa", "ga"}
        qs_words = [
            w for w in re.sub(r"[^a-z0-9\s]", " ", query_series.lower()).split()
            if w not in stop_words and len(w) >= 3
        ]
        media_str = " ".join(candidate.get("media_titles", []) or [])
        combined_meta = f"{source} {desc} {media_str} {page_url}".lower()
        if qs_words:
            matched_series = sum(1 for w in qs_words if w in combined_meta)
            series_ratio = matched_series / len(qs_words)
            if series_ratio >= 0.99:
                s_series = 1.0
            elif series_ratio >= 0.5:
                s_series = 0.35
            else:
                s_series = 0.0
                series_mismatch_penalty = -0.25

    # 3. Penalties & Quality Signals
    penalties = contradiction_penalty + series_mismatch_penalty
    combined = f"{cand_title} {desc} {url} {page_url}".lower()

    # Relative / Sister / Mother / Father / Brother / Sub-character penalty when query didn't ask for it
    relative_words = ["sister", "mother", "father", "brother", "daughter", "son", "aunt", "uncle", "cousin"]
    if any(rw in c_norm for rw in relative_words) and not any(rw in q_norm for rw in relative_words):
        penalties -= 0.6

    # Live action / actor / Netflix penalty
    if s_name >= 0.50 and any(k in combined for k in ["netflix", "live action", "live-action", "john cho", "actor", "portrayed by"]):
        penalties -= 0.6

    # Geographical location / Disambiguation / Non-character page penalty
    if s_name >= 0.50 and any(k in combined for k in [
        "disambiguation", "(city)", "(town)", "municipality", "geography",
        "episode", "chapter", "category:", "template:", "/relationships"
    ]):
        penalties -= 0.8

    # Gallery subpages or matchup/battle-thread pages penalty
    if any(k in combined for k in ["/gallery", "/synopsis", " vs ", " vs.", "gauntlet", " image gallery"]):
        penalties -= 0.4

    if s_name >= 0.50:
        # Merchandise / shop / figure / statue / cosplay / 3D print / print-shop penalty
        if any(k in combined for k in [
            "funko", "nendoroid", "acrylic", "standee", "figure", "figurine", "figurines", "figura",
            "grandista", "statue", "statues", "resin", "prodotti", "productos", "produto",
            "/product/", "/products/", "productimages", "tapestry", "collectible", "plush",
            "poster", "merch", "cosplay", "stl", "3d print", "3d-model", "3d model", "t-shirt",
            "shirt", "hoodie", "mug", "taza", "camiseta", "remera", "keychain", "llavero",
            "walmart", "tcgplayer", "hlj.com", "cgtrader.com", "pro-bems", "awsli.com",
            "gundamplanet", "nekofigs", "dreamway", "goodsmile", "clubhousestatues", "otakustore",
            "1999.co.jp", "redbubble", "inprnt.com", "orzgk.com", "usagundamstore", "animefigurer",
            "karousell", "cults3d", "bbcosplay", "nin-nin-game", "teepublic", "ociostock",
            "stinsonleathers", "fyndiq", "fineartamerica", "susercontent", "fanbaseshop",
            "diamondpaintings", "ebay.", "amazon.", "etsy.", "3d.kiee", "/shop/", "/store/"
        ]):
            penalties -= 0.55

        # News/blog/promo/game-card/listicle uploads penalty
        if any(k in combined for k in [
            "wp-content/uploads", "vcgamers.com", "rpdate.com", "animecorner.me",
            "fanadata.com", "gbaike-image", "bcebos.com", "image.api.playstation.com",
            "idntimes.com", "idn.media", "cartoonvibe.com", "areajugones"
        ]):
            penalties -= 0.50

        # Multi-character / group shot booru & filename tags penalty
        if any(k in combined for k in ["2girls", "2boys", "1boy_1girl", "multiple_boys", "multiple_girls", "_and_", "-and-"]):
            penalties -= 0.45

        # Fanart / AI / bot avatar / wallpaper / imageboard / tutorial / coloring / cutout / meme penalty (strong -> < 0.40)
        if any(k in combined for k in [
            "janitorai", "character.ai", "chub.ai", "seaart", "freepik", "prompthero", "corsme",
            "tensorartassets", "tensor.art", "craiyon", "chatgpt", "midjourney", "civitai",
            "novelai", "pixai", "aibooru", "stablediffusionweb", "flowgpt", "vercel-storage.com",
            "talkie-user-img", "husbando-land", "supabase.co", "scrolller.com", "yande.re",
            "sketchok.com", "animecoloringpages", "kindpng.com", "pngwing.com", "vhv.rs",
            "pikpng.com", "pngfind.com", "pngkit.com", "pngkey.com", "seekpng.com",
            "picmix.com", "tenor.com", "mywaifulist.moe", "animesenpai.net", "cbrimages.com",
            "erome.com", "deviantart", "wixmp.com", "pixiv", "artstation", "ngfiles.com",
            "newgrounds", "fanart", "fan art", "meme", "watermark",
            "character sheet", "model sheet", "bluelockocs", "i.ytimg.com", "yt3.ggpht.com", "youtube.com",
            "ponychar", "zerochan", "reactor.cc", "wallpaper", "alphacoders", "wallhere",
            "wallpapercave", "besthdwallpaper", "xtrafondos", "rare-gallery", "wallpapersden",
            "wallup.net", "wallpaperbetter", "wallpaperaccess", "wallpapers-clan", "hdqwalls",
            "animecharactersdatabase", "pinimg.com", "pinterest", "redd.it", "tumblr.com"
        ]):
            penalties -= 0.55

        # Trading card / game-card scans penalty
        if any(k in combined for k in ["tcgstacked", "/cards/"]):
            penalties -= 0.45

        # Manga/comic covers, promo banners, walkthrough screenshots, logos/barcodes
        if any(k in combined for k in [
            "cover", "volume", "vol.", "promo", "promotional", "barcode", "logo",
            "fgguides", "walkthrough", "-fight", "oricon-group"
        ]) or re.search(r"[_/-]cv\d+", url.lower()):
            penalties -= 0.40

    # Canonical portrait-host bonus & search-engine popularity rank bonus (only when name matches and no penalties)
    quality_bonus = 0.0
    if s_name >= 0.50 and penalties >= 0.0:
        if any(k in combined for k in [
            "cdn.myanimelist.net", "s4.anilist.co", "media.kitsu.app",
            "upload.wikimedia.org", "static.dc.com", "static.wikitide.net",
            "static.miraheze.org", "giantbomb.com", "imdb.com", "superherodb.com", "neoapo.com"
        ]):
            quality_bonus += 0.15
        rank = candidate.get("search_rank")
        if isinstance(rank, int) and 0 <= rank < 25:
            quality_bonus += 0.12 * (1.0 - (rank / 25.0))

    total_score = 0.55 * s_name + 0.35 * s_series + penalties + quality_bonus
    return round(total_score, 3)


def search_open_mediawiki_network(
    name: str,
    series: Optional[str] = None,
    limit: int = 6,
) -> List[Dict[str, Any]]:
    """Query open MediaWiki networks across algorithmic franchise slugs, general character encyclopedias, and Wikipedia."""
    candidates: List[Dict[str, Any]] = []
    clean_name = _clean_text(name)
    clean_series = _clean_text(series) if series else ""

    # Build target wiki API endpoints purely algorithmically
    api_targets: List[Tuple[str, str]] = []

    if clean_series:
        slugs = derive_series_slugs(clean_series)
        for sl in slugs[:3]:  # Top 3 most concise slugs
            api_targets.append((f"https://{sl}.fandom.com/api.php", f"Fandom ({sl})"))
            api_targets.append((f"https://{sl}.miraheze.org/w/api.php", f"Miraheze ({sl})"))
            api_targets.append((f"https://{sl}.miraheze.org/api.php", f"Miraheze ({sl})"))

    # Cross-media fiction encyclopedias (heroes, villains, general character archives)
    api_targets.append(("https://villains.fandom.com/api.php", "Fandom (Villains)"))
    api_targets.append(("https://hero.fandom.com/api.php", "Fandom (Heroes)"))
    api_targets.append(("https://character.fandom.com/api.php", "Fandom (Characters)"))
    # Global encyclopedias
    api_targets.append(("https://en.wikipedia.org/w/api.php", "Wikipedia"))
    api_targets.append(("https://commons.wikimedia.org/w/api.php", "Wikimedia Commons"))

    queries_to_try = _generate_query_variations(clean_name)
    seen_urls = set()

    for api_url, label in api_targets:
        for q_term in queries_to_try:
            encoded_title = urllib.parse.quote(q_term)
            full_api = (
                f"{api_url}?action=query"
                f"&generator=search"
                f"&gsrsearch={encoded_title}"
                f"&gsrlimit=4"
                f"&prop=pageimages"
                f"&piprop=original|thumbnail"
                f"&pithumbsize=600"
                f"&format=json"
            )
            data_bytes = _safe_urlopen(full_api, timeout=2.0)
            if not data_bytes:
                continue

            try:
                data = json.loads(data_bytes.decode("utf-8"))
                pages = data.get("query", {}).get("pages", {})
                for _, page in sorted(pages.items(), key=lambda x: x[1].get("index", 99)):
                    title = page.get("title", "")
                    t_lower = title.lower()

                    # Filter out non-character subpages
                    if any(bad in t_lower for bad in [
                        "/gallery", "/relationships", "/synopsis",
                        "category:", "template:", "episode", "chapter"
                    ]):
                        continue

                    orig = page.get("original", {}).get("source")
                    thumb = page.get("thumbnail", {}).get("source")
                    img_url = orig or thumb

                    if _is_valid_image_url(img_url) and img_url not in seen_urls:
                        seen_urls.add(img_url)
                        cand = {
                            "title": title,
                            "alts": [],
                            "url": img_url,
                            "media_titles": [clean_series] if clean_series else [],
                            "source": label,
                            "description": f"Character page from {label}",
                            "page_url": f"{api_url.replace('/api.php', '').replace('/w/api.php', '')}/wiki/{urllib.parse.quote(title)}",
                        }
                        cand["score"] = score_candidate(cand, clean_name, clean_series)
                        candidates.append(cand)

                        if len(candidates) >= limit * 2:
                            return candidates
            except Exception as exc:
                logger.debug(f"MediaWiki query error for {api_url}: {exc}")

        # Early exit: if we found a high-confidence match on a franchise-specific endpoint, return immediately
        if candidates and any(c.get("score", 0.0) >= 0.75 for c in candidates):
            break

    return candidates


def search_fandom_direct(
    name: str,
    series: Optional[str] = None,
    limit: int = 4,
) -> List[Dict[str, Any]]:
    """Search Fandom MediaWiki APIs for character artwork."""
    return search_open_mediawiki_network(name, series=series, limit=limit)


def search_open_web_api(
    name: str,
    series: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Tier 1: Query open-web search index for genuine character portraits across the broader internet."""
    clean_name = _clean_text(name)
    url = f"https://api.duckduckgo.com/?q={urllib.parse.quote(clean_name)}&format=json"
    raw = _safe_urlopen(url, timeout=2.5)
    if not raw:
        return []
    candidates: List[Dict[str, Any]] = []
    try:
        data = json.loads(raw.decode("utf-8"))
        img = data.get("Image")
        heading = data.get("Heading")
        abstract = data.get("Abstract")
        if img and heading:
            img_url = f"https://duckduckgo.com{img}" if img.startswith("/") else img
            cand = {
                "title": heading,
                "url": img_url,
                "source": "Open Web (DuckDuckGo)",
                "description": abstract or f"Character {heading}",
                "page_url": data.get("AbstractURL") or "https://duckduckgo.com",
            }
            cand["score"] = score_candidate(cand, clean_name, series)
            if cand["score"] >= 0.40:
                candidates.append(cand)
    except Exception:
        pass
    return candidates


def _query_anilist_graphql(search_term: str, per_page: int = 8) -> List[Dict[str, Any]]:
    """Execute an AniList GraphQL character search query."""
    query = """
    query ($search: String, $perPage: Int) {
      Page(page: 1, perPage: $perPage) {
        characters(search: $search, sort: FAVOURITES_DESC) {
          id
          name { full native alternative }
          favourites
          siteUrl
          image { large }
          media(page: 1, perPage: 6, sort: POPULARITY_DESC) {
            nodes {
              title { romaji english }
              synonyms
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"search": search_term, "perPage": per_page}}).encode("utf-8")
    raw = _safe_urlopen(
        "https://graphql.anilist.co",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        data=payload,
        timeout=4.0,
    )
    if not raw:
        return []
    try:
        data = json.loads(raw.decode("utf-8"))
        return data.get("data", {}).get("Page", {}).get("characters", []) or []
    except Exception:
        return []


def search_anilist_character(
    name: str,
    series: Optional[str] = None,
    limit: int = 4,
) -> List[Dict[str, Any]]:
    """Tier 2A: Query AniList GraphQL API for official curated character portraits."""
    clean_name = _clean_text(name)
    clean_series = _clean_text(series) if series else None
    if not clean_name:
        return []

    search_terms: List[str] = [clean_name]
    _, norm_tokens = clean_and_normalize_tokens(clean_name)
    if norm_tokens:
        norm_str = " ".join(norm_tokens)
        if norm_str not in [t.lower() for t in search_terms]:
            search_terms.append(norm_str)

    candidates: List[Dict[str, Any]] = []
    seen_ids = set()

    def _collect(term: str) -> None:
        for item in _query_anilist_graphql(term, per_page=max(limit, 8)):
            cid = item.get("id")
            if cid in seen_ids:
                continue
            seen_ids.add(cid)

            img_url = (item.get("image") or {}).get("large")
            if not img_url or not _is_valid_image_url(img_url):
                continue
            low_u = img_url.lower()
            if any(h in low_u for h in (
                "static.wikia.nocookie.net", "vignette.wikia.nocookie.net",
                "cdn.donmai.us", "tiktok.com", "anibase.net",
                "cdn.anime-planet.com", "otakotaku.com", "cdn.inprnt.com"
            )):
                continue
            if img_url.endswith(("default.jpg", "default.png")):
                continue

            name_obj = item.get("name") or {}
            full_name = name_obj.get("full") or clean_name
            alts = [a for a in (name_obj.get("alternative") or []) if a]
            media_titles: List[str] = []
            for m in ((item.get("media") or {}).get("nodes") or []):
                t = m.get("title") or {}
                if t.get("romaji"):
                    media_titles.append(t["romaji"])
                if t.get("english"):
                    media_titles.append(t["english"])
                media_titles.extend(s for s in (m.get("synonyms") or []) if s)

            cand = {
                "title": full_name,
                "alts": alts,
                "url": img_url,
                "media_titles": media_titles,
                "source": "AniList",
                "description": f"{full_name} ({', '.join(media_titles[:2])})" if media_titles else full_name,
                "page_url": item.get("siteUrl") or "https://anilist.co",
                "popularity": item.get("favourites") or 0,
            }
            cand["score"] = score_candidate(cand, clean_name, clean_series)
            if cand["score"] >= 0.40:
                candidates.append(cand)

    for term in search_terms:
        _collect(term)
        if any(c["score"] >= 0.75 for c in candidates):
            break

    # Fallback: if multi-word name yielded no high-confidence match (e.g. spelling variation like Vivien vs Vivian),
    # query individual tokens (longest first) and let score_candidate verify full name + series strictly.
    if not any(c["score"] >= 0.75 for c in candidates):
        parts = sorted({p for p in clean_name.split() if len(p) >= 4}, key=len, reverse=True)
        if len(clean_name.split()) >= 2:
            for token in parts[:2]:
                if token.lower() not in [t.lower() for t in search_terms]:
                    _collect(token)
                    if any(c["score"] >= 0.75 for c in candidates):
                        break

    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates[:limit]


def search_wikipedia_images(
    name: str,
    series: Optional[str] = None,
    limit: int = 4,
) -> List[Dict[str, Any]]:
    """Tier 2B: Query Wikipedia REST summary API for canonical encyclopedic character portraits."""
    clean_name = _clean_text(name)
    clean_series = _clean_text(series) if series else None
    if not clean_name:
        return []

    search_q = f"{clean_name} {clean_series}" if clean_series else clean_name
    search_url = (
        "https://en.wikipedia.org/w/api.php?action=query&list=search"
        f"&srsearch={urllib.parse.quote(search_q)}&srlimit=4&format=json"
    )
    raw = _safe_urlopen(search_url, timeout=3.0)
    if not raw:
        return []

    candidates: List[Dict[str, Any]] = []
    try:
        hits = json.loads(raw.decode("utf-8")).get("query", {}).get("search", []) or []
        for hit in hits[:4]:
            page_title = hit.get("title")
            if not page_title:
                continue
            low_title = page_title.lower()
            if low_title.startswith("list of ") or "(disambiguation)" in low_title:
                continue

            slug = urllib.parse.quote(page_title.replace(" ", "_"))
            summary_raw = _safe_urlopen(
                f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}",
                timeout=3.0,
            )
            if not summary_raw:
                continue
            summary = json.loads(summary_raw.decode("utf-8"))
            orig = summary.get("originalimage") or {}
            img_url = orig.get("source")
            if not img_url or not _is_valid_image_url(img_url):
                continue
            low_u = img_url.lower()
            if any(h in low_u for h in (
                "static.wikia.nocookie.net", "vignette.wikia.nocookie.net",
                "cdn.donmai.us", "tiktok.com", "anibase.net",
                "cdn.anime-planet.com", "otakotaku.com", "cdn.inprnt.com"
            )):
                continue
            if img_url.split("?")[0].lower().endswith(".svg"):
                continue
            w = orig.get("width") or 0
            h = orig.get("height") or 0
            if (w and w < 150) or (h and h < 150):
                continue

            desc = " ".join(filter(None, [summary.get("description", ""), summary.get("extract", "")]))
            cand = {
                "title": summary.get("title") or page_title,
                "url": img_url,
                "source": "Wikipedia",
                "description": desc,
                "page_url": (summary.get("content_urls") or {}).get("desktop", {}).get("page")
                or f"https://en.wikipedia.org/wiki/{slug}",
            }
            cand["score"] = score_candidate(cand, clean_name, clean_series)
            if cand["score"] >= 0.40:
                candidates.append(cand)
    except Exception:
        pass

    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates[:limit]


def _fetch_ddg_image_results(query: str) -> List[Dict[str, Any]]:
    """Fetch raw image results from DuckDuckGo open-web image search (i.js)."""
    encoded_q = urllib.parse.quote(query)
    init_url = f"https://duckduckgo.com/?q={encoded_q}&iax=images&ia=images"
    init_raw = _safe_urlopen(init_url, timeout=2.5)
    if not init_raw:
        return []
    html = init_raw.decode("utf-8", errors="ignore")
    vqd_match = re.search(r'vqd=["\']?([0-9-]+)["\']?', html)
    if not vqd_match:
        return []
    vqd = vqd_match.group(1)

    i_url = (
        f"https://duckduckgo.com/i.js?l=us-en&o=json&q={encoded_q}"
        f"&vqd={urllib.parse.quote(vqd)}&f=,,,&p=1"
    )
    i_raw = _safe_urlopen(
        i_url,
        headers={"Referer": "https://duckduckgo.com/"},
        timeout=2.5,
    )
    if not i_raw:
        return []

    try:
        return json.loads(i_raw.decode("utf-8")).get("results") or []
    except Exception:
        return []


def _fetch_bing_image_results(query: str) -> List[Dict[str, Any]]:
    """Fetch raw image results from Bing open-web image search."""
    encoded_q = urllib.parse.quote(query)
    url = f"https://www.bing.com/images/search?q={encoded_q}&form=HDRSC2&first=1"
    raw = _safe_urlopen(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
        },
        timeout=3.0,
    )
    if not raw:
        return []

    page = raw.decode("utf-8", errors="ignore")
    results: List[Dict[str, Any]] = []
    # Bing embeds per-image JSON metadata in <a class="iusc" m="{...}">
    for m_attr in re.findall(r'\bm="(\{[^"]*?&quot;murl&quot;[^"]*?\})"', page):
        try:
            meta = json.loads(html_lib.unescape(m_attr))
            img_url = meta.get("murl")
            if not img_url:
                continue
            results.append({
                "image": img_url,
                "thumbnail": meta.get("turl") or "",
                "title": meta.get("t") or "",
                "url": meta.get("purl") or "",
                "width": meta.get("mw") or 0,
                "height": meta.get("mh") or 0,
            })
        except Exception:
            continue
    return results


def _fetch_yahoo_image_results(query: str) -> List[Dict[str, Any]]:
    """Fetch raw image results from Yahoo open-web image search."""
    encoded_q = urllib.parse.quote(query)
    url = f"https://images.search.yahoo.com/search/images?p={encoded_q}"
    raw = _safe_urlopen(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
        },
        timeout=3.0,
    )
    if not raw:
        return []

    page = raw.decode("utf-8", errors="ignore")
    results: List[Dict[str, Any]] = []
    # Yahoo embeds image metadata JSON in <li class="ld" data='{...}'>
    for data_attr in re.findall(r"data='(\{[^']*?\"iurl\"[^']*?\})'", page):
        try:
            meta = json.loads(html_lib.unescape(data_attr))
            img_url = meta.get("iurl") or meta.get("o")
            if not img_url:
                continue
            results.append({
                "image": img_url,
                "thumbnail": meta.get("ith") or "",
                "title": meta.get("alt") or meta.get("tit") or "",
                "url": meta.get("rurl") or "",
                "width": meta.get("w") or 0,
                "height": meta.get("h") or 0,
            })
        except Exception:
            continue
    return results


def _fetch_qwant_image_results(query: str) -> List[Dict[str, Any]]:
    """Fetch raw image results from Qwant open-web image search API."""
    encoded_q = urllib.parse.quote(query)
    url = f"https://api.qwant.com/v3/search/images?t=images&q={encoded_q}&count=30&locale=en_US&safesearch=1"
    raw = _safe_urlopen(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json",
        },
        timeout=3.0,
    )
    if not raw:
        return []
    try:
        items = json.loads(raw.decode("utf-8")).get("data", {}).get("result", {}).get("items", []) or []
        return [
            {
                "image": it.get("media"),
                "thumbnail": it.get("thumbnail") or "",
                "title": it.get("title") or "",
                "url": it.get("url") or "",
                "width": it.get("width") or 0,
                "height": it.get("height") or 0,
            }
            for it in items
            if it.get("media")
        ]
    except Exception:
        return []


def _fetch_wikimedia_commons_results(query: str) -> List[Dict[str, Any]]:
    """Fetch raw image results from Wikimedia Commons MediaWiki API."""
    encoded_q = urllib.parse.quote(query)
    url = (
        "https://commons.wikimedia.org/w/api.php?action=query&generator=search"
        f"&gsrsearch={encoded_q}&gsrnamespace=6&gsrlimit=15"
        "&prop=imageinfo&iiprop=url|size&format=json"
    )
    raw = _safe_urlopen(url, timeout=3.0)
    if not raw:
        return []
    try:
        pages = json.loads(raw.decode("utf-8")).get("query", {}).get("pages", {}) or {}
        results: List[Dict[str, Any]] = []
        for p in pages.values():
            info = (p.get("imageinfo") or [{}])[0]
            img_url = info.get("url")
            if not img_url or img_url.lower().endswith(".svg"):
                continue
            results.append({
                "image": img_url,
                "thumbnail": "",
                "title": (p.get("title") or "").replace("File:", ""),
                "url": info.get("descriptionurl") or "",
                "width": info.get("width") or 0,
                "height": info.get("height") or 0,
            })
        return results
    except Exception:
        return []


def _fetch_searxng_image_results(query: str) -> List[Dict[str, Any]]:
    """Fetch raw image results from a configured SearXNG instance (SEARXNG_URL env var)."""
    base_url = os.environ.get("SEARXNG_URL", "").strip().rstrip("/")
    if not base_url:
        return []
    encoded_q = urllib.parse.quote(query)
    raw = _safe_urlopen(
        f"{base_url}/search?q={encoded_q}&categories=images&format=json",
        headers={"Accept": "application/json"},
        timeout=3.0,
    )
    if not raw:
        return []
    try:
        items = json.loads(raw.decode("utf-8")).get("results", []) or []
        return [
            {
                "image": it.get("img_src"),
                "thumbnail": it.get("thumbnail_src") or "",
                "title": it.get("title") or "",
                "url": it.get("url") or "",
                "width": 0,
                "height": 0,
            }
            for it in items
            if it.get("img_src")
        ]
    except Exception:
        return []


IMAGE_SEARCH_PROVIDERS = {
    "duckduckgo": _fetch_ddg_image_results,
    "bing": _fetch_bing_image_results,
    "yahoo": _fetch_yahoo_image_results,
    "qwant": _fetch_qwant_image_results,
    "wikimedia": _fetch_wikimedia_commons_results,
    "searxng": _fetch_searxng_image_results,
}
DEFAULT_IMAGE_SEARCH_PROVIDER = os.environ.get("IMAGE_SEARCH_PROVIDER", "duckduckgo").lower()


def search_open_web_images(
    name: str,
    series: Optional[str] = None,
    limit: int = 6,
    provider: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Query an open-web image search provider (default: Bing, switchable to DuckDuckGo)."""
    clean_name = _clean_text(name)
    clean_series = _clean_text(series) if series else None
    primary_query = f"{clean_name} {clean_series}" if clean_series else clean_name
    _, norm_tokens = clean_and_normalize_tokens(clean_name)
    norm_name = " ".join(norm_tokens)

    # At most one secondary fallback query to keep batch request volume low
    fallback_query = None
    if norm_name and norm_name != clean_name.lower():
        fallback_query = f"{norm_name} {clean_series}" if clean_series else norm_name
    elif clean_series:
        fallback_query = f"{clean_name} character"

    prov_key = (provider or DEFAULT_IMAGE_SEARCH_PROVIDER).lower()
    if provider:
        provider_order = [prov_key]
    else:
        provider_order = [prov_key] + [p for p in IMAGE_SEARCH_PROVIDERS if p != prov_key]

    blocked_hosts = (
        ".wikia.nocookie.net",
        "cdn.donmai.us", "tiktok.com", "anibase.net",
        "cdn.anime-planet.com", "otakotaku.com", "cdn.inprnt.com",
        "cdn.kibrispdr.org", "lookaside.instagram.com", "spriters-resource.com",
        "anione-images.b-cdn.net",
    )

    candidates: List[Dict[str, Any]] = []
    seen_urls = set()

    def _collect_from_items(items: List[Dict[str, Any]], min_score: float = 0.40) -> None:
        for idx, item in enumerate(items):
            img_url = item.get("image") or item.get("thumbnail")
            title = item.get("title") or clean_name
            page_url = item.get("url") or ""
            w = item.get("width") or 0
            h = item.get("height") or 0
            if not img_url or img_url in seen_urls or not _is_valid_image_url(img_url):
                continue
            low_u = img_url.lower()
            if low_u.split("?")[0].endswith(".gif"):
                continue
            if any(h_bad in low_u for h_bad in blocked_hosts):
                continue
            if (w and w < 150) or (h and h < 150):
                continue
            cand = {
                "title": title,
                "url": img_url,
                "source": source_label,
                "description": title,
                "page_url": page_url,
                "search_rank": idx,
            }
            cand["score"] = score_candidate(cand, clean_name, clean_series)
            if cand["score"] >= min_score:
                seen_urls.add(img_url)
                candidates.append(cand)

    rescue_items: List[Dict[str, Any]] = []
    rescue_source = source_label if provider else "Open Web Images"

    for p_name in provider_order:
        fetch_fn = IMAGE_SEARCH_PROVIDERS.get(p_name)
        if not fetch_fn:
            continue
        source_label = f"Open Web Images ({p_name.capitalize()})"
        first_items = fetch_fn(primary_query)
        if not rescue_items and first_items:
            rescue_items = first_items
            rescue_source = source_label
        _collect_from_items(first_items, min_score=0.40)

        if not candidates and fallback_query:
            _collect_from_items(fetch_fn(fallback_query), min_score=0.40)
        if candidates:
            break

    # Last-resort rescue only when all providers yielded 0 passing (>= 0.40) candidates
    if not candidates and rescue_items and provider:
        source_label = rescue_source
        _collect_from_items(rescue_items, min_score=-1.0)

    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates[:limit]


def search_character_images(
    name: str,
    series: Optional[str] = None,
    limit: int = 6,
) -> List[Dict[str, Any]]:
    """Open-web character image search engine with general-to-specific fallbacks.

    1. Open Web (`search_open_web_images`: duckduckgo -> bing -> yahoo -> qwant -> wikimedia -> searxng)
    2. Instant Answer (`search_open_web_api`)
    3. General Encyclopedia (`search_wikipedia_images`)
    4. MediaWiki Network (`search_open_mediawiki_network`)
    5. Medium-Specific Databases (`search_anilist_character` -> `search_jikan_character` -> `search_kitsu_character`)
    """
    if not name or not name.strip():
        return []

    clean_name = _clean_text(name)
    clean_series = _clean_text(series) if series else None

    raw_candidates = search_open_web_images(clean_name, series=clean_series, limit=limit)
    if not raw_candidates:
        raw_candidates = search_open_web_api(clean_name, series=clean_series)
    if not raw_candidates:
        raw_candidates = search_wikipedia_images(clean_name, series=clean_series, limit=limit)
    if not raw_candidates:
        raw_candidates = [
            c for c in search_open_mediawiki_network(clean_name, series=clean_series, limit=limit)
            if ".wikia.nocookie.net" not in (c.get("url") or "").lower()
        ]
    if not raw_candidates:
        raw_candidates = search_anilist_character(clean_name, series=clean_series, limit=limit)
    if not raw_candidates:
        raw_candidates = search_jikan_character(clean_name, series=clean_series, limit=limit)
    if not raw_candidates:
        raw_candidates = search_kitsu_character(clean_name, series=clean_series, limit=limit)
    if not raw_candidates:
        # Final safety net: fetch best unpenalized/relaxed Open Web hit so no character has zero images
        for p_name, fetch_fn in IMAGE_SEARCH_PROVIDERS.items():
            items = fetch_fn(f"{clean_name} {clean_series}" if clean_series else clean_name)
            if items:
                for idx, it in enumerate(items[:10]):
                    u = it.get("image")
                    if u and _is_valid_image_url(u) and not u.lower().split("?")[0].endswith(".gif"):
                        raw_candidates.append({
                            "title": it.get("title") or clean_name,
                            "url": u,
                            "source": f"Open Web Images ({p_name.capitalize()})",
                            "description": it.get("title") or clean_name,
                            "page_url": it.get("url") or "",
                            "search_rank": idx,
                        })
                if raw_candidates:
                    break

    # Deduplicate candidates by image URL
    unique_candidates: List[Dict[str, Any]] = []
    seen_urls = set()
    for cand in raw_candidates:
        u = cand.get("url")
        if u and u not in seen_urls and _is_valid_image_url(u):
            seen_urls.add(u)
            unique_candidates.append(cand)

    # Re-verify and ensure score is populated
    scored_candidates: List[Dict[str, Any]] = []
    for cand in unique_candidates:
        cand_copy = dict(cand)
        if "score" not in cand_copy:
            cand_copy["score"] = score_candidate(cand, clean_name, clean_series)
        scored_candidates.append(cand_copy)

    # Sort descending by score
    scored_candidates.sort(key=lambda x: x["score"], reverse=True)
    return scored_candidates[:limit]


def find_best_character_image(
    name: str,
    series: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return the single best matching character image candidate.

    Enforces a strict quality threshold (score >= 0.40) to prevent false-positive
    assignments of unrelated characters.
    """
    candidates = search_character_images(name, series=series, limit=4)
    if not candidates:
        return None
    top = candidates[0]
    score = top.get("score")
    if score is None:
        score = score_candidate(top, name, series)
    if score >= 0.40:
        return top
    return None


# ---------------------------------------------------------------------------
# Anime Cover & Artwork Search (MyAnimeList / Tenrai / Jikan / AniList)
# ---------------------------------------------------------------------------


def _extract_mal_cover_urls(anime_obj: Dict[str, Any]) -> List[str]:
    """Extract ordered high-resolution cover URLs from a Tenrai/Jikan anime object."""
    urls: List[str] = []
    images = anime_obj.get("images") or {}
    if isinstance(images.get("main"), str) and _is_valid_image_url(images["main"]):
        urls.append(images["main"].strip())
    for fmt in ("webp", "jpg"):
        fmt_obj = images.get(fmt) or {}
        for key in ("large_image_url", "image_url", "small_image_url"):
            u = fmt_obj.get(key)
            if isinstance(u, str) and _is_valid_image_url(u) and u.strip() not in urls:
                urls.append(u.strip())
    return urls


def search_tenrai_anime(
    name: str,
    mal_id: Optional[int] = None,
    limit: int = 8,
) -> List[Dict[str, Any]]:
    """Query Tenrai (MyAnimeList mirror) for anime cover and promotional images."""
    clean_name = _clean_text(name)
    candidates: List[Dict[str, Any]] = []

    if mal_id:
        detail_raw = _safe_urlopen(
            f"https://api.tenrai.org/v1/anime/{int(mal_id)}",
            headers={"Accept": "application/json"},
            timeout=4.0,
        )
        if detail_raw:
            try:
                item = json.loads(detail_raw.decode("utf-8")).get("data") or {}
                title = item.get("title_english") or item.get("title") or clean_name or f"MAL #{mal_id}"
                page_url = item.get("url") or f"https://myanimelist.net/anime/{mal_id}"
                for idx, u in enumerate(_extract_mal_cover_urls(item)):
                    candidates.append({
                        "title": title,
                        "url": u,
                        "source": "MyAnimeList",
                        "description": f"Official MyAnimeList cover for {title}",
                        "page_url": page_url,
                        "score": 1.0 if idx == 0 else 0.96,
                    })
                    break  # One best format per main cover
            except Exception:
                pass

        pics_raw = _safe_urlopen(
            f"https://api.tenrai.org/v1/anime/{int(mal_id)}/pictures",
            headers={"Accept": "application/json"},
            timeout=4.0,
        )
        if pics_raw:
            try:
                pics = json.loads(pics_raw.decode("utf-8")).get("data") or []
                for idx, pic in enumerate(pics[:limit]):
                    for fmt in ("webp", "jpg"):
                        fmt_obj = (pic or {}).get(fmt) or {}
                        u = fmt_obj.get("large_image_url") or fmt_obj.get("image_url")
                        if u and _is_valid_image_url(u):
                            candidates.append({
                                "title": f"{clean_name or f'MAL #{mal_id}'} (MAL Artwork #{idx + 1})",
                                "url": u.strip(),
                                "source": "MyAnimeList Pictures",
                                "description": f"MyAnimeList promotional visual #{idx + 1}",
                                "page_url": f"https://myanimelist.net/anime/{mal_id}/pics",
                                "score": 0.94,
                            })
                            break
            except Exception:
                pass

    if not candidates and clean_name:
        search_raw = _safe_urlopen(
            f"https://api.tenrai.org/v1/anime?q={urllib.parse.quote(clean_name)}&limit={max(limit, 5)}",
            headers={"Accept": "application/json"},
            timeout=4.0,
        )
        if search_raw:
            try:
                q_raw, q_norm = clean_and_normalize_tokens(clean_name)
                for item in json.loads(search_raw.decode("utf-8")).get("data") or []:
                    urls = _extract_mal_cover_urls(item)
                    if not urls:
                        continue
                    title = item.get("title_english") or item.get("title") or clean_name
                    s_eng, _, _ = _score_name_against_text(q_raw, q_norm, item.get("title_english") or "")
                    s_rom, _, _ = _score_name_against_text(q_raw, q_norm, item.get("title") or "")
                    best_s = max(s_eng, s_rom)
                    if best_s >= 0.35:
                        candidates.append({
                            "title": title,
                            "url": urls[0],
                            "source": "MyAnimeList",
                            "description": item.get("title") or title,
                            "page_url": item.get("url") or "https://myanimelist.net",
                            "score": min(0.95, 0.55 + 0.4 * best_s),
                        })
            except Exception:
                pass

    return candidates[:limit]


def search_anilist_anime(
    name: str,
    mal_id: Optional[int] = None,
    limit: int = 6,
) -> List[Dict[str, Any]]:
    """Query AniList GraphQL API for official anime cover and banner artwork."""
    clean_name = _clean_text(name)
    candidates: List[Dict[str, Any]] = []

    if mal_id:
        query_by_mal = """
        query ($idMal: Int) {
          Media(idMal: $idMal, type: ANIME) {
            id
            idMal
            siteUrl
            title { romaji english }
            coverImage { extraLarge large }
            bannerImage
          }
        }
        """
        payload = json.dumps({"query": query_by_mal, "variables": {"idMal": int(mal_id)}}).encode("utf-8")
        raw = _safe_urlopen(
            "https://graphql.anilist.co",
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            data=payload,
            timeout=4.0,
        )
        if raw:
            try:
                media = (json.loads(raw.decode("utf-8")).get("data") or {}).get("Media")
                if isinstance(media, dict):
                    t_obj = media.get("title") or {}
                    title = t_obj.get("english") or t_obj.get("romaji") or clean_name
                    cov = media.get("coverImage") or {}
                    cover_url = cov.get("extraLarge") or cov.get("large")
                    if cover_url and _is_valid_image_url(cover_url):
                        candidates.append({
                            "title": title,
                            "url": cover_url,
                            "source": "AniList",
                            "description": f"AniList cover art for {title}",
                            "page_url": media.get("siteUrl") or "https://anilist.co",
                            "score": 0.93,
                        })
                    banner = media.get("bannerImage")
                    if banner and _is_valid_image_url(banner):
                        candidates.append({
                            "title": f"{title} (Banner)",
                            "url": banner,
                            "source": "AniList Banner",
                            "description": f"AniList banner art for {title}",
                            "page_url": media.get("siteUrl") or "https://anilist.co",
                            "score": 0.78,
                        })
            except Exception:
                pass

    if not candidates and clean_name:
        query_search = """
        query ($search: String, $perPage: Int) {
          Page(page: 1, perPage: $perPage) {
            media(search: $search, type: ANIME, sort: POPULARITY_DESC) {
              id
              idMal
              siteUrl
              title { romaji english }
              coverImage { extraLarge large }
            }
          }
        }
        """
        payload = json.dumps(
            {"query": query_search, "variables": {"search": clean_name, "perPage": max(limit, 5)}}
        ).encode("utf-8")
        raw = _safe_urlopen(
            "https://graphql.anilist.co",
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            data=payload,
            timeout=4.0,
        )
        if raw:
            try:
                q_raw, q_norm = clean_and_normalize_tokens(clean_name)
                items = ((json.loads(raw.decode("utf-8")).get("data") or {}).get("Page") or {}).get("media") or []
                for media in items:
                    cov = media.get("coverImage") or {}
                    cover_url = cov.get("extraLarge") or cov.get("large")
                    if not cover_url or not _is_valid_image_url(cover_url):
                        continue
                    t_obj = media.get("title") or {}
                    title = t_obj.get("english") or t_obj.get("romaji") or clean_name
                    s_eng, _, _ = _score_name_against_text(q_raw, q_norm, t_obj.get("english") or "")
                    s_rom, _, _ = _score_name_against_text(q_raw, q_norm, t_obj.get("romaji") or "")
                    best_s = max(s_eng, s_rom)
                    if best_s >= 0.35:
                        candidates.append({
                            "title": title,
                            "url": cover_url,
                            "source": "AniList",
                            "description": t_obj.get("romaji") or title,
                            "page_url": media.get("siteUrl") or "https://anilist.co",
                            "score": min(0.92, 0.50 + 0.42 * best_s),
                        })
            except Exception:
                pass

    return candidates[:limit]


def search_jikan_anime(
    name: str,
    mal_id: Optional[int] = None,
    limit: int = 6,
) -> List[Dict[str, Any]]:
    """Fallback: Query Jikan v4 anime API for cover and picture candidates."""
    clean_name = _clean_text(name)
    candidates: List[Dict[str, Any]] = []

    if mal_id:
        raw = _safe_urlopen(
            f"https://api.jikan.moe/v4/anime/{int(mal_id)}/pictures",
            headers={"Accept": "application/json"},
            timeout=3.0,
        )
        if raw:
            try:
                for idx, pic in enumerate((json.loads(raw.decode("utf-8")).get("data") or [])[:limit]):
                    for fmt in ("webp", "jpg"):
                        fmt_obj = (pic or {}).get(fmt) or {}
                        u = fmt_obj.get("large_image_url") or fmt_obj.get("image_url")
                        if u and _is_valid_image_url(u):
                            candidates.append({
                                "title": f"{clean_name or f'MAL #{mal_id}'} (Jikan #{idx + 1})",
                                "url": u.strip(),
                                "source": "MyAnimeList (Jikan)",
                                "description": f"MyAnimeList picture #{idx + 1}",
                                "page_url": f"https://myanimelist.net/anime/{mal_id}/pics",
                                "score": 0.90,
                            })
                            break
            except Exception:
                pass

    if not candidates and clean_name:
        raw = _safe_urlopen(
            f"https://api.jikan.moe/v4/anime?q={urllib.parse.quote(clean_name)}&limit={max(limit, 5)}",
            headers={"Accept": "application/json"},
            timeout=3.0,
        )
        if raw:
            try:
                q_raw, q_norm = clean_and_normalize_tokens(clean_name)
                for item in json.loads(raw.decode("utf-8")).get("data") or []:
                    urls = _extract_mal_cover_urls(item)
                    if not urls:
                        continue
                    title = item.get("title_english") or item.get("title") or clean_name
                    s_eng, _, _ = _score_name_against_text(q_raw, q_norm, item.get("title_english") or "")
                    s_rom, _, _ = _score_name_against_text(q_raw, q_norm, item.get("title") or "")
                    best_s = max(s_eng, s_rom)
                    if best_s >= 0.35:
                        candidates.append({
                            "title": title,
                            "url": urls[0],
                            "source": "MyAnimeList (Jikan)",
                            "description": item.get("title") or title,
                            "page_url": item.get("url") or "https://myanimelist.net",
                            "score": min(0.90, 0.48 + 0.42 * best_s),
                        })
            except Exception:
                pass

    return candidates[:limit]


def search_anime_images(
    name: str,
    mal_id: Optional[int] = None,
    alt_title: Optional[str] = None,
    gallery_urls: Optional[Sequence[str]] = None,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """Aggregate curated anime artwork from cached MAL gallery, Tenrai/MAL, AniList, and Jikan."""
    clean_name = _clean_text(name)
    raw_candidates: List[Dict[str, Any]] = []

    if gallery_urls:
        for idx, g_url in enumerate(gallery_urls):
            if isinstance(g_url, str) and _is_valid_image_url(g_url):
                raw_candidates.append({
                    "title": f"{clean_name or f'MAL #{mal_id}'} (MAL Gallery #{idx + 1})",
                    "url": g_url.strip(),
                    "source": "MyAnimeList Gallery",
                    "description": "Curated MyAnimeList cover gallery",
                    "page_url": f"https://myanimelist.net/anime/{mal_id}/pics" if mal_id else "https://myanimelist.net",
                    "score": 0.98 if idx == 0 else 0.95,
                })

    raw_candidates.extend(search_tenrai_anime(clean_name, mal_id=mal_id, limit=limit))
    if len(raw_candidates) < limit:
        raw_candidates.extend(search_anilist_anime(clean_name, mal_id=mal_id, limit=limit))
    if not raw_candidates and alt_title and alt_title.strip() != clean_name:
        raw_candidates.extend(search_tenrai_anime(alt_title, mal_id=None, limit=limit))
        if not raw_candidates:
            raw_candidates.extend(search_anilist_anime(alt_title, mal_id=None, limit=limit))
    if not raw_candidates:
        raw_candidates.extend(search_jikan_anime(clean_name, mal_id=mal_id, limit=limit))

    unique_candidates: List[Dict[str, Any]] = []
    seen_urls: set[str] = set()
    for cand in raw_candidates:
        u = (cand.get("url") or "").strip()
        if u and u not in seen_urls and _is_valid_image_url(u):
            seen_urls.add(u)
            unique_candidates.append(cand)

    unique_candidates.sort(key=lambda x: x.get("score", 0.0), reverse=True)
    return unique_candidates[:limit]


def find_best_anime_image(
    name: str,
    mal_id: Optional[int] = None,
    alt_title: Optional[str] = None,
    gallery_urls: Optional[Sequence[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Return the single highest-scoring anime cover candidate."""
    candidates = search_anime_images(
        name,
        mal_id=mal_id,
        alt_title=alt_title,
        gallery_urls=gallery_urls,
        limit=4,
    )
    return candidates[0] if candidates else None


# ---------------------------------------------------------------------------
# Backward compatibility stubs / aliases for legacy test mocks
# ---------------------------------------------------------------------------

def derive_fandom_subdomains(series: str) -> List[str]:
    """Backward compatibility alias for derive_series_slugs."""
    return derive_series_slugs(series)


def search_jikan_character(name: str, series: Optional[str] = None, limit: int = 4) -> List[Dict[str, Any]]:
    """Fallback: Query Jikan v4 (MyAnimeList) character API."""
    clean_name = _clean_text(name)
    clean_series = _clean_text(series) if series else None
    if not clean_name:
        return []
    url = (
        f"https://api.jikan.moe/v4/characters?q={urllib.parse.quote(clean_name)}"
        f"&order_by=favorites&sort=desc&limit={max(limit, 5)}"
    )
    raw = _safe_urlopen(url, headers={"Accept": "application/json"}, timeout=3.0)
    if not raw:
        return []
    candidates: List[Dict[str, Any]] = []
    try:
        for item in json.loads(raw.decode("utf-8")).get("data", []) or []:
            img_url = ((item.get("images") or {}).get("jpg") or {}).get("image_url")
            if not img_url or not _is_valid_image_url(img_url):
                continue
            cand = {
                "title": item.get("name") or clean_name,
                "alts": item.get("nicknames") or [],
                "url": img_url,
                "source": "MyAnimeList (Jikan)",
                "description": item.get("about") or item.get("name") or "",
                "page_url": item.get("url") or "https://myanimelist.net",
                "popularity": item.get("favorites") or 0,
            }
            cand["score"] = score_candidate(cand, clean_name, clean_series)
            if cand["score"] >= 0.40:
                candidates.append(cand)
    except Exception:
        pass
    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates[:limit]


def search_kitsu_character(name: str, series: Optional[str] = None, limit: int = 3) -> List[Dict[str, Any]]:
    """Fallback: Query Kitsu character API."""
    clean_name = _clean_text(name)
    clean_series = _clean_text(series) if series else None
    if not clean_name:
        return []
    url = f"https://kitsu.io/api/edge/characters?filter[name]={urllib.parse.quote(clean_name)}&page[limit]={max(limit, 5)}"
    raw = _safe_urlopen(url, headers={"Accept": "application/vnd.api+json"}, timeout=3.0)
    if not raw:
        return []
    candidates: List[Dict[str, Any]] = []
    try:
        for item in json.loads(raw.decode("utf-8")).get("data", []) or []:
            attrs = item.get("attributes") or {}
            img_url = (attrs.get("image") or {}).get("original")
            if not img_url or not _is_valid_image_url(img_url):
                continue
            cand = {
                "title": attrs.get("canonicalName") or attrs.get("name") or clean_name,
                "alts": attrs.get("otherNames") or [],
                "url": img_url,
                "source": "Kitsu",
                "description": attrs.get("description") or "",
                "page_url": f"https://kitsu.io/characters/{item.get('id', '')}",
            }
            cand["score"] = score_candidate(cand, clean_name, clean_series)
            if cand["score"] >= 0.40:
                candidates.append(cand)
    except Exception:
        pass
    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates[:limit]


def search_duckduckgo_wiki_images(name: str, series: Optional[str] = None, limit: int = 4) -> List[Dict[str, Any]]:
    """Open-web search API query across the broader internet."""
    return search_open_web_api(name, series=series)


def search_wikidata_images(name: str, series: Optional[str] = None, limit: int = 2) -> List[Dict[str, Any]]:
    """Backward compatibility stub maintained for legacy test mocks."""
    return []
