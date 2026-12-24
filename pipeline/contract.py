"""The match document: the one format every league collector must produce.

Databricks only ever reads this format, so a new league needs a new collector and
no pipeline change. Counts are 0 when nothing happened and null when the league does
not publish them. Percentages are null when there were no attempts.
"""

SCHEMA_VERSION = 1

# Counters shared by players, team totals and team set totals.
SKILLS = {
    "serve_total": "INT",
    "serve_errors": "INT",
    "aces": "INT",
    "reception_total": "INT",
    "reception_errors": "INT",
    "reception_positive_pct": "INT",
    "reception_perfect_pct": "INT",
    "attack_total": "INT",
    "attack_errors": "INT",
    "attack_blocked": "INT",
    "kills": "INT",
    "blocks": "INT",
}

MATCH = {
    "schema_version": "INT",
    "match_id": "STRING",
    "league": "STRING",
    "source_match_id": "STRING",
    "source_url": "STRING",
    "fetched_at": "TIMESTAMP",
    "content_hash": "STRING",
    "season": "STRING",
    "competition": "STRING",
    "round": "STRING",
    "match_date": "DATE",
    "start_time": "STRING",
    "venue": "STRING",
    "city": "STRING",
    "attendance": "INT",
    "referees": ["STRING"],
    "mvp_player_id": "STRING",
    "home_sets": "INT",
    "away_sets": "INT",
    "sets": [
        {
            "set_number": "INT",
            "duration_min": "INT",
            "home_points": "INT",
            "away_points": "INT",
        }
    ],
    "teams": [
        {
            "side": "STRING",
            "team_id": "STRING",
            "team_name": "STRING",
            "coach": "STRING",
            "points": "INT",
            "break_points": "INT",
            "won_lost": "INT",
            **SKILLS,
            "players": [
                {
                    "player_id": "STRING",
                    "player_name": "STRING",
                    "shirt_number": "INT",
                    "is_libero": "BOOLEAN",
                    "sets_played": "INT",
                    "sets_started": "INT",
                    "points": "INT",
                    "break_points": "INT",
                    "won_lost": "INT",
                    **SKILLS,
                }
            ],
            "sets": [
                {
                    "set_number": "INT",
                    "opponent_errors": "INT",
                    **SKILLS,
                }
            ],
        }
    ],
}


def to_ddl(node=MATCH, top=True) -> str:
    """Spark DDL for the contract, used as the explicit Auto Loader schema."""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return f"ARRAY<{to_ddl(node[0], top=False)}>"
    if top:
        return ", ".join(f"`{k}` {to_ddl(v, top=False)}" for k, v in node.items())
    return "STRUCT<" + ", ".join(f"`{k}`: {to_ddl(v, top=False)}" for k, v in node.items()) + ">"


def problems(value, node=MATCH, path="match") -> list[str]:
    """Ways a document breaks the contract. An empty list means it is valid."""
    if value is None:
        return []
    if isinstance(node, dict):
        if not isinstance(value, dict):
            return [f"{path}: expected an object"]
        found = [f"{path}.{k}: missing" for k in node if k not in value]
        found += [f"{path}.{k}: not in the contract" for k in value if k not in node]
        for k in node.keys() & value.keys():
            found += problems(value[k], node[k], f"{path}.{k}")
        return found
    if isinstance(node, list):
        if not isinstance(value, list):
            return [f"{path}: expected a list"]
        return [p for i, v in enumerate(value) for p in problems(v, node[0], f"{path}[{i}]")]
    expected = {"INT": int, "BOOLEAN": bool}.get(node, str)
    ok = isinstance(value, expected) and not (expected is int and isinstance(value, bool))
    return [] if ok else [f"{path}: expected {node}, got {value!r}"]
