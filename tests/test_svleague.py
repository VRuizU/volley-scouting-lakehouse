import json
from datetime import UTC, datetime

import contract
import fake_svleague as fake
import pytest
from volley_collector import cli, svleague
from volley_collector.html_tables import PageChanged
from volley_collector.store import Store

ROSTERS = {team: svleague.parse_roster(html) for team, html in fake.ROSTERS.items()}


def parse(**kwargs):
    return svleague.parse_match(fake.report(**kwargs), ROSTERS, 1)


def test_reads_match_details():
    d = parse()
    assert (d["season"], d["competition"], d["round"]) == (
        "2026/2027",
        "TEST SV.LEAGUE MEN",
        "Regular Season Matchweek 3/GAME1",
    )
    assert (d["match_date"], d["start_time"], d["attendance"]) == ("2026-11-08", "13:05", 1234)
    assert (d["venue"], d["city"], d["referees"]) == (
        "Test & Arena",
        "Testshima",
        ["Ref One", "Ref Two"],
    )
    assert (d["home_sets"], d["away_sets"], len(d["sets"])) == (3, 0, 3)
    assert d["sets"][0] == {
        "set_number": 1,
        "duration_min": 28,
        "home_points": 25,
        "away_points": 18,
    }
    assert [(t["team_id"], t["team_name"], t["coach"]) for t in d["teams"]] == [
        ("alfa", "ALFA", "Coach A"),
        ("beta", "BETA", "Coach B"),
    ]


def test_reads_players():
    scorer, libero, bench = parse()["teams"][0]["players"][:3]
    assert (scorer["player_name"], scorer["player_id"]) == ("Test Taro", "500")
    assert (scorer["points"], scorer["aces"], scorer["kills"], scorer["blocks"]) == (12, 2, 9, 1)
    assert (scorer["sets_played"], scorer["sets_started"]) == (3, 2)
    assert (scorer["serve_total"], scorer["serve_errors"]) == (10, 1)
    assert (libero["is_libero"], libero["sets_started"], libero["player_id"]) == (True, 0, "501")
    assert bench["sets_played"] == 0
    assert bench["reception_positive_pct"] is None  # no receptions at all


def test_positive_receptions_include_the_perfect_ones():
    scorer = parse()["teams"][0]["players"][0]
    assert (scorer["reception_perfect_pct"], scorer["reception_positive_pct"]) == (25, 62)


def test_unpublished_counts_are_null_not_zero():
    home, away = parse()["teams"]
    assert (home["attack_blocked"], away["attack_blocked"]) == (2, 1)  # the opponent's blocks
    for row in (home, home["players"][0]):
        assert row["reception_errors"] is row["break_points"] is row["won_lost"] is None
    assert home["players"][0]["attack_blocked"] is None
    assert home["sets"] == []


def test_unfinished_match_is_skipped():
    assert parse(scores=("25-18", "20-25")) is None


def test_changed_report_fails_loudly():
    with pytest.raises(PageChanged, match="15 starters"):
        parse(home=fake.HOME[:-1])
    with pytest.raises(PageChanged, match="expected a number"):
        parse(home_total=fake.HOME_TOTAL.replace("20 9", "20 x", 1))
    with pytest.raises(PageChanged, match="both teams"):
        parse(home_total=fake.HOME_TOTAL + " 1")


class FakeSite:
    """Answers like the site and remembers what was asked."""

    def __init__(self):
        self.seen, self.urls = set(), []

    def get(self, url):
        self.urls.append(url)
        if "/team/" in url:
            return fake.ROSTERS[url.split("/team/")[1].split("/")[0]].encode()
        if "/form/" in url:
            return fake.report().encode()
        if "&d=&" not in url:
            return fake.day((1, 1, "3-1"), (2, 2, "0-3"), (3, 2, "")).encode()
        options = '<option value="2020:1"><option value="2999:1">'
        return (options + '<b id="div_day_4"></b><b id="div_day_9"></b>').encode()


def test_schedule_lists_only_finished_matches():
    site = FakeSite()
    assert svleague.season_matches(site, 2020, None) == [1, 2]
    assert svleague.season_matches(FakeSite(), 2020, [2]) == [2]
    assert len(site.urls) == 4  # the season, one past month and its two days
    assert svleague.match_ids(fake.day((7, 1, "3-1"))) == [7]  # last on the page, before the footer


def test_unreadable_schedule_entry_fails_loudly():
    with pytest.raises(PageChanged, match="schedule"):
        svleague.match_ids(fake.day((1, 1, "3-1")).replace("<span>25</span>", "", 1))


def test_collects_and_reparses(tmp_path):
    store, site = Store(tmp_path), FakeSite()
    assert cli.run(svleague, [1, 2], site, store) == 0
    assert len(site.urls) == 4  # a report per match, each roster once
    saved = sorted(store.landing.rglob("*.json"))
    assert len(saved) == 2
    assert contract.problems(json.loads(saved[0].read_text(encoding="utf-8"))) == []
    assert cli.reparse(store) == 0
    assert len(list(store.landing.rglob("*.json"))) == 2  # nothing changed


def test_document_is_stable(tmp_path):
    store = Store(tmp_path)
    assert store.save_document(parse(), datetime(2026, 11, 8, tzinfo=UTC))
    assert store.save_document(parse(), datetime(2026, 11, 9, tzinfo=UTC)) is None
