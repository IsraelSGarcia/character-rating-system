"""Collection JSON import and export handling.

Ensures complete schema preservation, round-trip fidelity, support for arbitrary
attributes, safe validation, and proper integration of the 0-10 'Rating' attribute.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple


class CollectionValidationError(Exception):
    """Raised when an imported collection JSON fails schema validation."""

    pass


@dataclass
class ImportedCharacter:
    """Representation of an imported character."""

    id: str
    name: str
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    attributes: Dict[str, Any] = field(default_factory=dict)
    extra_fields: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedCollection:
    """Complete parsed character collection."""

    version: int
    settings: Dict[str, Any]
    group_configs: List[Dict[str, Any]]
    characters: List[ImportedCharacter]
    extra_top_level: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)


class CollectionIO:
    """Handles parsing, validation, and serialization of character collections."""

    STANDARD_TOP_LEVEL_KEYS = {"version", "settings", "groupConfigs", "items"}
    STANDARD_ITEM_KEYS = {"id", "name", "createdAt", "updatedAt", "attributes"}

    @classmethod
    def validate_and_parse(cls, json_content: str | Dict[str, Any]) -> ParsedCollection:
        """Validate and parse a collection JSON string or dict.

        Args:
            json_content: JSON string or parsed dict.

        Returns:
            ParsedCollection dataclass containing all parsed components.

        Raises:
            CollectionValidationError: If JSON is malformed or invalid.
        """
        if isinstance(json_content, str):
            try:
                data = json.loads(json_content)
            except json.JSONDecodeError as exc:
                raise CollectionValidationError(
                    f"Malformed JSON syntax: {exc.msg} at line {exc.lineno}, column {exc.colno}"
                ) from exc
        elif isinstance(json_content, dict):
            data = json_content
        else:
            raise CollectionValidationError(
                f"Expected JSON string or dictionary, got {type(json_content).__name__}"
            )

        if not isinstance(data, dict):
            raise CollectionValidationError(
                "Root JSON structure must be an object."
            )

        warnings: List[str] = []

        # Version handling
        version = data.get("version", 1)
        if not isinstance(version, int):
            warnings.append(
                f"Collection 'version' is not an integer ({version!r}); defaulting to 1."
            )
            version = 1

        # Settings handling
        settings = data.get("settings", {})
        if not isinstance(settings, dict):
            warnings.append(
                "Collection 'settings' is not an object; resetting to empty object."
            )
            settings = {}

        # GroupConfigs handling
        raw_group_configs = data.get("groupConfigs", [])
        if not isinstance(raw_group_configs, list):
            warnings.append(
                "Collection 'groupConfigs' is not a list; resetting to empty list."
            )
            group_configs = []
        else:
            group_configs = []
            for idx, gc in enumerate(raw_group_configs):
                if isinstance(gc, dict) and "name" in gc:
                    group_configs.append(dict(gc))
                else:
                    warnings.append(
                        f"Skipping malformed groupConfig at index {idx}: {gc!r}"
                    )

        # Items array handling
        raw_items = data.get("items")
        if raw_items is None:
            raise CollectionValidationError(
                "Missing required 'items' array in collection JSON."
            )
        if not isinstance(raw_items, list):
            raise CollectionValidationError(
                f"'items' field must be an array, got {type(raw_items).__name__}."
            )

        characters: List[ImportedCharacter] = []
        seen_ids: Set[str] = set()

        for idx, item in enumerate(raw_items):
            if not isinstance(item, dict):
                raise CollectionValidationError(
                    f"Malformed item at index {idx}: expected an object, got {type(item).__name__}."
                )

            char_id = item.get("id")
            if not char_id or not isinstance(char_id, str):
                raise CollectionValidationError(
                    f"Item at index {idx} missing required non-empty string 'id'."
                )

            if char_id in seen_ids:
                warnings.append(
                    f"Duplicate character ID '{char_id}' found at index {idx}. Only the first occurrence will be imported."
                )
                continue
            seen_ids.add(char_id)

            char_name = item.get("name")
            if not char_name or not isinstance(char_name, str):
                warnings.append(
                    f"Item '{char_id}' at index {idx} missing 'name'; using ID as name."
                )
                char_name = char_id

            created_at = item.get("createdAt")
            if created_at is not None and not isinstance(created_at, str):
                created_at = str(created_at)

            updated_at = item.get("updatedAt")
            if updated_at is not None and not isinstance(updated_at, str):
                updated_at = str(updated_at)

            raw_attributes = item.get("attributes", {})
            if not isinstance(raw_attributes, dict):
                warnings.append(
                    f"Item '{char_id}' attributes is not an object; initializing empty attributes."
                )
                attributes = {}
            else:
                attributes = dict(raw_attributes)

            # Preserve any unexpected item-level fields
            extra_item_fields = {
                k: v for k, v in item.items() if k not in cls.STANDARD_ITEM_KEYS
            }

            characters.append(
                ImportedCharacter(
                    id=char_id,
                    name=char_name,
                    created_at=created_at,
                    updated_at=updated_at,
                    attributes=attributes,
                    extra_fields=extra_item_fields,
                )
            )

        # Preserve any unexpected top-level fields
        extra_top_level = {
            k: v
            for k, v in data.items()
            if k not in cls.STANDARD_TOP_LEVEL_KEYS
        }

        return ParsedCollection(
            version=version,
            settings=settings,
            group_configs=group_configs,
            characters=characters,
            extra_top_level=extra_top_level,
            warnings=warnings,
        )

    @classmethod
    def export_collection(
        cls,
        parsed_collection: ParsedCollection,
        ratings: Dict[str, Optional[float]],
        group_config_rating_active: Optional[bool] = None,
        include_rating_group_config: bool = True,
        timestamp_updates: bool = False,
        precision: Optional[int] = None,
    ) -> str:
        """Export collection back into the original schema with the 'Rating' attribute integrated.

        Args:
            parsed_collection: The original or updated collection structure.
            ratings: Mapping of character_id to calculated 0-10 rating (or None if unavailable/provisional).
            group_config_rating_active: Whether 'Rating' in groupConfigs has active: true.
                                        If None, preserves the incoming collection's setting.
            include_rating_group_config: Whether to include 'Rating' in groupConfigs.
            timestamp_updates: Whether to update 'updatedAt' for rated characters.
            precision: Exact decimal places to format ratings with (e.g. 2 -> 6.50, 7.00).

        Returns:
            Formatted JSON string ready for saving or download.
        """
        # 1. Prepare groupConfigs
        updated_group_configs = [dict(gc) for gc in parsed_collection.group_configs]

        if include_rating_group_config:
            # Check if 'Rating' already present
            rating_gc_idx = -1
            for idx, gc in enumerate(updated_group_configs):
                if gc.get("name") == "Rating":
                    rating_gc_idx = idx
                    break

            if rating_gc_idx >= 0:
                if group_config_rating_active is not None:
                    updated_group_configs[rating_gc_idx]["active"] = bool(group_config_rating_active)
            else:
                updated_group_configs.append({
                    "name": "Rating",
                    "active": bool(group_config_rating_active) if group_config_rating_active is not None else False,
                })

        # 2. Prepare items
        now_iso = datetime.now(timezone.utc).isoformat()
        items = []

        for char in parsed_collection.characters:
            item_dict: Dict[str, Any] = {
                "id": char.id,
                "name": char.name,
            }
            if char.created_at is not None:
                item_dict["createdAt"] = char.created_at
            if char.updated_at is not None:
                item_dict["updatedAt"] = char.updated_at

            # Prepare attributes preserving all original fields
            attrs = dict(char.attributes)
            char_rating = ratings.get(char.id)

            if char_rating is not None:
                attrs["Rating"] = char_rating
                if timestamp_updates:
                    item_dict["updatedAt"] = now_iso
            elif "Rating" in attrs and char.id in ratings and ratings[char.id] is None:
                # If rating was previously present but now provisional, remove to avoid misleading precision
                attrs.pop("Rating", None)

            item_dict["attributes"] = attrs

            # Re-attach any custom extra item fields
            for extra_key, extra_val in char.extra_fields.items():
                if extra_key not in item_dict:
                    item_dict[extra_key] = extra_val

            items.append(item_dict)

        # 3. Assemble root JSON preserving original top-level fields
        root: Dict[str, Any] = {
            "version": parsed_collection.version,
            "settings": parsed_collection.settings,
            "groupConfigs": updated_group_configs,
            "items": items,
        }

        # Re-attach top-level extra fields
        for k, v in parsed_collection.extra_top_level.items():
            if k not in root:
                root[k] = v

        out_json = json.dumps(root, indent=2, ensure_ascii=False)
        if precision is not None and precision >= 0:
            pattern = re.compile(r'("Rating":\s*)(\d+(?:\.\d+)?)')
            out_json = pattern.sub(
                lambda m: f"{m.group(1)}{float(m.group(2)):.{precision}f}",
                out_json,
            )
        return out_json
