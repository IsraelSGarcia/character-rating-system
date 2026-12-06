"""Curated sample anime character roster for Attack on Titan, Demon Slayer, and Jujutsu Kaisen.

Provides schema-compliant collection generation with configurable character counts and series balancing.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

# Canonical 30-character anime roster with verified high-resolution portraits
SAMPLE_ANIME_CHARACTERS: List[Dict[str, Any]] = [
    # -------------------------------------------------------------------------
    # Attack on Titan (10 Characters)
    # -------------------------------------------------------------------------
    {
        "id": "char_aot_01_eren",
        "name": "Eren Yeager",
        "createdAt": "2026-01-01T00:00:00.000Z",
        "updatedAt": "2026-01-01T00:00:00.000Z",
        "attributes": {
            "Series": "Attack on Titan",
            "Gender": "Male",
            "Role": "Protagonist",
            "Archetype": "Attack Titan",
        },
    },
    {
        "id": "char_aot_02_mikasa",
        "name": "Mikasa Ackerman",
        "createdAt": "2026-01-01T00:01:00.000Z",
        "updatedAt": "2026-01-01T00:01:00.000Z",
        "attributes": {
            "Series": "Attack on Titan",
            "Gender": "Female",
            "Role": "Deuteragonist",
            "Archetype": "Elite Scout",
        },
    },
    {
        "id": "char_aot_03_levi",
        "name": "Levi Ackerman",
        "createdAt": "2026-01-01T00:02:00.000Z",
        "updatedAt": "2026-01-01T00:02:00.000Z",
        "attributes": {
            "Series": "Attack on Titan",
            "Gender": "Male",
            "Role": "Captain",
            "Archetype": "Humanity's Strongest Soldier",
        },
    },
    {
        "id": "char_aot_04_armin",
        "name": "Armin Arlert",
        "createdAt": "2026-01-01T00:03:00.000Z",
        "updatedAt": "2026-01-01T00:03:00.000Z",
        "attributes": {
            "Series": "Attack on Titan",
            "Gender": "Male",
            "Role": "Strategist",
            "Archetype": "Colossal Titan",
        },
    },
    {
        "id": "char_aot_05_erwin",
        "name": "Erwin Smith",
        "createdAt": "2026-01-01T00:04:00.000Z",
        "updatedAt": "2026-01-01T00:04:00.000Z",
        "attributes": {
            "Series": "Attack on Titan",
            "Gender": "Male",
            "Role": "Commander",
            "Archetype": "Visionary Leader",
        },
    },
    {
        "id": "char_aot_06_reiner",
        "name": "Reiner Braun",
        "createdAt": "2026-01-01T00:05:00.000Z",
        "updatedAt": "2026-01-01T00:05:00.000Z",
        "attributes": {
            "Series": "Attack on Titan",
            "Gender": "Male",
            "Role": "Warrior",
            "Archetype": "Armored Titan",
        },
    },
    {
        "id": "char_aot_07_hange",
        "name": "Hange Zoe",
        "createdAt": "2026-01-01T00:06:00.000Z",
        "updatedAt": "2026-01-01T00:06:00.000Z",
        "attributes": {
            "Series": "Attack on Titan",
            "Gender": "Female",
            "Role": "Commander",
            "Archetype": "Titan Researcher",
        },
    },
    {
        "id": "char_aot_08_sasha",
        "name": "Sasha Braus",
        "createdAt": "2026-01-01T00:07:00.000Z",
        "updatedAt": "2026-01-01T00:07:00.000Z",
        "attributes": {
            "Series": "Attack on Titan",
            "Gender": "Female",
            "Role": "Scout",
            "Archetype": "Sharpshooter",
        },
    },
    {
        "id": "char_aot_09_historia",
        "name": "Historia Reiss",
        "createdAt": "2026-01-01T00:08:00.000Z",
        "updatedAt": "2026-01-01T00:08:00.000Z",
        "attributes": {
            "Series": "Attack on Titan",
            "Gender": "Female",
            "Role": "Queen",
            "Archetype": "Royal Bloodline",
        },
    },
    {
        "id": "char_aot_10_jean",
        "name": "Jean Kirstein",
        "createdAt": "2026-01-01T00:09:00.000Z",
        "updatedAt": "2026-01-01T00:09:00.000Z",
        "attributes": {
            "Series": "Attack on Titan",
            "Gender": "Male",
            "Role": "Scout Officer",
            "Archetype": "Field Tactician",
        },
    },

    # -------------------------------------------------------------------------
    # Demon Slayer: Kimetsu no Yaiba (10 Characters)
    # -------------------------------------------------------------------------
    {
        "id": "char_ds_01_tanjiro",
        "name": "Tanjiro Kamado",
        "createdAt": "2026-01-01T00:10:00.000Z",
        "updatedAt": "2026-01-01T00:10:00.000Z",
        "attributes": {
            "Series": "Demon Slayer",
            "Gender": "Male",
            "Role": "Protagonist",
            "Archetype": "Sun Breathing Swordsman",
        },
    },
    {
        "id": "char_ds_02_nezuko",
        "name": "Nezuko Kamado",
        "createdAt": "2026-01-01T00:11:00.000Z",
        "updatedAt": "2026-01-01T00:11:00.000Z",
        "attributes": {
            "Series": "Demon Slayer",
            "Gender": "Female",
            "Role": "Deuteragonist",
            "Archetype": "Awakened Demon",
        },
    },
    {
        "id": "char_ds_03_zenitsu",
        "name": "Zenitsu Agatsuma",
        "createdAt": "2026-01-01T00:12:00.000Z",
        "updatedAt": "2026-01-01T00:12:00.000Z",
        "attributes": {
            "Series": "Demon Slayer",
            "Gender": "Male",
            "Role": "Demon Slayer",
            "Archetype": "Thunder Breathing Swordsman",
        },
    },
    {
        "id": "char_ds_04_inosuke",
        "name": "Inosuke Hashibira",
        "createdAt": "2026-01-01T00:13:00.000Z",
        "updatedAt": "2026-01-01T00:13:00.000Z",
        "attributes": {
            "Series": "Demon Slayer",
            "Gender": "Male",
            "Role": "Demon Slayer",
            "Archetype": "Beast Breathing Warrior",
        },
    },
    {
        "id": "char_ds_05_giyu",
        "name": "Giyu Tomioka",
        "createdAt": "2026-01-01T00:14:00.000Z",
        "updatedAt": "2026-01-01T00:14:00.000Z",
        "attributes": {
            "Series": "Demon Slayer",
            "Gender": "Male",
            "Role": "Water Hashira",
            "Archetype": "Stoic Master",
        },
    },
    {
        "id": "char_ds_06_shinobu",
        "name": "Shinobu Kocho",
        "createdAt": "2026-01-01T00:15:00.000Z",
        "updatedAt": "2026-01-01T00:15:00.000Z",
        "attributes": {
            "Series": "Demon Slayer",
            "Gender": "Female",
            "Role": "Insect Hashira",
            "Archetype": "Poison Specialist",
        },
    },
    {
        "id": "char_ds_07_rengoku",
        "name": "Kyojuro Rengoku",
        "createdAt": "2026-01-01T00:16:00.000Z",
        "updatedAt": "2026-01-01T00:16:00.000Z",
        "attributes": {
            "Series": "Demon Slayer",
            "Gender": "Male",
            "Role": "Flame Hashira",
            "Archetype": "Noble Guardian",
        },
    },
    {
        "id": "char_ds_08_tengen",
        "name": "Tengen Uzui",
        "createdAt": "2026-01-01T00:17:00.000Z",
        "updatedAt": "2026-01-01T00:17:00.000Z",
        "attributes": {
            "Series": "Demon Slayer",
            "Gender": "Male",
            "Role": "Sound Hashira",
            "Archetype": "Flamboyant Shinobi",
        },
    },
    {
        "id": "char_ds_09_muichiro",
        "name": "Muichiro Tokito",
        "createdAt": "2026-01-01T00:18:00.000Z",
        "updatedAt": "2026-01-01T00:18:00.000Z",
        "attributes": {
            "Series": "Demon Slayer",
            "Gender": "Male",
            "Role": "Mist Hashira",
            "Archetype": "Sword Prodigy",
        },
    },
    {
        "id": "char_ds_10_mitsuri",
        "name": "Mitsuri Kanroji",
        "createdAt": "2026-01-01T00:19:00.000Z",
        "updatedAt": "2026-01-01T00:19:00.000Z",
        "attributes": {
            "Series": "Demon Slayer",
            "Gender": "Female",
            "Role": "Love Hashira",
            "Archetype": "Martial Acrobat",
        },
    },

    # -------------------------------------------------------------------------
    # Jujutsu Kaisen (10 Characters)
    # -------------------------------------------------------------------------
    {
        "id": "char_jjk_01_gojo",
        "name": "Satoru Gojo",
        "createdAt": "2026-01-01T00:20:00.000Z",
        "updatedAt": "2026-01-01T00:20:00.000Z",
        "attributes": {
            "Series": "Jujutsu Kaisen",
            "Gender": "Male",
            "Role": "Special Grade Sorcerer",
            "Archetype": "The Strongest",
        },
    },
    {
        "id": "char_jjk_02_yuji",
        "name": "Yuji Itadori",
        "createdAt": "2026-01-01T00:21:00.000Z",
        "updatedAt": "2026-01-01T00:21:00.000Z",
        "attributes": {
            "Series": "Jujutsu Kaisen",
            "Gender": "Male",
            "Role": "Protagonist",
            "Archetype": "Cursed Vessel",
        },
    },
    {
        "id": "char_jjk_03_megumi",
        "name": "Megumi Fushiguro",
        "createdAt": "2026-01-01T00:22:00.000Z",
        "updatedAt": "2026-01-01T00:22:00.000Z",
        "attributes": {
            "Series": "Jujutsu Kaisen",
            "Gender": "Male",
            "Role": "Sorcerer",
            "Archetype": "Ten Shadows Technique",
        },
    },
    {
        "id": "char_jjk_04_nobara",
        "name": "Nobara Kugisaki",
        "createdAt": "2026-01-01T00:23:00.000Z",
        "updatedAt": "2026-01-01T00:23:00.000Z",
        "attributes": {
            "Series": "Jujutsu Kaisen",
            "Gender": "Female",
            "Role": "Sorcerer",
            "Archetype": "Straw Doll Technique",
        },
    },
    {
        "id": "char_jjk_05_sukuna",
        "name": "Ryomen Sukuna",
        "createdAt": "2026-01-01T00:24:00.000Z",
        "updatedAt": "2026-01-01T00:24:00.000Z",
        "attributes": {
            "Series": "Jujutsu Kaisen",
            "Gender": "Male",
            "Role": "King of Curses",
            "Archetype": "Cursed Spirit Sovereign",
        },
    },
    {
        "id": "char_jjk_06_nanami",
        "name": "Kento Nanami",
        "createdAt": "2026-01-01T00:25:00.000Z",
        "updatedAt": "2026-01-01T00:25:00.000Z",
        "attributes": {
            "Series": "Jujutsu Kaisen",
            "Gender": "Male",
            "Role": "Grade 1 Sorcerer",
            "Archetype": "Ratio Technique",
        },
    },
    {
        "id": "char_jjk_07_maki",
        "name": "Maki Zenin",
        "createdAt": "2026-01-01T00:26:00.000Z",
        "updatedAt": "2026-01-01T00:26:00.000Z",
        "attributes": {
            "Series": "Jujutsu Kaisen",
            "Gender": "Female",
            "Role": "Sorcerer",
            "Archetype": "Heavenly Restriction",
        },
    },
    {
        "id": "char_jjk_08_inumaki",
        "name": "Toge Inumaki",
        "createdAt": "2026-01-01T00:27:00.000Z",
        "updatedAt": "2026-01-01T00:27:00.000Z",
        "attributes": {
            "Series": "Jujutsu Kaisen",
            "Gender": "Male",
            "Role": "Semi-Grade 1 Sorcerer",
            "Archetype": "Cursed Speech",
        },
    },
    {
        "id": "char_jjk_09_geto",
        "name": "Suguru Geto",
        "createdAt": "2026-01-01T00:28:00.000Z",
        "updatedAt": "2026-01-01T00:28:00.000Z",
        "attributes": {
            "Series": "Jujutsu Kaisen",
            "Gender": "Male",
            "Role": "Special Grade Curse User",
            "Archetype": "Curse Manipulation",
        },
    },
    {
        "id": "char_jjk_10_yuta",
        "name": "Yuta Okkotsu",
        "createdAt": "2026-01-01T00:29:00.000Z",
        "updatedAt": "2026-01-01T00:29:00.000Z",
        "attributes": {
            "Series": "Jujutsu Kaisen",
            "Gender": "Male",
            "Role": "Special Grade Sorcerer",
            "Archetype": "Boundless Cursed Energy",
        },
    },
]


def get_available_series() -> List[str]:
    """Return ordered list of supported example anime series."""
    return ["Attack on Titan", "Demon Slayer", "Jujutsu Kaisen"]


def select_sample_characters(
    count: Optional[int] = None,
    series_filter: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Select a balanced subset of characters across specified series.

    Args:
        count: Desired number of characters (defaults to all matching characters).
        series_filter: List of series to include (defaults to all three series).

    Returns:
        List of character dictionaries selected evenly across active series.
    """
    valid_series = set(series_filter or get_available_series())

    # Group characters by series preserving internal prominence order
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for char in SAMPLE_ANIME_CHARACTERS:
        s = char.get("attributes", {}).get("Series")
        if s in valid_series:
            grouped.setdefault(s, []).append(char)

    if not grouped:
        return []

    target_count = count if count is not None and count > 0 else len(SAMPLE_ANIME_CHARACTERS)

    # Interleave characters round-robin across selected series for balanced representation
    selected: List[Dict[str, Any]] = []
    series_keys = [s for s in get_available_series() if s in grouped]

    max_depth = max(len(chars) for chars in grouped.values())
    for depth in range(max_depth):
        for s in series_keys:
            if len(selected) >= target_count:
                break
            if depth < len(grouped[s]):
                selected.append(grouped[s][depth])
        if len(selected) >= target_count:
            break

    return selected


def get_sample_collection(
    count: Optional[int] = None,
    series_filter: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Generate a valid collection schema payload with the requested character selection."""
    items = select_sample_characters(count=count, series_filter=series_filter)

    return {
        "version": 2,
        "settings": {
            "sortLeavesBy": "Creation Date",
            "isReverse": False,
        },
        "groupConfigs": [
            {
                "name": "Series",
                "active": True,
            },
            {
                "name": "Gender",
                "active": False,
            },
            {
                "name": "Role",
                "active": False,
            },
        ],
        "items": items,
    }
