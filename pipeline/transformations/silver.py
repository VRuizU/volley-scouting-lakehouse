"""Silver: corrected match history, then one clean table per entity."""

import transforms as t
from pyspark import pipelines as dp

# Leagues correct statistics after the match. Each correction arrives as a new document,
# and Auto CDC keeps the old version with __START_AT and __END_AT.
dp.create_streaming_table(
    name="match_history",
    comment="All versions of each match (SCD type 2). The current one has __END_AT null.",
)
dp.create_auto_cdc_flow(
    target="match_history",
    source="bronze_match_documents",
    keys=["match_id"],
    sequence_by="fetched_at",
    stored_as_scd_type=2,
    except_column_list=["_rescued_data", "_file", "_ingested_at"],
    track_history_except_column_list=["fetched_at", "source_url", "schema_version"],
)


def _history():
    return spark.read.table("match_history")  # noqa: F821


@dp.materialized_view(comment="One row per match, latest version.")
@dp.expect_all_or_drop(
    {
        "two different teams": "home_team_id <> away_team_id",
        "has a winner": "home_sets <> away_sets",
    }
)
@dp.expect("sets add up", "sets_listed = home_sets + away_sets")
def matches():
    return t.matches(_history())


@dp.materialized_view(comment="Score and duration of each set.")
@dp.expect("set was won by two points", "abs(home_points - away_points) >= 2")
def match_sets():
    return t.match_sets(_history())


@dp.materialized_view(comment="Official team totals per match.")
@dp.expect("points add up", "points = aces + kills + blocks")
def team_match_stats():
    return t.team_match_stats(_history())


@dp.materialized_view(comment="Team totals per set.")
def team_set_stats():
    return t.team_set_stats(_history())


@dp.materialized_view(comment="Player statistics per match.")
@dp.expect_or_drop("has a player id", "player_id IS NOT NULL")
@dp.expect_all(
    {
        "points add up": "points = aces + kills + blocks",
        "attack outcomes fit attempts": "kills + attack_errors + coalesce(attack_blocked, 0)"
        " <= attack_total",
        "serve outcomes fit attempts": "aces + serve_errors <= serve_total",
    }
)
def player_match_stats():
    return t.player_match_stats(_history())


@dp.materialized_view(comment="Columns where player sums differ from the official team totals.")
@dp.expect("players match team totals", "size(differing_columns) = 0")
def team_reconciliation():
    return t.team_reconciliation(
        spark.read.table("player_match_stats"),  # noqa: F821
        spark.read.table("team_match_stats"),  # noqa: F821
    )
