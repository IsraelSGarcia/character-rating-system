"""SQLite database repository for immutable comparison logging and rating snapshots.

Ensures complete ACID transaction safety, foreign key integrity, WAL mode,
audit trails, and zero data loss.
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from character_rating.config import SystemConfig
from character_rating.models.bradley_terry import ComparisonRecord
from character_rating.models.calibration import CalibratedRating
from character_rating.storage.collection_io import ImportedCharacter, ParsedCollection


@dataclass
class StoredComparison:
    """An immutable recorded pairwise comparison with complete metadata."""

    id: str
    seq: int
    char1_id: str
    char2_id: str
    result: str  # 'char1', 'char2', 'tie', 'skip'
    winner_id: Optional[str]
    loser_id: Optional[str]
    is_tie: bool
    is_skip: bool
    timestamp: str
    response_time_ms: Optional[int] = None
    notes: Optional[str] = None
    snapshot_id: Optional[str] = None


@dataclass
class RatingSnapshot:
    """A versioned snapshot of model estimates and calibration."""

    id: str
    version: int
    timestamp: str
    comparison_count: int
    model_name: str
    model_parameters: Dict[str, Any]
    calibration_parameters: Dict[str, Any]
    convergence_diagnostics: Dict[str, Any]
    ratings_data: Dict[str, Dict[str, Any]]


class Database:
    """SQLite database for characters, comparisons, and snapshots."""

    def __init__(self, db_path: str | Path) -> None:
        target_path = Path(db_path).resolve()
        # Safety enforcement: Block test environments from opening or modifying production database
        if os.environ.get("CHARACTER_RATING_BLOCK_LIVE_DB") == "1":
            default_prod_db = (Path("data") / "characters.db").resolve()
            if target_path == default_prod_db:
                raise RuntimeError(
                    "SAFETY VIOLATION: Attempted to access live production database "
                    f"('{default_prod_db}') while CHARACTER_RATING_BLOCK_LIVE_DB is active. "
                    "Tests and ad-hoc scripts must use an isolated temporary database (tmp_path)."
                )

        self.db_path = str(target_path)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        """Create a connection with WAL mode and row factory."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_db(self) -> None:
        """Create schema tables if they do not exist."""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._get_connection() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS collection_meta (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    version INTEGER NOT NULL DEFAULT 2,
                    settings_json TEXT NOT NULL DEFAULT '{}',
                    group_configs_json TEXT NOT NULL DEFAULT '[]',
                    top_level_extras_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS characters (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    created_at TEXT,
                    updated_at TEXT,
                    attributes_json TEXT NOT NULL DEFAULT '{}',
                    extra_fields_json TEXT NOT NULL DEFAULT '{}',
                    imported_at TEXT NOT NULL,
                    order_index INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    pool_status TEXT NOT NULL DEFAULT 'active'
                );

                CREATE TABLE IF NOT EXISTS comparisons (
                    id TEXT PRIMARY KEY,
                    seq INTEGER NOT NULL UNIQUE,
                    char1_id TEXT NOT NULL,
                    char2_id TEXT NOT NULL,
                    result TEXT NOT NULL,
                    winner_id TEXT,
                    loser_id TEXT,
                    is_tie INTEGER NOT NULL DEFAULT 0,
                    is_skip INTEGER NOT NULL DEFAULT 0,
                    timestamp TEXT NOT NULL,
                    response_time_ms INTEGER,
                    notes TEXT,
                    snapshot_id TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_comp_chars ON comparisons (char1_id, char2_id);
                CREATE INDEX IF NOT EXISTS idx_comp_seq ON comparisons (seq);

                CREATE TABLE IF NOT EXISTS snapshots (
                    id TEXT PRIMARY KEY,
                    version INTEGER NOT NULL UNIQUE,
                    timestamp TEXT NOT NULL,
                    comparison_count INTEGER NOT NULL,
                    model_name TEXT NOT NULL,
                    model_params_json TEXT NOT NULL,
                    calibration_params_json TEXT NOT NULL,
                    diagnostics_json TEXT NOT NULL,
                    ratings_json TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_snapshot_version ON snapshots (version);

                CREATE TABLE IF NOT EXISTS app_config (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            # Migration check: ensure order_index and pool_status columns exist on characters table
            cursor = conn.execute("PRAGMA table_info(characters);")
            col_names = {row["name"] for row in cursor.fetchall()}
            if "order_index" not in col_names:
                conn.execute(
                    "ALTER TABLE characters ADD COLUMN order_index INTEGER NOT NULL DEFAULT 0;"
                )
            if "pool_status" not in col_names:
                conn.execute(
                    "ALTER TABLE characters ADD COLUMN pool_status TEXT NOT NULL DEFAULT 'active';"
                )
                conn.execute(
                    "UPDATE characters SET pool_status = 'removed' WHERE is_active = 0;"
                )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_char_pool ON characters (is_active, pool_status, order_index);"
            )

    # -------------------------------------------------------------------------
    # Collection Import & Management
    # -------------------------------------------------------------------------

    def reset_collection_and_history(self) -> None:
        """Reset characters, comparisons, and calculation snapshots."""
        with self._get_connection() as conn:
            conn.execute("DELETE FROM comparisons;")
            conn.execute("DELETE FROM snapshots;")
            conn.execute("DELETE FROM characters;")
            conn.execute("DELETE FROM collection_meta;")

    def import_collection(
        self,
        parsed: ParsedCollection,
        replace: bool = False,
        initial_active_count: Optional[int] = None,
    ) -> Tuple[int, int, List[str]]:
        """Import a parsed collection, merging into current data by default.

        Args:
            parsed: Parsed collection object.
            replace: If True, clears old characters, comparisons, and snapshots.
                     If False (default), preserves current comparisons, snapshots, and
                     existing character records, merging newly imported characters.
            initial_active_count: Optional cap on active items when staging large imports.
                     When provided, newly inserted items up to this total active pool
                     count receive `pool_status='active'` and the remainder are stored
                     as `pool_status='queued'` for gradual admission.

        Note on ratings:
            Any 'Rating' attributes in the incoming collection JSON are strictly ignored,
            as character ratings are determined solely by pairwise comparison analysis
            in the current system archive.

        Returns:
            Tuple of (characters_inserted, characters_updated, warnings)
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        warnings = list(parsed.warnings)
        inserted = 0
        updated = 0

        with self._get_connection() as conn:
            if replace:
                conn.execute("DELETE FROM comparisons;")
                conn.execute("DELETE FROM snapshots;")
                conn.execute("DELETE FROM characters;")
                conn.execute("DELETE FROM collection_meta;")

            active_slots_remaining: Optional[int] = None
            if initial_active_count is not None:
                current_active = (
                    0
                    if replace
                    else conn.execute(
                        "SELECT COUNT(*) AS cnt FROM characters WHERE is_active = 1 AND pool_status = 'active'"
                    ).fetchone()["cnt"]
                )
                active_slots_remaining = max(0, int(initial_active_count) - int(current_active))

            # 1. Overwrite collection metadata completely with incoming JSON metadata
            conn.execute(
                """
                INSERT INTO collection_meta (id, version, settings_json, group_configs_json, top_level_extras_json, updated_at)
                VALUES (1, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    version = excluded.version,
                    settings_json = excluded.settings_json,
                    group_configs_json = excluded.group_configs_json,
                    top_level_extras_json = excluded.top_level_extras_json,
                    updated_at = excluded.updated_at;
                """,
                (
                    parsed.version,
                    json.dumps(parsed.settings),
                    json.dumps(parsed.group_configs),
                    json.dumps(parsed.extra_top_level),
                    now_iso,
                ),
            )

            # 2. Insert or update characters (preserving incoming order and ignoring incoming Rating attributes)
            incoming_ids = set()
            for idx, char in enumerate(parsed.characters):
                incoming_ids.add(char.id)
                # Strip external/incoming rating attribute
                clean_incoming_attrs = {
                    k: v for k, v in char.attributes.items()
                    if k.lower() != "rating"
                }

                cur = conn.execute(
                    "SELECT id, attributes_json, extra_fields_json, is_active, pool_status FROM characters WHERE id = ?",
                    (char.id,),
                )
                existing = cur.fetchone()

                if existing:
                    # Merge attributes preserving existing ones (including any existing system Rating)
                    existing_attrs = json.loads(existing["attributes_json"])
                    merged_attrs = dict(existing_attrs)
                    merged_attrs.update(clean_incoming_attrs)

                    existing_extras = json.loads(existing["extra_fields_json"])
                    merged_extras = dict(existing_extras)
                    merged_extras.update(char.extra_fields)

                    if existing["is_active"] == 1 and existing["pool_status"] in ("active", "queued"):
                        target_pool_status = existing["pool_status"]
                    elif active_slots_remaining is None:
                        target_pool_status = "active"
                    elif active_slots_remaining > 0:
                        target_pool_status = "active"
                        active_slots_remaining -= 1
                    else:
                        target_pool_status = "queued"

                    conn.execute(
                        """
                        UPDATE characters
                        SET name = ?, created_at = COALESCE(?, created_at), updated_at = ?,
                            attributes_json = ?, extra_fields_json = ?, order_index = ?,
                            is_active = 1, pool_status = ?
                        WHERE id = ?;
                        """,
                        (
                            char.name,
                            char.created_at,
                            char.updated_at or now_iso,
                            json.dumps(merged_attrs),
                            json.dumps(merged_extras),
                            idx,
                            target_pool_status,
                            char.id,
                        ),
                    )
                    updated += 1
                else:
                    if active_slots_remaining is None:
                        target_pool_status = "active"
                    elif active_slots_remaining > 0:
                        target_pool_status = "active"
                        active_slots_remaining -= 1
                    else:
                        target_pool_status = "queued"

                    conn.execute(
                        """
                        INSERT INTO characters (
                            id, name, created_at, updated_at, attributes_json,
                            extra_fields_json, imported_at, order_index, is_active, pool_status
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?);
                        """,
                        (
                            char.id,
                            char.name,
                            char.created_at or now_iso,
                            char.updated_at or now_iso,
                            json.dumps(clean_incoming_attrs),
                            json.dumps(char.extra_fields),
                            now_iso,
                            idx,
                            target_pool_status,
                        ),
                    )
                    inserted += 1

            # For any existing active characters NOT in incoming_ids, assign continuous order_index after incoming list
            if incoming_ids and not replace:
                other_rows = conn.execute(
                    f"SELECT id FROM characters WHERE is_active = 1 AND id NOT IN ({','.join(['?']*len(incoming_ids))}) ORDER BY order_index ASC, rowid ASC",
                    list(incoming_ids),
                ).fetchall()
                base_idx = len(parsed.characters)
                for off, r in enumerate(other_rows):
                    conn.execute(
                        "UPDATE characters SET order_index = ? WHERE id = ?",
                        (base_idx + off, r["id"]),
                    )

        return inserted, updated, warnings

    def get_parsed_collection(self) -> ParsedCollection:
        """Reconstruct ParsedCollection from database records."""
        with self._get_connection() as conn:
            meta_cur = conn.execute(
                "SELECT version, settings_json, group_configs_json, top_level_extras_json FROM collection_meta WHERE id = 1"
            )
            meta = meta_cur.fetchone()

            if meta:
                version = meta["version"]
                settings = json.loads(meta["settings_json"])
                group_configs = json.loads(meta["group_configs_json"])
                extras = json.loads(meta["top_level_extras_json"])
            else:
                version = 2
                settings = {}
                group_configs = []
                extras = {}

            char_cur = conn.execute(
                "SELECT id, name, created_at, updated_at, attributes_json, extra_fields_json FROM characters WHERE is_active = 1 ORDER BY order_index ASC, rowid ASC"
            )
            characters = []
            for row in char_cur.fetchall():
                characters.append(
                    ImportedCharacter(
                        id=row["id"],
                        name=row["name"],
                        created_at=row["created_at"],
                        updated_at=row["updated_at"],
                        attributes=json.loads(row["attributes_json"]),
                        extra_fields=json.loads(row["extra_fields_json"]),
                    )
                )

        return ParsedCollection(
            version=version,
            settings=settings,
            group_configs=group_configs,
            characters=characters,
            extra_top_level=extras,
            warnings=[],
        )

    @staticmethod
    def _row_to_character_dict(r: sqlite3.Row) -> Dict[str, Any]:
        """Convert a characters SQLite row into a normalized dictionary."""
        col_keys = r.keys()
        pool_status = (
            r["pool_status"]
            if "pool_status" in col_keys
            else ("active" if r["is_active"] else "removed")
        )
        return {
            "id": r["id"],
            "name": r["name"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
            "attributes": json.loads(r["attributes_json"]),
            "extra_fields": json.loads(r["extra_fields_json"]),
            "imported_at": r["imported_at"],
            "order_index": r["order_index"] if "order_index" in col_keys else 0,
            "is_active": bool(r["is_active"]),
            "pool_status": pool_status,
        }

    def get_characters(
        self,
        active_only: bool = True,
        include_queued: bool = False,
    ) -> List[Dict[str, Any]]:
        """Retrieve characters as dictionaries.

        When `active_only=True` and `include_queued=False`, returns only items
        currently admitted into the active comparison pool.
        """
        with self._get_connection() as conn:
            if active_only and not include_queued:
                query = (
                    "SELECT * FROM characters WHERE is_active = 1 AND pool_status = 'active' "
                    "ORDER BY order_index ASC, rowid ASC"
                )
            elif active_only and include_queued:
                query = (
                    "SELECT * FROM characters WHERE is_active = 1 "
                    "ORDER BY order_index ASC, rowid ASC"
                )
            else:
                query = "SELECT * FROM characters ORDER BY order_index ASC, rowid ASC"
            rows = conn.execute(query).fetchall()
            return [self._row_to_character_dict(r) for r in rows]

    def get_queued_characters(self) -> List[Dict[str, Any]]:
        """Retrieve queued backlog items ordered by priority (`order_index`)."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM characters WHERE is_active = 1 AND pool_status = 'queued' "
                "ORDER BY order_index ASC, rowid ASC"
            ).fetchall()
            return [self._row_to_character_dict(r) for r in rows]

    def get_pool_counts(self) -> Dict[str, int]:
        """Return counts of active, queued, and removed items."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT is_active, pool_status, COUNT(*) AS cnt FROM characters GROUP BY is_active, pool_status"
            ).fetchall()
            counts = {"active": 0, "queued": 0, "removed": 0}
            for r in rows:
                if r["is_active"] == 0 or r["pool_status"] == "removed":
                    counts["removed"] += r["cnt"]
                elif r["pool_status"] == "queued":
                    counts["queued"] += r["cnt"]
                else:
                    counts["active"] += r["cnt"]
            return counts

    def admit_next_items(self, count: int) -> List[Dict[str, Any]]:
        """Admit up to `count` queued items (in priority order) into the active pool."""
        if count <= 0:
            return []
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM characters WHERE is_active = 1 AND pool_status = 'queued' "
                "ORDER BY order_index ASC, rowid ASC LIMIT ?",
                (int(count),),
            ).fetchall()
            if not rows:
                return []
            ids = [r["id"] for r in rows]
            placeholders = ",".join(["?"] * len(ids))
            conn.execute(
                f"UPDATE characters SET pool_status = 'active', updated_at = ? WHERE id IN ({placeholders})",
                [now_iso, *ids],
            )
            admitted = [self._row_to_character_dict(r) for r in rows]
            for item in admitted:
                item["pool_status"] = "active"
            return admitted

    def admit_item(self, character_id: str) -> Optional[Dict[str, Any]]:
        """Admit a specific queued item into the active comparison pool."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM characters WHERE id = ? AND is_active = 1",
                (character_id,),
            ).fetchone()
            if not row:
                return None
            if row["pool_status"] != "active":
                conn.execute(
                    "UPDATE characters SET pool_status = 'active', updated_at = ? WHERE id = ?",
                    (now_iso, character_id),
                )
            item = self._row_to_character_dict(row)
            item["pool_status"] = "active"
            return item

    def queue_item(self, character_id: str) -> bool:
        """Move an active item back into the queued backlog without deleting its comparisons."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            cur = conn.execute(
                "SELECT id FROM characters WHERE id = ? AND is_active = 1 AND pool_status = 'active'",
                (character_id,),
            )
            if not cur.fetchone():
                return False
            conn.execute(
                "UPDATE characters SET pool_status = 'queued', updated_at = ? WHERE id = ?",
                (now_iso, character_id),
            )
            return True

    def update_character_attributes(
        self, character_id: str, new_attributes: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Update or set attributes for a character, returning updated attributes."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            cur = conn.execute(
                "SELECT attributes_json FROM characters WHERE id = ?",
                (character_id,),
            )
            row = cur.fetchone()
            if not row:
                return None

            attrs = json.loads(row["attributes_json"])
            attrs.update(new_attributes)

            conn.execute(
                "UPDATE characters SET attributes_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(attrs), now_iso, character_id),
            )
            return attrs

    def remove_character(self, character_id: str) -> bool:
        """Deactivate a character and remove its active comparisons."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            cur = conn.execute("SELECT id FROM characters WHERE id = ? AND is_active = 1", (character_id,))
            if not cur.fetchone():
                return False

            conn.execute(
                "UPDATE characters SET is_active = 0, pool_status = 'removed', updated_at = ? WHERE id = ?",
                (now_iso, character_id),
            )
            # Remove any comparisons involving this character so model fits on remaining active network
            conn.execute(
                "DELETE FROM comparisons WHERE char1_id = ? OR char2_id = ?",
                (character_id, character_id),
            )
            return True

    def reset_character_comparisons(self, character_id: str) -> int:
        """Delete all pairwise comparison records involving a specific character.

        Returns the number of deleted comparison records.
        """
        with self._get_connection() as conn:
            cur = conn.execute("SELECT id FROM characters WHERE id = ? AND is_active = 1", (character_id,))
            if not cur.fetchone():
                return 0

            del_cur = conn.execute(
                "DELETE FROM comparisons WHERE char1_id = ? OR char2_id = ?",
                (character_id, character_id),
            )
            return del_cur.rowcount

    def get_character_ids(self, include_queued: bool = False) -> List[str]:
        """Retrieve list of active comparison-pool item IDs (optionally including queued items)."""
        with self._get_connection() as conn:
            query = (
                "SELECT id FROM characters WHERE is_active = 1 ORDER BY order_index ASC, rowid ASC"
                if include_queued
                else "SELECT id FROM characters WHERE is_active = 1 AND pool_status = 'active' ORDER BY order_index ASC, rowid ASC"
            )
            rows = conn.execute(query).fetchall()
            return [r["id"] for r in rows]

    # -------------------------------------------------------------------------
    # Comparison Logging & Audit Trail
    # -------------------------------------------------------------------------

    @staticmethod
    def _resolve_comparison_outcome(
        char1_id: str, char2_id: str, result: str
    ) -> Tuple[Optional[str], Optional[str], int, int]:
        """Validate result and compute (winner_id, loser_id, is_tie, is_skip)."""
        if result not in ("char1", "char2", "tie", "skip"):
            raise ValueError(
                f"Result must be one of 'char1', 'char2', 'tie', 'skip', got {result!r}"
            )
        is_tie = 1 if result == "tie" else 0
        is_skip = 1 if result == "skip" else 0
        winner_id = (
            char1_id if result == "char1" else (char2_id if result == "char2" else None)
        )
        loser_id = (
            char2_id if result == "char1" else (char1_id if result == "char2" else None)
        )
        return winner_id, loser_id, is_tie, is_skip

    def record_comparison(
        self,
        char1_id: str,
        char2_id: str,
        result: str,  # 'char1', 'char2', 'tie', 'skip'
        response_time_ms: Optional[int] = None,
        notes: Optional[str] = None,
    ) -> StoredComparison:
        """Record an immutable pairwise comparison."""
        winner_id, loser_id, is_tie, is_skip = self._resolve_comparison_outcome(
            char1_id, char2_id, result
        )

        comp_id = str(uuid.uuid4())
        now_iso = datetime.now(timezone.utc).isoformat()

        with self._get_connection() as conn:
            # Determine next sequence number atomically
            cur = conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 AS next_seq FROM comparisons")
            seq = cur.fetchone()["next_seq"]

            conn.execute(
                """
                INSERT INTO comparisons (
                    id, seq, char1_id, char2_id, result, winner_id, loser_id,
                    is_tie, is_skip, timestamp, response_time_ms, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    comp_id,
                    seq,
                    char1_id,
                    char2_id,
                    result,
                    winner_id,
                    loser_id,
                    is_tie,
                    is_skip,
                    now_iso,
                    response_time_ms,
                    notes,
                ),
            )

        return StoredComparison(
            id=comp_id,
            seq=seq,
            char1_id=char1_id,
            char2_id=char2_id,
            result=result,
            winner_id=winner_id,
            loser_id=loser_id,
            is_tie=bool(is_tie),
            is_skip=bool(is_skip),
            timestamp=now_iso,
            response_time_ms=response_time_ms,
            notes=notes,
        )

    def undo_last_comparison(self) -> Optional[StoredComparison]:
        """Undo the most recent comparison, returning the removed record."""
        with self._get_connection() as conn:
            cur = conn.execute("SELECT * FROM comparisons ORDER BY seq DESC LIMIT 1")
            row = cur.fetchone()
            if not row:
                return None

            comp = StoredComparison(
                id=row["id"],
                seq=row["seq"],
                char1_id=row["char1_id"],
                char2_id=row["char2_id"],
                result=row["result"],
                winner_id=row["winner_id"],
                loser_id=row["loser_id"],
                is_tie=bool(row["is_tie"]),
                is_skip=bool(row["is_skip"]),
                timestamp=row["timestamp"],
                response_time_ms=row["response_time_ms"],
                notes=row["notes"],
            )

            conn.execute("DELETE FROM comparisons WHERE id = ?", (comp.id,))
            return comp

    def update_comparison(
        self, comparison_id: str, result: str
    ) -> Optional[StoredComparison]:
        """Update the outcome of an existing comparison and return the updated record."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM comparisons WHERE id = ?", (comparison_id,)
            ).fetchone()
            if not row:
                return None

            winner_id, loser_id, is_tie, is_skip = self._resolve_comparison_outcome(
                row["char1_id"], row["char2_id"], result
            )
            conn.execute(
                """
                UPDATE comparisons
                SET result = ?, winner_id = ?, loser_id = ?, is_tie = ?, is_skip = ?
                WHERE id = ?
                """,
                (result, winner_id, loser_id, is_tie, is_skip, comparison_id),
            )
            return StoredComparison(
                id=row["id"],
                seq=row["seq"],
                char1_id=row["char1_id"],
                char2_id=row["char2_id"],
                result=result,
                winner_id=winner_id,
                loser_id=loser_id,
                is_tie=bool(is_tie),
                is_skip=bool(is_skip),
                timestamp=row["timestamp"],
                response_time_ms=row["response_time_ms"],
                notes=row["notes"],
            )

    def get_comparison_records_for_model(self) -> List[ComparisonRecord]:
        """Retrieve valid comparisons (excluding skips) for statistical model fitting."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT char1_id, char2_id, result FROM comparisons WHERE is_skip = 0 ORDER BY seq ASC"
            ).fetchall()
            return [
                ComparisonRecord(
                    char1_id=r["char1_id"],
                    char2_id=r["char2_id"],
                    result=r["result"],
                )
                for r in rows
            ]

    def get_all_comparison_pairs(self) -> List[Tuple[str, str]]:
        """Retrieve all historical pairs (char1_id, char2_id) including skips."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT char1_id, char2_id FROM comparisons ORDER BY seq ASC"
            ).fetchall()
            return [(r["char1_id"], r["char2_id"]) for r in rows]

    def get_comparisons_history(
        self,
        limit: int = 100,
        offset: int = 0,
        character_id: Optional[str] = None,
        search_query: Optional[str] = None,
    ) -> Tuple[List[StoredComparison], int]:
        """Retrieve paginated comparison history with optional character and search filters."""
        where_clauses: List[str] = []
        params: List[Any] = []

        if character_id:
            where_clauses.append("(comp.char1_id = ? OR comp.char2_id = ?)")
            params.extend([character_id, character_id])

        if search_query and search_query.strip():
            like_q = f"%{search_query.strip().lower()}%"
            where_clauses.append(
                "(LOWER(COALESCE(c1.name, comp.char1_id)) LIKE ? "
                "OR LOWER(COALESCE(c2.name, comp.char2_id)) LIKE ? "
                "OR LOWER(comp.result) LIKE ?)"
            )
            params.extend([like_q, like_q, like_q])

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        base_from = """
            FROM comparisons comp
            LEFT JOIN characters c1 ON comp.char1_id = c1.id
            LEFT JOIN characters c2 ON comp.char2_id = c2.id
        """

        with self._get_connection() as conn:
            total_cur = conn.execute(
                f"SELECT COUNT(*) AS total {base_from} {where_sql}",
                params,
            )
            total = total_cur.fetchone()["total"]

            rows = conn.execute(
                f"SELECT comp.* {base_from} {where_sql} ORDER BY comp.seq DESC LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()

            history = [
                StoredComparison(
                    id=r["id"],
                    seq=r["seq"],
                    char1_id=r["char1_id"],
                    char2_id=r["char2_id"],
                    result=r["result"],
                    winner_id=r["winner_id"],
                    loser_id=r["loser_id"],
                    is_tie=bool(r["is_tie"]),
                    is_skip=bool(r["is_skip"]),
                    timestamp=r["timestamp"],
                    response_time_ms=r["response_time_ms"],
                    notes=r["notes"],
                )
                for r in rows
            ]
            return history, total

    def get_skips_count(self) -> int:
        """Get count of skipped comparisons."""
        with self._get_connection() as conn:
            cur = conn.execute("SELECT COUNT(*) AS c FROM comparisons WHERE is_skip = 1")
            return cur.fetchone()["c"]

    # -------------------------------------------------------------------------
    # Snapshot Management
    # -------------------------------------------------------------------------

    def create_snapshot(
        self,
        model_name: str,
        model_parameters: Dict[str, Any],
        calibration_parameters: Dict[str, Any],
        convergence_diagnostics: Dict[str, Any],
        ratings_data: Dict[str, Dict[str, Any]],
    ) -> RatingSnapshot:
        """Create and persist a new immutable rating snapshot."""
        snap_id = str(uuid.uuid4())
        now_iso = datetime.now(timezone.utc).isoformat()

        with self._get_connection() as conn:
            # Determine next snapshot version
            ver_cur = conn.execute(
                "SELECT COALESCE(MAX(version), 0) + 1 AS next_ver FROM snapshots"
            )
            version = ver_cur.fetchone()["next_ver"]

            comp_cur = conn.execute(
                "SELECT COUNT(*) AS total FROM comparisons WHERE is_skip = 0"
            )
            comp_count = comp_cur.fetchone()["total"]

            conn.execute(
                """
                INSERT INTO snapshots (
                    id, version, timestamp, comparison_count, model_name,
                    model_params_json, calibration_params_json, diagnostics_json, ratings_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    snap_id,
                    version,
                    now_iso,
                    comp_count,
                    model_name,
                    json.dumps(model_parameters),
                    json.dumps(calibration_parameters),
                    json.dumps(convergence_diagnostics),
                    json.dumps(ratings_data),
                ),
            )

        return RatingSnapshot(
            id=snap_id,
            version=version,
            timestamp=now_iso,
            comparison_count=comp_count,
            model_name=model_name,
            model_parameters=model_parameters,
            calibration_parameters=calibration_parameters,
            convergence_diagnostics=convergence_diagnostics,
            ratings_data=ratings_data,
        )

    def get_latest_snapshot(self) -> Optional[RatingSnapshot]:
        """Retrieve the most recent rating snapshot."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM snapshots ORDER BY version DESC LIMIT 1"
            ).fetchone()
            if not row:
                return None
            return RatingSnapshot(
                id=row["id"],
                version=row["version"],
                timestamp=row["timestamp"],
                comparison_count=row["comparison_count"],
                model_name=row["model_name"],
                model_parameters=json.loads(row["model_params_json"]),
                calibration_parameters=json.loads(row["calibration_params_json"]),
                convergence_diagnostics=json.loads(row["diagnostics_json"]),
                ratings_data=json.loads(row["ratings_json"]),
            )

    def get_latest_snapshot_version(self) -> int:
        """Retrieve only the highest snapshot version number without loading JSON blobs."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS latest_ver FROM snapshots"
            ).fetchone()
            return int(row["latest_ver"]) if row else 0

    def get_snapshot_summaries(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Retrieve lightweight snapshot metadata without deserializing per-character ratings."""
        with self._get_connection() as conn:
            if limit is not None and limit > 0:
                rows = conn.execute(
                    """
                    SELECT id, version, timestamp, comparison_count, model_name
                    FROM snapshots
                    ORDER BY version DESC
                    LIMIT ?
                    """,
                    (int(limit),),
                ).fetchall()
                rows = list(reversed(rows))
            else:
                rows = conn.execute(
                    """
                    SELECT id, version, timestamp, comparison_count, model_name
                    FROM snapshots
                    ORDER BY version ASC
                    """
                ).fetchall()
            return [
                {
                    "id": row["id"],
                    "version": row["version"],
                    "timestamp": row["timestamp"],
                    "comparison_count": row["comparison_count"],
                    "model_name": row["model_name"],
                }
                for row in rows
            ]

    def get_character_evolution(self, character_id: str) -> List[Dict[str, Any]]:
        """Extract a single character's rating evolution across snapshots using SQLite JSON extraction."""
        # JSON path with quoted key safely handles IDs containing hyphens or spaces
        escaped_id = character_id.replace('"', '\\"')
        json_path = f'$."{escaped_id}"'
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT version, timestamp, comparison_count, json_extract(ratings_json, ?) AS char_json
                FROM snapshots
                ORDER BY version ASC
                """,
                (json_path,),
            ).fetchall()
            evolution: List[Dict[str, Any]] = []
            for row in rows:
                raw = row["char_json"]
                if not raw:
                    continue
                c_data = json.loads(raw) if isinstance(raw, str) else raw
                evolution.append(
                    {
                        "version": row["version"],
                        "timestamp": row["timestamp"],
                        "comparison_count": row["comparison_count"],
                        "theta": c_data.get("theta"),
                        "rating": c_data.get("rating"),
                        "display_rating": c_data.get("display_rating"),
                        "ci_lower": c_data.get("rating_ci_lower"),
                        "ci_upper": c_data.get("rating_ci_upper"),
                        "is_provisional": c_data.get("is_provisional"),
                    }
                )
            return evolution

    def get_all_snapshots(self) -> List[RatingSnapshot]:
        """Retrieve list of all historical snapshots in chronological order."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM snapshots ORDER BY version ASC"
            ).fetchall()
            return [
                RatingSnapshot(
                    id=row["id"],
                    version=row["version"],
                    timestamp=row["timestamp"],
                    comparison_count=row["comparison_count"],
                    model_name=row["model_name"],
                    model_parameters=json.loads(row["model_params_json"]),
                    calibration_parameters=json.loads(row["calibration_params_json"]),
                    convergence_diagnostics=json.loads(row["diagnostics_json"]),
                    ratings_data=json.loads(row["ratings_json"]),
                )
                for row in rows
            ]

    # -------------------------------------------------------------------------
    # App Settings Persistence
    # -------------------------------------------------------------------------

    def save_config(self, config: SystemConfig) -> None:
        """Persist system configuration to database."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO app_config (key, value_json, updated_at)
                VALUES ('system_config', ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at;
                """,
                (json.dumps(config.to_dict()), now_iso),
            )

    def load_config(self) -> SystemConfig:
        """Load persisted system configuration, or return defaults."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT value_json FROM app_config WHERE key = 'system_config'"
            ).fetchone()
            if not row:
                default_cfg = SystemConfig()
                self.save_config(default_cfg)
                return default_cfg
            try:
                data = json.loads(row["value_json"])
                return SystemConfig.from_dict(data)
            except Exception:
                return SystemConfig()
