"""Silver and gold logic as plain DataFrame functions, so it can be tested without Databricks."""

from contract import SKILLS
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

COUNTERS = [c for c in SKILLS if not c.endswith("_pct")]
KEYS = ["match_id", "league", "season", "match_date"]


def current(history: DataFrame) -> DataFrame:
    """The latest version of each match from the SCD type 2 history."""
    return history.where("__END_AT IS NULL")


def matches(history: DataFrame) -> DataFrame:
    team = lambda i, f: F.element_at("teams", i).getField(f)  # noqa: E731
    return current(history).select(
        *KEYS,
        "competition",
        "round",
        "start_time",
        "venue",
        "city",
        "attendance",
        team(1, "team_id").alias("home_team_id"),
        team(1, "team_name").alias("home_team"),
        team(2, "team_id").alias("away_team_id"),
        team(2, "team_name").alias("away_team"),
        "home_sets",
        "away_sets",
        F.when(F.col("home_sets") > F.col("away_sets"), team(1, "team_id"))
        .otherwise(team(2, "team_id"))
        .alias("winner_team_id"),
        "mvp_player_id",
        F.size("sets").alias("sets_listed"),
        "source_url",
        "fetched_at",
    )


def match_sets(history: DataFrame) -> DataFrame:
    return current(history).select(*KEYS, F.explode("sets").alias("s")).select(*KEYS, "s.*")


def _teams(history: DataFrame) -> DataFrame:
    return current(history).select(*KEYS, F.explode("teams").alias("t"))


def team_match_stats(history: DataFrame) -> DataFrame:
    """Official team totals, one row per team and match."""
    return _teams(history).select(*KEYS, "t.*").drop("players", "sets")


def team_set_stats(history: DataFrame) -> DataFrame:
    return (
        _teams(history)
        .select(*KEYS, "t.side", "t.team_id", "t.team_name", F.explode("t.sets").alias("s"))
        .select(*KEYS, "side", "team_id", "team_name", "s.*")
    )


def player_match_stats(history: DataFrame) -> DataFrame:
    return (
        _teams(history)
        .select(*KEYS, "t.side", "t.team_id", "t.team_name", F.explode("t.players").alias("p"))
        .select(*KEYS, "side", "team_id", "team_name", "p.*")
    )


def team_reconciliation(players: DataFrame, teams: DataFrame) -> DataFrame:
    """Player sums next to the official team totals, to catch parsing and source errors.

    A count that the league does not publish per player is not compared.
    """
    checked = ["points", *COUNTERS]
    sums = players.groupBy("match_id", "team_id").agg(
        *[F.sum(c).alias(f"players_{c}") for c in checked]
    )
    joined = teams.join(sums, ["match_id", "team_id"], "left")
    has_players = F.col("players_points").isNotNull()
    published = {c: ~has_players | F.col(f"players_{c}").isNotNull() for c in checked}
    differs = [
        F.when(published[c] & ~F.col(c).eqNullSafe(F.col(f"players_{c}")), F.lit(c))
        for c in checked
    ]
    return joined.select(
        *KEYS,
        "team_id",
        "team_name",
        F.array_compact(F.array(*differs)).alias("differing_columns"),
    )


def _rate(numerator, denominator: str):
    """A share between 0 and 1, or null when there were no attempts."""
    top = F.col(numerator) if isinstance(numerator, str) else numerator
    return F.round(F.try_divide(top, F.col(denominator)), 4)


def _attempts_weighted(pct: str) -> F.Column:
    """The source only gives a rounded percentage, so this recovers the count approximately."""
    return F.sum(F.coalesce(F.col(pct) * F.col("reception_total") / 100, F.lit(0)))


RATES = {
    "kill_rate": lambda: _rate("kills", "attack_total"),
    "attack_efficiency": lambda: _rate(
        F.col("kills") - F.col("attack_errors") - F.col("attack_blocked"), "attack_total"
    ),
    "ace_rate": lambda: _rate("aces", "serve_total"),
    "serve_error_rate": lambda: _rate("serve_errors", "serve_total"),
    "reception_error_rate": lambda: _rate("reception_errors", "reception_total"),
}


def _season_totals(stats: DataFrame, by: list[str], extra: list) -> DataFrame:
    totals = stats.groupBy(*by).agg(
        F.countDistinct("match_id").alias("matches"),
        *extra,
        *[F.sum(c).alias(c) for c in ["points", "break_points", *COUNTERS]],
        _attempts_weighted("reception_positive_pct").alias("_positive"),
        _attempts_weighted("reception_perfect_pct").alias("_perfect"),
    )
    return (
        totals.withColumns({name: rate() for name, rate in RATES.items()})
        .withColumn("reception_positive_rate", _rate("_positive", "reception_total"))
        .withColumn("reception_perfect_rate", _rate("_perfect", "reception_total"))
        .drop("_positive", "_perfect")
    )


def player_season_stats(players: DataFrame) -> DataFrame:
    """One row per player, team and season. Players who never entered a set are left out."""
    played = players.where("sets_played > 0")
    by = ["league", "season", "team_id", "player_id"]
    return _season_totals(
        played,
        by,
        [
            F.max_by("player_name", "match_date").alias("player_name"),
            F.max_by("team_name", "match_date").alias("team_name"),
            F.bool_or("is_libero").alias("is_libero"),
            F.sum("sets_played").alias("sets_played"),
        ],
    ).withColumn("points_per_set", _rate("points", "sets_played"))


def team_season_stats(teams: DataFrame) -> DataFrame:
    return _season_totals(
        teams,
        ["league", "season", "team_id"],
        [F.max_by("team_name", "match_date").alias("team_name")],
    )


def team_match_summary(teams: DataFrame, matches_: DataFrame) -> DataFrame:
    """Each team's match with the result, the opponent and form before the match.

    The *_before columns never include the match itself, so they are safe as
    inputs for a win probability model.
    """
    info = matches_.select(
        "match_id",
        "competition",
        "round",
        "home_team_id",
        "home_team",
        "away_team",
        "away_team_id",
        "home_sets",
        "away_sets",
        "winner_team_id",
    )
    home = F.col("side") == "home"
    rows = (
        teams.join(info, "match_id")
        .withColumns({name: rate() for name, rate in RATES.items()})
        .select(
            *KEYS,
            "competition",
            "round",
            "side",
            "team_id",
            "team_name",
            F.when(home, F.col("away_team_id"))
            .otherwise(F.col("home_team_id"))
            .alias("opponent_id"),
            F.when(home, F.col("away_team")).otherwise(F.col("home_team")).alias("opponent"),
            F.when(home, F.col("home_sets")).otherwise(F.col("away_sets")).alias("sets_won"),
            F.when(home, F.col("away_sets")).otherwise(F.col("home_sets")).alias("sets_lost"),
            (F.col("team_id") == F.col("winner_team_id")).alias("won"),
            "points",
            "break_points",
            *COUNTERS,
            "reception_positive_pct",
            "reception_perfect_pct",
            *RATES,
        )
    )
    order = Window.partitionBy("league", "season", "team_id").orderBy("match_date", "match_id")
    before = order.rowsBetween(Window.unboundedPreceding, -1)
    last5 = order.rowsBetween(-5, -1)
    return rows.withColumns(
        {
            "matches_before": F.count("match_id").over(before),
            "win_rate_before": F.round(F.avg(F.col("won").cast("int")).over(before), 4),
            "last5_win_rate_before": F.round(F.avg(F.col("won").cast("int")).over(last5), 4),
            "last5_attack_efficiency_before": F.round(F.avg("attack_efficiency").over(last5), 4),
        }
    )
