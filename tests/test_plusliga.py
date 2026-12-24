import json

import contract
import fake_plusliga as fake
import pytest
from fpdf import FPDF
from volley_collector import cli, plusliga
from volley_collector.html_tables import PageChanged
from volley_collector.store import Store

ROSTERS = {team: plusliga.parse_roster(html) for team, html in fake.ROSTERS.items()}


def parse(**kwargs):
    return plusliga.parse_match(fake.page(), fake.report(**kwargs), ROSTERS, 1)


class FakeSite:
    """Answers like the site and remembers what was asked."""

    def __init__(self, with_report=True):
        self.seen, self.urls, self.with_report = set(), [], with_report

    def get(self, url):
        self.urls.append(url)
        if "/teams/" in url:
            return fake.ROSTERS[url.split("/id/")[1].split("/")[0]].encode()
        match = int(url.split("/id/")[1].split("/")[0])
        if "/stats/" in url:
            return fake.report()
        return fake.page(match, self.with_report).encode()


def test_reads_match_details():
    d = parse()
    assert (d["season"], d["competition"], d["round"]) == (
        "2026/2027",
        "Test Liga",
        "Zasadnicza - 3",
    )
    assert (d["match_date"], d["start_time"], d["attendance"]) == ("2026-11-08", "17:30", 1234)
    assert (d["venue"], d["city"], d["referees"]) == (
        "Hala Test",
        "Testowo",
        ["Ref One", "Ref Two"],
    )
    assert (d["home_sets"], d["away_sets"], len(d["sets"])) == (3, 0, 3)
    assert d["sets"][0]["duration_min"] == 25
    assert d["mvp_player_id"] == d["teams"][0]["players"][0]["player_id"] == "900"
    assert [t["team_name"] for t in d["teams"]] == ["Alfa & Co", "Beta"]
    assert [t["coach"] for t in d["teams"]] == ["Trener Alfa", "Trener Beta"]


def test_reads_players():
    scorer, libero, bench = parse()["teams"][0]["players"][:3]
    assert scorer["points"] == scorer["aces"] + scorer["kills"] + scorer["blocks"] == 12
    assert (scorer["sets_played"], scorer["sets_started"]) == (3, 2)  # came on in the third set
    assert (libero["player_name"], libero["is_libero"], libero["won_lost"]) == (
        "Lisek Jan",
        True,
        -2,
    )
    assert (libero["sets_played"], libero["sets_started"]) == (3, 0)
    assert libero["reception_perfect_pct"] == 0  # receptions, but none perfect
    assert bench["sets_played"] == 0
    assert bench["reception_positive_pct"] is None  # no receptions at all


def test_reads_team_totals_per_set():
    team = parse()["teams"][0]
    assert (team["points"], team["attack_blocked"], team["kills"]) == (12, 1, 9)
    assert [s["set_number"] for s in team["sets"]] == [1]
    assert (team["sets"][0]["opponent_errors"], team["sets"][0]["serve_total"]) == (6, 10)


def test_player_ids_come_from_the_roster():
    home, away = (t["players"] for t in parse()["teams"])
    assert [p["player_id"] for p in home[:3]] == [
        "900",  # same name in another order
        "901",  # shirt number and part of the name
        "71-lawka-piotr",  # not on the roster
    ]
    assert away[0]["player_id"] == "950"  # accents differ


def test_calendar_lists_only_finished_league_matches():
    def match(i, score, source="g"):
        return (
            f'<section class="filterable-content x" data-game-id="{i}" data-game-source="{source}">'
            f'<span class="game-score win" data-d="···">{score[0]}</span>'
            f'<span class="game-score" data-d="···">{score[1]}</span></section>'
        )

    html = (
        '<a href="/games/tour/52/nocookies/1.html" class="">Sezon 2025/2026</a>'
        '<a href="/games/tour/53/nocookies/1.html" class="active">Sezon 2026/2027</a><main>'
        f"Kolejka: 1{match(5, '31')}{match(6, '23')}{match(8, '30', 'cup')}"
        f"Kolejka: 2{match(7, '30')}{match(9, '··')}"
    )
    assert plusliga.tour_id(html, 2026) == 53
    assert plusliga.match_ids(html) == [5, 6, 7]
    assert plusliga.match_ids(html, [2]) == [7]
    with pytest.raises(PageChanged):
        plusliga.tour_id(html, 1999)


def test_changed_report_fails_loudly():
    with pytest.raises(PageChanged, match="set scores"):
        parse(scores=("25-18", "25-20", "25-23"))
    with pytest.raises(PageChanged, match="expected a number"):
        parse(home_total=fake.HOME_TOTAL.replace("+6", "x"))


def test_a_lost_rotation_number_fails_loudly():
    with pytest.raises(PageChanged, match="15 starters"):
        parse(home=fake.HOME[:-1])


def test_english_report_gives_the_same_match():
    assert parse(english=True) == parse()


def test_report_without_text_is_refused():
    blank = FPDF()
    blank.add_page()
    with pytest.raises(PageChanged, match="picture"):
        plusliga.parse_report(bytes(blank.output()))


def test_collects_and_reparses(tmp_path):
    store, site = Store(tmp_path), FakeSite()
    assert cli.run(plusliga, [1, 2], site, store) == 0
    assert len(site.urls) == 6  # a page and a report per match, each roster once
    saved = sorted(store.landing.rglob("*.json"))
    assert len(saved) == 2
    assert contract.problems(json.loads(saved[0].read_text(encoding="utf-8"))) == []
    assert cli.reparse(store) == 0
    assert len(list(store.landing.rglob("*.json"))) == 2  # nothing changed


def test_match_without_a_report_is_skipped(tmp_path):
    store, site = Store(tmp_path), FakeSite(with_report=False)
    assert cli.run(plusliga, [1], site, store) == 0
    assert len(site.urls) == 1
    assert not store.landing.exists()
