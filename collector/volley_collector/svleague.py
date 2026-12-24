"""SV.League men (Japan): the printable match report, with player ids from the team pages.

The league does not publish reception errors, break points, team statistics per set, or which
player was blocked, so those are null or empty. The "Fail" receptions on the site are not errors:
they are all receptions that were neither perfect nor positive.
"""

import re
from datetime import UTC, date, datetime
from html import unescape

from .html_tables import Cell, PageChanged, read_tables
from .rosters import player_id

LEAGUE = "jpn_svleague"
SITE = "https://www.svleague.jp/en"

PLAYER_CELLS = 29
TOTAL_CELLS = 27  # the first cell covers number, libero mark and name


def schedule_url(season: int, year="", month="", day="") -> str:
    return f"{SITE}/match/sv/men/?s={season}&y={year}&m={month}&d={day}&t="


def report_url(match: int) -> str:
    return f"{SITE}/match/form/?id={match}&sheet=b"


def roster_url(team: str) -> str:
    return f"{SITE}/team/{team}/player/"


# Schedule


def months(schedule_html: str) -> list[tuple[int, int]]:
    found = re.findall(r'<option value="(\d{4}):(\d{1,2})"', schedule_html)
    if not found:
        raise PageChanged("no months found in the schedule")
    return [(int(y), int(m)) for y, m in found]


def match_days(month_html: str) -> list[int]:
    return sorted({int(d) for d in re.findall(r'id="div_day_(\d+)"', month_html)})


def match_ids(day_html: str, rounds: list[int] | None = None) -> list[int]:
    """Matches with a winner, optionally only from some match weeks."""
    found = []
    for entry in day_html.split("<dt>")[1:]:
        part = entry.split("</dd>")[0]  # the last entry is followed by the rest of the page
        week = re.search(r"Matchweek\s*(\d+)", part)
        match = re.search(r"/match/detail/(\d+)/", part)
        # Six numbers per team: the points of up to five sets, then the sets won
        numbers = re.findall(r"<span>(\d*)</span>", part)
        if not match or len(numbers) != 12:
            raise PageChanged("a match in the schedule could not be read")
        won = "3" in numbers[5::6]
        if won and (not rounds or (week and int(week.group(1)) in rounds)):
            found.append(int(match.group(1)))
    return found


# Match


def _count(cell: Cell) -> int:
    if not re.fullmatch(r"\d+", cell.text):
        raise PageChanged(f"expected a number, got {cell.text!r}")
    return int(cell.text)


def _share(count: int, attempts: int) -> int | None:
    return round(100 * count / attempts) if attempts else None


def _stats(c: list[Cell]) -> dict:
    """The 20 cells after the set marks: attack 5, back attack 4, block 2, serve 5, reception 4."""
    kills, blocks, aces = _count(c[1]), _count(c[9]), _count(c[12])
    receptions, perfect, positive = _count(c[16]), _count(c[17]), _count(c[18])
    return {
        "points": kills + blocks + aces,
        "break_points": None,
        "won_lost": None,
        "serve_total": _count(c[11]),
        "serve_errors": _count(c[13]),
        "aces": aces,
        "reception_total": receptions,
        "reception_errors": None,
        # The site counts perfect receptions separately; the contract includes them in positive
        "reception_positive_pct": _share(perfect + positive, receptions),
        "reception_perfect_pct": _share(perfect, receptions),
        "attack_total": _count(c[0]),
        "attack_errors": _count(c[2]),
        "attack_blocked": None,
        "kills": kills,
        "blocks": blocks,
    }


def _player(row: list[Cell], team_id: str, roster: list[dict]) -> dict:
    number = int(row[0].text)
    name = re.sub(r"\s*\(C\)$", "", row[2].text)
    return {
        "player_id": player_id(name, number, team_id, roster),
        "player_name": name,
        "shirt_number": number,
        "is_libero": row[1].text.startswith("L"),
        "sets_played": _count(row[3]),
        "sets_started": sum(c.text == "■" for c in row[4:9]),
        **_stats(row[9:]),
    }


def _minutes(text: str) -> int | None:
    m = re.fullmatch(r"(\d+):(\d\d)", text)
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def _sets(tables: list[list[list[Cell]]]) -> list[dict]:
    table = next((t for t in tables if t and t[0] and t[0][0].text == "Team"), None)
    if table is None or len(table) < 4:
        raise PageChanged("the set scores were not found")
    home, away, times = table[1][3:8], table[2][3:8], table[3][1:6]
    return [
        {
            "set_number": i,
            "duration_min": _minutes(time.text),
            "home_points": _count(h),
            "away_points": _count(a),
        }
        for i, (h, a, time) in enumerate(zip(home, away, times, strict=True), 1)
        if h.text or a.text
    ]


def team_ids(report_html: str) -> list[str]:
    """Home and away team, named by the folder of their emblem."""
    found = re.findall(r"/team/([^/\"]+)/emblem", report_html)
    if len(found) != 2:
        raise PageChanged(f"found {len(found)} team emblems in the report, expected 2")
    return found


