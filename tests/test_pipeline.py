"""Runs the pipeline's tables and quality rules on a local Spark session.

Auto Loader and Auto CDC only exist on Databricks, so the history table is built here by hand.
"""

import json
import os
import runpy
import sys
import types
from datetime import UTC, datetime
from pathlib import Path

import contract
import pytest
from fake_page import page
from volley_collector import legavolley, store

pytest.importorskip("pyspark", reason="run with: uv run --group spark pytest")
import jdk4py  # noqa: E402
import transforms as t  # noqa: E402
from pyspark.sql import SparkSession  # noqa: E402
from pyspark.sql import functions as F  # noqa: E402

FILES = Path(__file__).parents[1] / "pipeline" / "transformations"


@pytest.fixture(scope="session")
def spark():
    # Always the bundled Java 17: Spark 3.5 fails on the newer versions many computers have
    os.environ["JAVA_HOME"] = str(jdk4py.JAVA_HOME)
    session = (
        SparkSession.builder.master("local[2]")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.sql.session.timeZone", "UTC")
        .getOrCreate()
    )
    yield session
    session.stop()


@pytest.fixture(scope="session")
def history(spark, tmp_path_factory):
    """Three matches between the same teams. Match 1 was corrected, so it has two versions."""
    s = store.Store(tmp_path_factory.mktemp("data"))
    away_win = ("18-25", "20-25", "22-25")
    for match, day, kwargs in [
        (1, 8, {}),
        (1, 9, {"home_kills_fix": True}),
        (2, 15, {"sets": away_win}),
        (3, 22, {}),
    ]:
        d = legavolley.parse_match(page(**kwargs), match)
        d["match_date"] = f"2026-11-{8 + 7 * (match - 1):02d}"
        s.save_document(d, datetime(2026, 11, day, 20, tzinfo=UTC))
    docs = spark.read.schema(contract.to_ddl()).json([str(p) for p in s.landing.rglob("*.json")])
    old = (F.col("match_id").endswith(":1")) & (F.dayofmonth("fetched_at") == 8)
    return docs.withColumns(
        {
            "__START_AT": F.col("fetched_at"),
            "__END_AT": F.when(old, F.lit("2026-11-09 20:00:00").cast("timestamp")),
        }
    ).localCheckpoint()


def test_contract_reads_every_field(spark, history):
    row = history.where("match_id LIKE '%:3'").first().asDict(recursive=True)
    assert row["home_sets"] == 3 and row["teams"][0]["players"][0]["kills"] == 9
    assert str(row["match_date"]) == "2026-11-22" and row["fetched_at"] is not None


def test_only_the_corrected_version_is_used(history):
    rows = (
        t.player_match_stats(history)
        .where("match_id LIKE '%:1' AND player_id = 'ROS-MAR-01'")
        .collect()
    )
    assert [(r.kills, r.blocks) for r in rows] == [(10, 0)]


def test_matches_and_sets(history):
    rows = {r.match_id[-1]: r for r in t.matches(history).collect()}
    assert (rows["1"].winner_team_id, rows["2"].winner_team_id) == ("AAA", "BBB")
    assert t.match_sets(history).count() == 9


def test_reconciliation_finds_differences(history):
    players, teams = t.player_match_stats(history), t.team_match_stats(history)
    assert t.team_reconciliation(players, teams).where("size(differing_columns) > 0").count() == 0
    wrong = players.withColumn(
        "kills", F.when(F.col("team_id") == "BBB", 0).otherwise(F.col("kills"))
    )
    bad = t.team_reconciliation(wrong, teams).where("size(differing_columns) > 0").collect()
    assert {r.team_id for r in bad} == {"BBB"} and bad[0].differing_columns == ["kills"]


