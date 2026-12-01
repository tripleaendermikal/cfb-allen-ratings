"""Display helpers for ESPN-style full team names (school + mascot)."""

from __future__ import annotations

# Longest match first (case-sensitive suffix checks on stripped name).
_MULTI_WORD_MASCOTS: tuple[str, ...] = (
    "Fighting Irish",
    "Demon Deacons",
    "Thundering Herd",
    "Nittany Lions",
    "Yellow Jackets",
    "Rainbow Warriors",
    "Scarlet Knights",
    "Golden Gophers",
    "Golden Hurricane",
    "Golden Flashes",
    "Golden Eagles",
    "Golden Bears",
    "Golden Lions",
    "Fighting Illini",
    "Fighting Camels",
    "Fighting Hawks",
    "Ragin' Cajuns",
    "Crimson Tide",
    "Tar Heels",
    "Sun Devils",
    "Blue Devils",
    "Blue Raiders",
    "Blue Hens",
    "Red Raiders",
    "Red Wolves",
    "RedHawks",
    "Horned Frogs",
    "Green Wave",
    "Mean Green",
    "Black Knights",
    "Wolf Pack",
    "Delta Devils",
    "Runnin' Bulldogs",
)


def team_name_school_only(full_name: str) -> str:
    """Drop mascot nickname from ESPN ``team_name``; keep school / location label."""
    name = (full_name or "").strip()
    if not name:
        return name

    for mascot in _MULTI_WORD_MASCOTS:
        if name.endswith(mascot):
            prefix = name[: -len(mascot)].rstrip()
            if prefix:
                return prefix

    parts = name.split()
    if len(parts) <= 1:
        return name

    return " ".join(parts[:-1])