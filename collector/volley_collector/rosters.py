"""Finds a player's id by name, for match reports that only print names."""

import re
import unicodedata


def _name_key(name: str) -> frozenset[str]:
    """Name parts without order, case or accents: sites differ in which name comes first."""
    plain = unicodedata.normalize("NFKD", name.lower().replace("ł", "l").replace("ø", "o"))
    return frozenset(re.findall(r"\w+", "".join(c for c in plain if not unicodedata.combining(c))))


def player_id(name: str, number: int, team_id: str, roster: list[dict]) -> str:
    key = _name_key(name)
    for p in roster:
        if _name_key(p["name"]) == key:
            return p["id"]
    for p in roster:  # nicknames, extra middle names and names cut short in the report
        if p["number"] == number and _name_key(p["name"]) & key:
            return p["id"]
    return f"{team_id}-" + "-".join(sorted(key))  # not on the roster, but stable across matches
