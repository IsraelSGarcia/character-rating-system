"""Complete system archive export and restore module.

Provides a unified JSON archive preserving the entire database: characters,
collection metadata, immutable comparison history, snapshots, and configuration.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

from character_rating.config import SystemConfig
from character_rating.storage.collection_io import ImportedCharacter, ParsedCollection
from character_rating.storage.database import Database, StoredComparison


class ArchiveError(Exception):
    """Raised when an archive fails validation or cannot be restored."""

    pass


class SystemArchive:
    """Handles creating and restoring full data preservation archives."""

    ARCHIVE_FORMAT_VERSION = 1

    @classmethod
    def export_archive(cls, db: Database) -> str:
        """Export complete database state as a portable, lean JSON archive string."""
        now_iso = datetime.now(timezone.utc).isoformat()

        # 1. Collection metadata
        parsed_coll = db.get_parsed_collection()

        # 2. Characters
        chars = db.get_characters(active_only=False)

        # 3. All comparisons (pruned of redundant derived fields)
        comparisons, total_comps = db.get_comparisons_history(limit=1000000, offset=0)
        # Reverse to chronological order (seq 1, 2, ...)
        comp_dicts = [
            {
                "id": c.id,
                "seq": c.seq,
                "char1_id": c.char1_id,
                "char2_id": c.char2_id,
                "result": c.result,
                "timestamp": c.timestamp,
                "response_time_ms": c.response_time_ms,
                "notes": c.notes,
            }
            for c in reversed(comparisons)
        ]

        # 4. Snapshots: keep latest snapshot for instant cold-start restore;
        # intermediate ratings are deterministically reproducible from comparisons.
        latest_snap = db.get_latest_snapshot()
        snap_dicts = []
        if latest_snap:
            lean_ratings_data = {}
            for cid, cdata in latest_snap.ratings_data.items():
                if isinstance(cdata, dict):
                    lean_ratings_data[cid] = {
                        "theta": cdata.get("theta"),
                        "standard_error": cdata.get("standard_error"),
                        "ci_lower": cdata.get("ci_lower"),
                        "ci_upper": cdata.get("ci_upper"),
                        "rating": cdata.get("rating"),
                        "display_rating": cdata.get("display_rating"),
                        "rating_ci_lower": cdata.get("rating_ci_lower"),
                        "rating_ci_upper": cdata.get("rating_ci_upper"),
                        "uncertainty_margin": cdata.get("uncertainty_margin"),
                        "is_provisional": cdata.get("is_provisional", False),
                    }
                else:
                    lean_ratings_data[cid] = cdata

            snap_dicts = [
                {
                    "id": latest_snap.id,
                    "version": latest_snap.version,
                    "timestamp": latest_snap.timestamp,
                    "comparison_count": latest_snap.comparison_count,
                    "model_name": latest_snap.model_name,
                    "model_parameters": latest_snap.model_parameters,
                    "calibration_parameters": latest_snap.calibration_parameters,
                    "convergence_diagnostics": latest_snap.convergence_diagnostics,
                    "ratings_data": lean_ratings_data,
                }
            ]

        # 5. App config
        cfg = db.load_config().to_dict()

        archive_data = {
            "archive_format_version": cls.ARCHIVE_FORMAT_VERSION,
            "exported_at": now_iso,
            "collection_meta": {
                "version": parsed_coll.version,
                "settings": parsed_coll.settings,
                "group_configs": parsed_coll.group_configs,
                "extra_top_level": parsed_coll.extra_top_level,
            },
            "characters": chars,
            "comparisons": comp_dicts,
            "snapshots": snap_dicts,
            "config": cfg,
        }

        return json.dumps(archive_data, indent=2, ensure_ascii=False)

    @classmethod
    def restore_archive(
        cls, db: Database, archive_json: str
    ) -> Tuple[int, int, int]:
        """Validate and restore a complete system archive.

        Supports both Version 1 (legacy full snapshot) and Version 2 (lean format).

        Returns:
            Tuple of (characters_restored, comparisons_restored, snapshots_restored).

        Raises:
            ArchiveError: If archive structure is malformed or invalid.
        """
        try:
            data = json.loads(archive_json)
        except json.JSONDecodeError as exc:
            raise ArchiveError(f"Invalid JSON in archive: {exc}") from exc

        if not isinstance(data, dict):
            raise ArchiveError("Archive root must be an object.")

        fmt_ver = data.get("archive_format_version")
        if fmt_ver not in (1, 2):
            raise ArchiveError(
                f"Unsupported archive format version: {fmt_ver} (expected 1 or 2)"
            )

        if "characters" not in data or not isinstance(data["characters"], list):
            raise ArchiveError("Archive missing valid 'characters' list.")

        if "comparisons" not in data or not isinstance(data["comparisons"], list):
            raise ArchiveError("Archive missing valid 'comparisons' list.")

        if "snapshots" not in data or not isinstance(data["snapshots"], list):
            raise ArchiveError("Archive missing valid 'snapshots' list.")

        # Reconstruct into database inside a single atomic transaction
        with db._get_connection() as conn:
            # Clear existing tables safely
            conn.execute("DELETE FROM comparisons;")
            conn.execute("DELETE FROM snapshots;")
            conn.execute("DELETE FROM characters;")
            conn.execute("DELETE FROM collection_meta;")

            # 1. Restore collection metadata
            meta = data.get("collection_meta", {})
            conn.execute(
                """
                INSERT INTO collection_meta (id, version, settings_json, group_configs_json, top_level_extras_json, updated_at)
                VALUES (1, ?, ?, ?, ?, ?);
                """,
                (
                    meta.get("version", 2),
                    json.dumps(meta.get("settings", {})),
                    json.dumps(meta.get("group_configs", [])),
                    json.dumps(meta.get("extra_top_level", {})),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )

            # 2. Restore characters
            chars = data["characters"]
            for idx, c in enumerate(chars):
                is_active = 1 if c.get("is_active", True) else 0
                pool_status = c.get("pool_status")
                if pool_status not in ("active", "queued", "removed"):
                    pool_status = "active" if is_active else "removed"
                conn.execute(
                    """
                    INSERT INTO characters (id, name, created_at, updated_at, attributes_json, extra_fields_json, imported_at, order_index, is_active, pool_status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        c["id"],
                        c["name"],
                        c.get("created_at"),
                        c.get("updated_at"),
                        json.dumps(c.get("attributes", {})),
                        json.dumps(c.get("extra_fields", {})),
                        c.get("imported_at", datetime.now(timezone.utc).isoformat()),
                        c.get("order_index", idx),
                        is_active,
                        pool_status,
                    ),
                )

            # 3. Restore comparisons
            comps = data["comparisons"]
            for cmp in comps:
                res = cmp.get("result", "skip")
                is_tie = cmp.get("is_tie")
                if is_tie is None:
                    is_tie = 1 if res == "tie" else 0
                else:
                    is_tie = 1 if is_tie else 0

                is_skip = cmp.get("is_skip")
                if is_skip is None:
                    is_skip = 1 if res == "skip" else 0
                else:
                    is_skip = 1 if is_skip else 0

                winner_id = cmp.get("winner_id")
                loser_id = cmp.get("loser_id")
                if winner_id is None and not is_tie and not is_skip:
                    winner_id = cmp["char1_id"] if res == "char1" else (cmp["char2_id"] if res == "char2" else None)
                if loser_id is None and not is_tie and not is_skip:
                    loser_id = cmp["char2_id"] if res == "char1" else (cmp["char1_id"] if res == "char2" else None)

                conn.execute(
                    """
                    INSERT INTO comparisons (
                        id, seq, char1_id, char2_id, result, winner_id, loser_id,
                        is_tie, is_skip, timestamp, response_time_ms, notes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        cmp["id"],
                        cmp["seq"],
                        cmp["char1_id"],
                        cmp["char2_id"],
                        res,
                        winner_id,
                        loser_id,
                        is_tie,
                        is_skip,
                        cmp["timestamp"],
                        cmp.get("response_time_ms"),
                        cmp.get("notes"),
                    ),
                )

            # 4. Restore snapshots
            snaps = data["snapshots"]
            for s in snaps:
                conn.execute(
                    """
                    INSERT INTO snapshots (
                        id, version, timestamp, comparison_count, model_name,
                        model_params_json, calibration_params_json, diagnostics_json, ratings_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        s["id"],
                        s["version"],
                        s["timestamp"],
                        s["comparison_count"],
                        s["model_name"],
                        json.dumps(s.get("model_parameters", {})),
                        json.dumps(s.get("calibration_parameters", {})),
                        json.dumps(s.get("convergence_diagnostics", {})),
                        json.dumps(s.get("ratings_data", {})),
                    ),
                )

            # 5. Restore config if present
            if "config" in data and isinstance(data["config"], dict):
                conn.execute(
                    """
                    INSERT INTO app_config (key, value_json, updated_at)
                    VALUES ('system_config', ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json;
                    """,
                    (
                        json.dumps(data["config"]),
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )

        return len(chars), len(comps), len(snaps)
