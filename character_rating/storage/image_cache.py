"""Local filesystem image cache for character portraits.

Ensures character portraits are stored locally, avoiding external hotlinking
restrictions (CORS/Referer blocks from Fandom/Wikia), eliminating network
latency during comparisons, and allowing 100% offline usage.
"""

from __future__ import annotations

import logging
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class ImageCache:
    """Manages downloading, storing, and serving local character portraits."""

    SUPPORTED_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg")

    def __init__(self, cache_dir: str | Path = "data/cache/images") -> None:
        self.cache_dir = Path(cache_dir).resolve()
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def get_cached_path(self, character_id: str) -> Optional[Path]:
        """Return the local filesystem path for a cached character image, if exists."""
        clean_id = self._sanitize_id(character_id)
        for ext in self.SUPPORTED_EXTS:
            p = self.cache_dir / f"{clean_id}{ext}"
            if p.exists() and p.stat().st_size > 0:
                return p
        return None

    def get_cached_url(self, character_id: str) -> Optional[str]:
        """Return the local API URL if the character image is cached, with cache-busting timestamp."""
        p = self.get_cached_path(character_id)
        if p:
            mtime = int(p.stat().st_mtime)
            return f"/api/characters/{character_id}/image-file?v={mtime}"
        return None

    def cache_image_from_url(
        self, character_id: str, remote_url: str, timeout: float = 8.0
    ) -> Optional[str]:
        """Download remote image with appropriate domain headers and save locally."""
        if not remote_url or not remote_url.startswith(("http://", "https://")):
            return None

        clean_id = self._sanitize_id(character_id)
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }

        # Set specific Referer required by CDN anti-hotlinking protections
        if "wikia.nocookie.net" in remote_url or "fandom.com" in remote_url:
            m = re.search(r"static\.wikia\.nocookie\.net/([a-zA-Z0-9_-]+)/", remote_url)
            sub = m.group(1) if m else "community"
            if sub in ("p__", "protagonist"):
                headers["Referer"] = "https://hero.fandom.com/"
            elif sub == "antagonist":
                headers["Referer"] = "https://villains.fandom.com/"
            else:
                headers["Referer"] = f"https://{sub}.fandom.com/"
        elif "wikimedia.org" in remote_url or "wikipedia.org" in remote_url:
            headers["Referer"] = "https://en.wikipedia.org/"

        # Determine extension
        ext = ".jpg"
        clean_path = remote_url.split("?")[0].lower()
        for e in self.SUPPORTED_EXTS:
            if clean_path.endswith(e):
                ext = e
                break

        target_file = self.cache_dir / f"{clean_id}{ext}"
        try:
            req = urllib.request.Request(remote_url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()

            if len(data) < 100 or not self._is_valid_image_bytes(data):
                logger.warning(f"Downloaded payload for {character_id} is not a valid image ({len(data)} bytes).")
                return None

            # Remove previous cache files with other extensions for this character
            for old_ext in self.SUPPORTED_EXTS:
                old_p = self.cache_dir / f"{clean_id}{old_ext}"
                if old_p.exists() and old_p != target_file:
                    try:
                        old_p.unlink()
                    except OSError:
                        pass

            target_file.write_bytes(data)
            logger.info(f"Successfully cached portrait for '{character_id}' ({len(data)} bytes).")
            return f"/api/characters/{character_id}/image-file"
        except Exception as exc:
            logger.warning(f"Failed to download/cache image for '{character_id}' from {remote_url}: {exc}")
            return None

    def remove_cached_image(self, character_id: str) -> bool:
        """Delete cached image file(s) for a specific character from disk."""
        clean_id = self._sanitize_id(character_id)
        deleted = False
        for ext in self.SUPPORTED_EXTS:
            p = self.cache_dir / f"{clean_id}{ext}"
            if p.exists():
                try:
                    p.unlink()
                    deleted = True
                except OSError as exc:
                    logger.debug(f"Failed to remove cached file {p}: {exc}")
        return deleted

    @staticmethod
    def _is_valid_image_bytes(data: bytes) -> bool:
        """Verify payload starts with a recognized image magic header."""
        if data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a", b"BM")):
            return True
        if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return True
        if len(data) >= 12 and data[4:8] == b"ftyp":
            return True
        head = data[:256].lstrip().lower()
        if head.startswith((b"<svg", b"<?xml")):
            return True
        return False

    def clear_cache(self) -> int:
        """Delete all cached character portrait files from disk."""
        removed = 0
        for p in self.cache_dir.glob("*"):
            if p.is_file() and p.suffix.lower() in self.SUPPORTED_EXTS:
                try:
                    p.unlink()
                    removed += 1
                except OSError as exc:
                    logger.debug(f"Failed to remove cached file {p}: {exc}")
        return removed

    def _sanitize_id(self, character_id: str) -> str:
        """Sanitize character identifier for filesystem storage."""
        return re.sub(r"[^a-zA-Z0-9_-]", "_", character_id)