def parse_match(report_html: str, rosters: dict[str, list[dict]], match: int) -> dict | None:
    """The match document without fetch metadata, or None if the match is not finished."""
    tables = read_tables(report_html)
    sets = _sets(tables)
    home_sets = sum(s["home_points"] > s["away_points"] for s in sets)
    away_sets = sum(s["home_points"] < s["away_points"] for s in sets)
    if max(home_sets, away_sets) < 3:
        return None

    title = re.search(r"<h2>(.*?)</h2>", report_html, re.S)
    text = (
        re.sub(r"\s+", " ", unescape(title.group(1)).replace("\xa0", " ")).strip() if title else ""
    )
    parts = re.fullmatch(r"(\d{4})-\d\d (.+? MEN) (.+)", text)
    played = re.search(r"Date<span>(\d{4})/(\d{1,2})/(\d{1,2})</span>", report_html)
    if not parts or not played:
        raise PageChanged(f"unexpected match title or date: {text!r}")
    first_year = int(parts.group(1))

    labels = {
        k.strip(" :"): unescape(v).strip() or None
        for k, v in re.findall(r'class="label2?"[^>]*>(.*?)</span><span>(.*?)</span>', report_html)
    }
    venue = re.search(r'class="venue">\s*<span>(.*?)</span>', report_html, re.S)
    # The report prints the prefecture after the venue, not the city
    place = unescape(venue.group(1)).strip().rsplit(", ", 1) if venue else []
    coaches = next(
        ([r[0].text, r[2].text] for t in tables for r in t if len(r) == 3 and r[1].text == "HC"),
        [None, None],
    )

    rows = [r for t in tables for r in t]
    names = [t[1:3] for t in tables if t and t[0] and t[0][0].text == "Team"][0]
    blocks: list[list[list[Cell]]] = [[]]
    totals = []
    for row in rows:
        if len(row) == PLAYER_CELLS and row[0].text.isdigit():
            blocks[-1].append(row)
        elif len(row) == TOTAL_CELLS and row[0].text == "Team Total":
            totals.append(row)
            blocks.append([])
    if len(totals) != 2 or not blocks[0] or not blocks[1]:
        raise PageChanged("the player tables of both teams were not found")

    teams = []
    for i, team_id in enumerate(team_ids(report_html)):
        roster = rosters.get(team_id, [])
        players = [_player(row, team_id, roster) for row in blocks[i]]
        starters = sum(p["sets_started"] for p in players)
        if starters != 6 * len(sets):
            raise PageChanged(f"found {starters} starters in {len(sets)} sets, expected 6 per set")
        teams.append(
            {
                "side": ("home", "away")[i],
                "team_id": team_id,
                "team_name": names[i][0].text,
                "coach": coaches[i] or None,
                **_stats(totals[i][7:]),
                "players": players,
                "sets": [],
            }
        )
    for team, opponent in (teams, teams[::-1]):
        team["attack_blocked"] = opponent["blocks"]  # not included in attack errors

    attendance = re.sub(r"\D", "", labels.get("Attendance") or "")
    return {
        "match_id": f"{LEAGUE}:{match}",
        "league": LEAGUE,
        "source_match_id": str(match),
        "source_url": f"{SITE}/match/detail/{match}/",
        "season": f"{first_year}/{first_year + 1}",
        "competition": parts.group(2),
        "round": parts.group(3),
        "match_date": date(*(int(x) for x in played.groups())).isoformat(),
        "start_time": labels.get("Start"),
        "venue": place[0] if place else None,
        "city": place[1] if len(place) == 2 else None,
        "attendance": int(attendance) if attendance else None,
        "referees": [r for r in (labels.get("1stREF"), labels.get("2ndREF")) if r],
        "mvp_player_id": None,
        "home_sets": home_sets,
        "away_sets": away_sets,
        "sets": sets,
        "teams": teams,
    }


# Collecting


def parse_roster(html: str) -> list[dict]:
    found = re.findall(
        r'/player/detail/\?id=(\d+)">.*?<b>(\d*)</b>\s*<strong>(.*?)</strong>', html, re.S
    )
    if not found:
        raise PageChanged("no players found on the team page")
    return [
        {"id": i, "number": int(n) if n else None, "name": unescape(name).strip()}
        for i, n, name in found
    ]


def season_matches(fetcher, season: int, rounds: list[int] | None) -> list[int]:
    today = datetime.now(UTC).date()
    found: list[int] = []
    for year, month in months(fetcher.get(schedule_url(season)).decode()):
        if (year, month) > (today.year, today.month):
            continue
        for day in match_days(fetcher.get(schedule_url(season, year, month)).decode()):
            if date(year, month, day) <= today:
                page = fetcher.get(schedule_url(season, year, month, day)).decode()
                found += match_ids(page, rounds)
    return list(dict.fromkeys(found))


def _saved_rosters(store, html: str) -> dict[str, list[dict]]:
    """All saved versions, newest first, so players who left a team keep their id."""
    folder = store.raw / LEAGUE / "teams"
    return {
        team: [
            player
            for path in sorted(folder.glob(f"{team}_*.html"), reverse=True)
            for player in parse_roster(path.read_text(encoding="utf-8"))
        ]
        for team in team_ids(html)
    }


def collect(match: int, fetcher, store) -> tuple[dict | None, datetime]:
    page = fetcher.get(report_url(match))
    now = datetime.now(UTC)
    html = page.decode("utf-8")
    store.save_raw(LEAGUE, match, page, now)
    for team in team_ids(html):
        if team not in fetcher.seen:  # once per run
            store.save_raw(f"{LEAGUE}/teams", team, fetcher.get(roster_url(team)), now)
            fetcher.seen.add(team)
    return parse_match(html, _saved_rosters(store, html), match), now


def parse_raw(path, match: int, store) -> dict | None:
    html = path.read_text(encoding="utf-8")
    return parse_match(html, _saved_rosters(store, html), match)