def test_player_season_rates(history):
    rows = {r.player_id: r for r in t.player_season_stats(t.player_match_stats(history)).collect()}
    assert "VER-PAO-03" not in rows  # never played
    scorer = rows["ROS-MAR-01"]
    assert (scorer.matches, scorer.kills, scorer.attack_total, scorer.sets_played) == (3, 28, 60, 9)
    assert scorer.kill_rate == pytest.approx(28 / 60, abs=1e-4)
    assert scorer.attack_efficiency == pytest.approx((28 - 6 - 3) / 60, abs=1e-4)
    assert scorer.points_per_set == 4.0
    assert rows["BIA-LUC-99"].kill_rate is None  # no attacks, so no rate
    assert rows["BIA-LUC-99"].reception_positive_rate == pytest.approx(0.67)


def test_form_never_includes_the_match_itself(history):
    rows = (
        t.team_match_summary(t.team_match_stats(history), t.matches(history))
        .where("team_id = 'AAA'")
        .orderBy("match_date")
        .collect()
    )
    assert [r.won for r in rows] == [True, False, True]
    assert [r.matches_before for r in rows] == [0, 1, 2]
    assert [r.win_rate_before for r in rows] == [None, 1.0, 0.5]
    assert [(r.opponent_id, r.sets_won, r.sets_lost) for r in rows][1] == ("BBB", 0, 3)


def test_pipeline_files_define_working_tables_and_rules(spark, history, monkeypatch):
    """Loads silver and gold with a stand-in for the pipelines module, then checks every rule."""
    tables, rules, order = {"match_history": history}, {}, []

    def table(**_):
        def add(f):
            order.append(f)
            return f

        return add

    def expect_all(constraints):
        def add(f):
            rules.setdefault(f.__name__, {}).update(constraints)
            return f

        return add

    def expect(name, rule):
        return expect_all({name: rule})

    flows = []
    dp = types.SimpleNamespace(
        materialized_view=table,
        expect=expect,
        expect_or_drop=expect,
        expect_all=expect_all,
        expect_all_or_drop=expect_all,
        create_streaming_table=lambda **k: None,
        create_auto_cdc_flow=lambda **k: flows.append(k),
    )
    fake_pipelines = types.ModuleType("pyspark.pipelines")
    fake_pipelines.__dict__.update(vars(dp))
    monkeypatch.setitem(sys.modules, "pyspark.pipelines", fake_pipelines)
    monkeypatch.setattr(sys.modules["pyspark"], "pipelines", fake_pipelines, raising=False)

    class Reader:
        read = types.SimpleNamespace(table=lambda name: tables[name])

    for name in ("silver.py", "gold.py"):
        runpy.run_path(str(FILES / name), init_globals={"spark": Reader})
    for f in order:
        tables[f.__name__] = f()

    assert len(order) == 9
    for name, df in tables.items():
        assert df.count() > 0, name
        for rule_name, rule in rules.get(name, {}).items():
            assert df.where(f"NOT coalesce({rule}, false)").count() == 0, f"{name}: {rule_name}"
    flow = flows[0]
    known = set(
        json.loads(history.schema.json())["fields"][i]["name"] for i in range(len(history.columns))
    )
    assert {*flow["keys"], flow["sequence_by"], *flow["track_history_except_column_list"]} <= known


def test_unpublished_counts_are_not_reported_as_differences(spark):
    players = spark.createDataFrame(
        [("m", "a", 5, None), ("m", "b", 5, None)],
        "match_id string, team_id string, points int, x int",
    )
    teams = players.withColumn("points", F.when(F.col("team_id") == "a", 5).otherwise(6))
    for c in t.COUNTERS:
        players = players.withColumn(c, F.lit(None if c == "attack_blocked" else 1).cast("int"))
        teams = teams.withColumn(c, F.lit(1))
    for c in ("league", "season", "team_name"):
        teams = teams.withColumn(c, F.lit("x"))
    teams = teams.withColumn("match_date", F.lit("2026-11-08"))
    missing = teams.where("team_id = 'a'").withColumn("team_id", F.lit("no players"))
    rows = t.team_reconciliation(players, teams.unionByName(missing)).collect()
    found = {r.team_id: r.differing_columns for r in rows}
    assert found["a"] == []
    assert found["b"] == ["points"]
    assert set(found["no players"]) == {"points", *t.COUNTERS}
