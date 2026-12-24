import json
import urllib.error
from datetime import UTC, datetime
from pathlib import Path

import contract
import pytest
from fake_page import page
from volley_collector import cli, legavolley, store

T1 = datetime(2026, 11, 8, 20, tzinfo=UTC)
T2 = datetime(2026, 11, 9, 20, tzinfo=UTC)


def test_reads_match_details():
    d = legavolley.parse_match(page(), 1)
    assert (d["season"], d["competition"], d["round"]) == (
        "2026/2027",
        "Test League",
        "1ª Giornata Andata",
    )
    assert (d["match_date"], d["start_time"], d["attendance"]) == ("2026-11-08", "16:00", 1234)
    assert (d["venue"], d["city"], d["referees"]) == (
        "Test Arena",
        "Testville",
        ["Ref One", "Ref Two"],
    )
    assert (d["home_sets"], d["away_sets"], len(d["sets"])) == (3, 0, 3)
    assert d["mvp_player_id"] == "ROS-MAR-01"
    assert [t["team_id"] for t in d["teams"]] == ["AAA", "BBB"]
    assert [t["coach"] for t in d["teams"]] == ["Coach A", "Coach B"]


def test_reads_players():
    scorer, libero, bench = legavolley.parse_match(page(), 1)["teams"][0]["players"]
    assert scorer["points"] == scorer["aces"] + scorer["kills"] + scorer["blocks"] == 12
    assert (scorer["won_lost"], scorer["sets_started"]) == (8, 3)
    assert (libero["player_name"], libero["is_libero"]) == ("Bianchi Luca", True)
    assert (libero["sets_played"], libero["sets_started"]) == (3, 0)
    assert libero["reception_perfect_pct"] == 0  # receptions, but none perfect
    assert scorer["is_libero"] is False
    assert bench["sets_played"] == 0
    assert bench["reception_positive_pct"] is None  # no receptions at all


def test_match_without_statistics_is_skipped():
    assert legavolley.parse_match("<html><body>nothing yet</body></html>", 1) is None


def test_changed_layout_fails_loudly():
    broken = page().replace(
        '<td colspan="8">Totali squadra</td>', '<td colspan="8">Totali squadra</td><td>1</td>'
    )
    with pytest.raises(legavolley.PageChanged):
        legavolley.parse_match(broken, 1)


def test_calendar_lists_rounds_and_only_matches_with_details():
    html = (
        '<button data-round="10"></button><button data-round="11"></button>'
        '<a href="https://x.test/dettaglio-partita/?lang=en&#038;gara=5">a</a>'
        '<a href="https://x.test/dettaglio-partita/?lang=en&#038;gara=5">b</a>'
        '<a href="https://x.test/photogallery/?gara=6">c</a>'
    )
    assert legavolley.round_ids(html) == [10, 11]
    assert legavolley.match_ids(html) == [5]


def test_saved_document_follows_the_contract(tmp_path):
    path = store.Store(tmp_path).save_document(legavolley.parse_match(page(), 1), T1)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert contract.problems(saved) == []
    assert saved["schema_version"] == contract.SCHEMA_VERSION


def test_contract_reports_problems():
    d = legavolley.parse_match(page(), 1)
    d["home_sets"] = "3"
    del d["city"]
    found = "\n".join(contract.problems(d))
    assert "match.home_sets: expected INT" in found and "match.city: missing" in found


def test_only_changes_are_saved_even_when_a_correction_is_reverted(tmp_path):
    s = store.Store(tmp_path)
    old, new = (legavolley.parse_match(page(fix), 1) for fix in (False, True))
    assert s.save_document(old, T1)
    assert s.save_document(old, T2) is None
    assert s.save_document(new, T2)
    assert s.save_document(old, datetime(2026, 11, 10, tzinfo=UTC))
    assert len(list(s.landing.rglob("*.json"))) == 3


def test_reparse_rebuilds_from_raw_pages(tmp_path):
    s = store.Store(tmp_path)
    s.save_raw(legavolley.LEAGUE, 1, page().encode("cp1252"), T1)
    assert cli.reparse(s) == 0
    assert cli.reparse(s) == 0
    assert len(list(s.landing.rglob("*.json"))) == 1


@pytest.mark.parametrize("code", [403, 429])
def test_stops_when_the_site_refuses(monkeypatch, tmp_path, code):
    calls = []

    def refuse(request, timeout):
        calls.append(request.full_url)
        raise urllib.error.HTTPError(request.full_url, code, "no", {}, None)

    monkeypatch.setattr(cli.urllib.request, "urlopen", refuse)
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    assert cli.main(["--data", str(tmp_path), "match", "1", "2", "3"]) == 2
    assert len(calls) == 1


def test_waits_between_requests(monkeypatch):
    waits, now = [], [100.0]

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"ok"

    monkeypatch.setattr(cli.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(cli.time, "sleep", waits.append)
    monkeypatch.setattr(cli.urllib.request, "urlopen", lambda r, timeout: Response())
    f = cli.Fetcher(delay=0)  # below the minimum on purpose
    f.get("https://x.test/1")
    f.get("https://x.test/2")
    assert waits == [cli.MIN_DELAY]


def test_no_league_data_is_committed():
    root = Path(__file__).parents[1]
    assert "data/" in (root / ".gitignore").read_text().splitlines()
