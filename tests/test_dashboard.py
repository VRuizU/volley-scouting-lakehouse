"""Checks the dashboard file for mistakes that Databricks only shows as broken widgets."""

import json
import re
from pathlib import Path

DASHBOARD = json.loads(
    (Path(__file__).parents[1] / "dashboards" / "volley_scouting.lvdash.json").read_text("utf-8")
)
WIDGETS = [w for page in DASHBOARD["pages"] for w in page["layout"]]


def _field_names(node):
    if isinstance(node, dict):
        if "fieldName" in node:
            yield node["fieldName"]
        for value in node.values():
            yield from _field_names(value)
    elif isinstance(node, list):
        for value in node:
            yield from _field_names(value)


def test_every_chart_field_is_queried():
    for item in WIDGETS:
        widget = item["widget"]
        if "spec" not in widget or widget["spec"]["widgetType"] == "range-slider":
            continue
        queried = {f["name"] for q in widget["queries"] for f in q["query"]["fields"]}
        assert set(_field_names(widget["spec"]["encodings"])) == queried, widget["name"]


def test_widgets_use_existing_datasets_and_columns():
    sql = {d["name"]: "".join(d["queryLines"]) for d in DASHBOARD["datasets"]}
    for item in WIDGETS:
        for query in item["widget"].get("queries", []):
            text = sql[query["query"]["datasetName"]]
            for field in query["query"]["fields"]:
                column = re.search(r"`(\w+)`", field["expression"])[1]
                assert re.search(rf"\b{column}\b", text), (item["widget"]["name"], column)


def test_queries_do_not_name_a_catalog_or_schema():
    for dataset in DASHBOARD["datasets"]:
        assert not re.search(r"\b(FROM|JOIN)\s+\w+\.\w+", "".join(dataset["queryLines"]))


def test_layout_has_no_gaps_or_overlaps():
    for page in DASHBOARD["pages"]:
        cells = [
            (x, y)
            for p in (item["position"] for item in page["layout"])
            for x in range(p["x"], p["x"] + p["width"])
            for y in range(p["y"], p["y"] + p["height"])
        ]
        assert len(cells) == len(set(cells)) == 12 * (max(y for _, y in cells) + 1), page["name"]


def test_league_filter_covers_every_dataset():
    pages = [p for p in DASHBOARD["pages"] if p["pageType"] == "PAGE_TYPE_GLOBAL_FILTERS"]
    queries = pages[0]["layout"][0]["widget"]["queries"]
    assert {q["query"]["datasetName"] for q in queries} == {
        d["name"] for d in DASHBOARD["datasets"]
    }


def test_rankings_and_seasons_are_per_league():
    for dataset in DASHBOARD["datasets"]:
        sql = "".join(dataset["queryLines"])
        assert "OVER (ORDER BY" not in sql, dataset["name"]
        assert "max(season)" not in sql.replace("SELECT league, max(season)", ""), dataset["name"]
