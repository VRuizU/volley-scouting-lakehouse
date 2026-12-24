"""Gold: scouting tables for the dashboard, the Genie Agent and the win probability model."""

import transforms as t
from pyspark import pipelines as dp


@dp.materialized_view(comment="Season totals and rates per player and team.")
def player_season_stats():
    return t.player_season_stats(spark.read.table("player_match_stats"))  # noqa: F821


@dp.materialized_view(comment="Season totals and rates per team.")
def team_season_stats():
    return t.team_season_stats(spark.read.table("team_match_stats"))  # noqa: F821


@dp.materialized_view(comment="Team results per match, with form before each match.")
def team_match_summary():
    return t.team_match_summary(
        spark.read.table("team_match_stats"),  # noqa: F821
        spark.read.table("matches"),  # noqa: F821
    )
