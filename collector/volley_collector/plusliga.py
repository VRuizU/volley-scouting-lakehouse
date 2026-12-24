"""TAURON Liga men, formerly PlusLiga (Poland): match page plus VolleyStation PDF report.

The page has the match details and the PDF has the statistics. The PDF names players without
an id, so ids come from the team roster pages.
"""

import io
import logging
import re
import unicodedata
from datetime import UTC, datetime
from html import unescape

import pdfplumber

from .html_tables import PageChanged, read_tables

logging.getLogger("pdfminer").setLevel(logging.ERROR)  # it warns about fonts in every report

LEAGUE = "pol_plusliga"  # tauronliga.pl; the old name avoids confusion with the women's league
SITE = "https://www.tauronliga.pl"
PLAIN = "nocookies/1.html"  # the address the site redirects to when a client keeps no cookies

STAT_CELLS = 16  # points 3, serve 3, reception 4, attack 5, block 1
# Clubs export the report in Polish or English.
TOTAL_LABELS = (["Suma", "zawodnika"], ["Players", "total"])
COACH_LABELS = ("Trener", "Coach")
SCORE_LABELS = ("Wynik", "Score")
SET_POINT_CELLS = 4  # points of one set from serve, attack, block and opponent errors


def calendar_url(tour: int | None = None) -> str:
    return f"{SITE}/games/tour/{tour}/{PLAIN}" if tour else f"{SITE}/games/{PLAIN}"


def match_url(match: int) -> str:
    return f"{SITE}/games/action/show/id/{match}/{PLAIN}"


def report_url(match: int) -> str:
    return f"{SITE}/games/action/stats/id/{match}/{PLAIN}"


def roster_url(team: str, tour: str) -> str:
    return f"{SITE}/teams/id/{team}/tour/{tour}/{PLAIN}"


# Calendar


def tour_id(calendar_html: str, season: int) -> int:
    """The site's number for a season, given its first year."""
    m = re.search(rf'href="/games/tour/(\d+)/[^"]*"[^>]*>\s*Sezon {season}/', calendar_html)
    if not m:
        raise PageChanged(f"season {season} is not in the calendar")
    return int(m.group(1))


def match_ids(calendar_html: str, rounds: list[int] | None = None) -> list[int]:
    """League matches with a final score, optionally only from some rounds."""
    main = calendar_html[calendar_html.find("<main") :]
    found, current = [], None
    for part in re.split(r'(?=Kolejka: \d)|(?=<section class="filterable-content )', main):
        if m := re.match(r"Kolejka: (\d+)", part):
            current = int(m.group(1))
        m = re.match(r'<section [^>]*data-game-id="(\d+)" data-game-source="g"', part)
        scores = re.findall(r'class="game-score[^>]*>\s*(\d)\s*<', part)
        if m and "3" in scores and (not rounds or current in rounds):
            found.append(int(m.group(1)))
    return list(dict.fromkeys(found))


# Rosters


def _name_key(name: str) -> frozenset[str]:
    """Name parts without order, case or accents: the report puts the last name first."""
    plain = unicodedata.normalize("NFKD", name.lower().replace("ł", "l").replace("ø", "o"))
    return frozenset(
        re.findall(r"[a-z]+", "".join(c for c in plain if not unicodedata.combining(c)))
    )


def parse_roster(html: str) -> list[dict]:
    found = re.findall(
        r"/players/id/(\d+)/[^>]*>\s*<img[^>]*>\s*<h2>(\d*)</h2>.*?<h3[^>]*>(.*?)</h3>", html, re.S
    )
    if not found:
        raise PageChanged("no players found on the roster page")
    return [
        {"id": i, "number": int(n) if n else None, "name": unescape(name).strip()}
        for i, n, name in found
    ]


def _player_id(name: str, number: int, team_id: str, roster: list[dict]) -> str:
    key = _name_key(name)
    for p in roster:
        if _name_key(p["name"]) == key:
            return p["id"]
    for p in roster:  # nicknames, extra middle names and names cut short in the report
        if p["number"] == number and _name_key(p["name"]) & key:
            return p["id"]
    return f"{team_id}-" + "-".join(sorted(key))  # not on the roster, but stable across matches


# PDF report


def _count(text: str) -> int:
    if text == ".":
        return 0
    if not re.fullmatch(r"[+-]?\d+", text):
        raise PageChanged(f"expected a number, got {text!r}")
    return int(text)


def _pct(text: str, attempts: int) -> int | None:
    return _count(text.strip("()").rstrip("%")) if attempts else None


def _skills(c: list[str]) -> dict:
    receptions = _count(c[3])
    return {
        "serve_total": _count(c[0]),
        "serve_errors": _count(c[1]),
        "aces": _count(c[2]),
        "reception_total": receptions,
        "reception_errors": _count(c[4]),
        "reception_positive_pct": _pct(c[5], receptions),
        "reception_perfect_pct": _pct(c[6], receptions),
        "attack_total": _count(c[7]),
        "attack_errors": _count(c[8]),
        "attack_blocked": _count(c[9]),
        "kills": _count(c[10]),
        # c[11] is the kill percentage, which the pipeline recalculates
        "blocks": _count(c[12]),
    }


def _stats(c: list[str]) -> dict:
    points = {"points": _count(c[0]), "break_points": _count(c[1]), "won_lost": _count(c[2])}
    return {**points, **_skills(c[3:])}


def _middle(thing: dict) -> float:
    return (thing["x0"] + thing["x1"]) / 2


def _lines(page) -> list[list[dict]]:
    """Words grouped into text lines, top to bottom and left to right."""
    lines: list[list[dict]] = []
    for word in sorted(page.extract_words(x_tolerance=1.5), key=lambda w: w["bottom"]):
        if lines and word["bottom"] - lines[-1][0]["bottom"] < 4:
            lines[-1].append(word)
        else:
            lines.append([word])
    return [sorted(line, key=lambda w: w["x0"]) for line in lines]


def _player(line: list[dict], vote: dict, set_x: list[float], boxes: list[dict]) -> dict:
    stats = [w["text"] for w in line if w["x1"] > vote["x0"] - 2]
    if len(stats) != STAT_CELLS + 1:
        row = " ".join(w["text"] for w in line)
        raise PageChanged(f"player row {row!r} has {len(stats)} cells, expected {STAT_CELLS + 1}")
    left = [w for w in line if w["x1"] < set_x[0] - 6]
    names = [w["text"] for w in left[1:]]
    is_libero = names[0] == "L"
    top, bottom = line[0]["top"], line[0]["bottom"]
    # Every set a player took part in has a box. Only starters have a rotation number in it.
    in_row = [b for b in boxes if top < (b["top"] + b["bottom"]) / 2 < bottom]
    played = [x for x in set_x if any(abs(_middle(b) - x) < 3 for b in in_row)]
    started = [w for w in line if set_x[0] - 6 < _middle(w) < set_x[4] + 6]
    if len(started) > len(played):
        raise PageChanged("a starting rotation has no box around it")
    return {
        "player_name": " ".join(names[1:] if is_libero else names),
        "shirt_number": int(left[0]["text"]),
        "is_libero": is_libero,
        "sets_played": len(played),
        "sets_started": len(started),
        **_stats(stats[1:]),
    }


def _set_label(text: list[str]) -> int | None:
    """Position of "Set 1" in a row. The coach's name can come before it."""
    pairs = zip(text, text[1:], strict=False)
    return next((i for i, (a, b) in enumerate(pairs) if a == "Set" and b.isdigit()), None)


def _set_columns(vote: dict, words: list[dict]) -> list[float]:
    """Middle of the five set columns. Circled set numbers are printed at a slightly different
    height, so they are found by their distance to the "Vote" heading."""
    near = [
        w
        for w in words
        if abs(w["bottom"] - vote["bottom"]) < 6
        and vote["x0"] - 80 < w["x0"] < vote["x0"]
        and re.fullmatch(r"[1-5]", w["text"])
    ]
    found = sorted(near, key=lambda w: w["x0"])
    if [w["text"] for w in found] != list("12345"):
        raise PageChanged("the five set columns were not found")
    return [_middle(w) for w in found]


def _team(lines: list[list[dict]], boxes: list[dict]) -> dict:
    """One team's table. The first line is the column header."""
    header = lines[0]
    vote = next(w for w in header if w["text"] == "Vote")
    set_x = _set_columns(vote, [w for line in lines for w in line])
    players, sets, total, coach = [], [], None, None
    for line in lines[1:]:
        text = [w["text"] for w in line]
        is_number = re.fullmatch(r"\d+", text[0]) and line[0]["x1"] < set_x[0] - 60
        if total is None and is_number:
            players.append(_player(line, vote, set_x, boxes))
        elif text[:2] in TOTAL_LABELS:
            if len(text) != STAT_CELLS + 2:
                raise PageChanged(f"team total has {len(text) - 2} cells, expected {STAT_CELLS}")
            total = _stats(text[2:])
        elif total and (i := _set_label(text)) is not None:
            if text[0] in COACH_LABELS:
                coach = " ".join(text[1:i]) or None
            cells = text[i + 2 :]
            if len(cells) != SET_POINT_CELLS + STAT_CELLS - 3:
                raise PageChanged(f"set total has {len(cells)} cells")
            sets.append(
                {
                    "set_number": int(text[i + 1]),
                    "opponent_errors": _count(cells[3]),
                    **_skills(cells[SET_POINT_CELLS:]),
                }
            )
    if total is None or not players:
        raise PageChanged("no player statistics found in the report")
    return {"coach": coach, **total, "players": players, "sets": sets}


def parse_report(pdf: bytes) -> dict:
    """Set scores and both teams' statistics, home team first."""
    with pdfplumber.open(io.BytesIO(pdf)) as document:
        page = document.pages[0]
        lines = _lines(page)
        boxes = [r for r in page.rects if 6 < r["width"] < 12 and 3 < r["height"] < 12]
    if not lines:
        raise PageChanged("the report is a picture without text, so it cannot be read")
    starts = [i for i, line in enumerate(lines) if any(w["text"] == "Vote" for w in line)]
    if len(starts) != 2:
        raise PageChanged(f"found {len(starts)} team tables in the report, expected 2")
    # Final scores are in the last column, printed slightly higher than the rest of their row.
    head = [w for line in lines[: starts[0]] for w in line]
    column = max((w["x0"] for w in head if w["text"] in SCORE_LABELS), default=None)
    if column is None:
        raise PageChanged("the report has no set scores")
    found = [w for w in head if w["x0"] > column - 6 and re.fullmatch(r"\d+-\d+", w["text"])]
    scores = [tuple(int(x) for x in w["text"].split("-")) for w in found]
    teams = [_team(lines[starts[0] : starts[1]], boxes), _team(lines[starts[1] :], boxes)]
    return {"scores": scores, "teams": teams}


# Match page


def has_report(html: str, match: int) -> bool:
    return f"/games/action/stats/id/{match}" in html


def _header_teams(html: str) -> list[tuple[str, str, str]]:
    """Id, season number and name of the home and away team."""
    found = re.findall(
        r'class="notranslate game-team [^>]*>\s*<a href="/teams/id/(\d+)/tour/(\d+)[^>]*>(.*?)</a>',
        html,
        re.S,
    )
    if len(found) != 2:
        raise PageChanged(f"found {len(found)} teams in the match header, expected 2")
    return [(team, tour, unescape(name).strip()) for team, tour, name in found]


def _minutes(text: str) -> int | None:
    m = re.fullmatch(r"(\d+):(\d\d)", text)
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def parse_match(html: str, pdf: bytes, rosters: dict[str, list[dict]], match: int) -> dict:
    """The match document without fetch metadata. `rosters` maps team ids to players."""
    title = re.search(r"- Sezon (\d{4}/\d{4}) - Mecze - ([^<]+)<", html)
    played = re.search(r'class="game-date">\s*(\d\d)\.(\d\d)\.(\d{4}), (\d\d:\d\d)', html)
    if not title or not played:
        raise PageChanged("match season or date not found")
    day, month, year, start_time = played.groups()

    details, sets, mvp = {}, [], None
    for table in read_tables(html):
        for row in table:
            if len(row) == 2 and row[0].text.endswith(":"):
                details[row[0].text] = row[1].text or None
                if row[0].text == "MVP:":
                    m = re.search(r"/players/id/(\d+)", row[1].links)
                    mvp = m.group(1) if m else None
            elif len(row) == 4 and re.fullmatch(r"[1-5]", row[0].text):
                home, away = (int(x) for x in row[2].text.split(":"))
                sets.append(
                    {
                        "set_number": int(row[0].text),
                        "duration_min": _minutes(row[1].text),
                        "home_points": home,
                        "away_points": away,
                    }
                )

    report = parse_report(pdf)
    if not sets or report["scores"] != [(s["home_points"], s["away_points"]) for s in sets]:
        raise PageChanged("the set scores in the report and on the page differ")

    for team in report["teams"]:
        starters = sum(p["sets_started"] for p in team["players"])
        if starters != 6 * len(sets):
            raise PageChanged(f"found {starters} starters in {len(sets)} sets, expected 6 per set")

    teams = []
    for side, (team_id, _, name), stats in zip(
        ("home", "away"), _header_teams(html), report["teams"], strict=True
    ):
        players = [
            {
                "player_id": _player_id(
                    p["player_name"], p["shirt_number"], team_id, rosters.get(team_id, [])
                ),
                **p,
            }
            for p in stats.pop("players")
        ]
        teams.append(
            {"side": side, "team_id": team_id, "team_name": name, **stats, "players": players}
        )

    attendance = re.sub(r"\D", "", details.get("Liczba widzów:") or "")
    city = re.match(r"(?:\d\d-\d{3} )?([^,]+)", details.get("Miasto:") or "")
    referees = [details.get("Sędzia pierwszy:"), details.get("Sędzia drugi:")]
    round_name = [details.get("Faza:"), details.get("Termin:")]
    home_sets = sum(s["home_points"] > s["away_points"] for s in sets)
    return {
        "match_id": f"{LEAGUE}:{match}",
        "league": LEAGUE,
        "source_match_id": str(match),
        "source_url": f"{SITE}/games/action/show/id/{match}.html",
        "season": title.group(1),
        "competition": unescape(title.group(2)).strip(),
        "round": " - ".join(filter(None, round_name)) or None,
        "match_date": f"{year}-{month}-{day}",
        "start_time": start_time,
        "venue": details.get("Nazwa:"),
        "city": city.group(1).strip() if city else None,
        "attendance": int(attendance) if attendance else None,
        "referees": [r for r in referees if r],
        "mvp_player_id": mvp,
        "home_sets": home_sets,
        "away_sets": len(sets) - home_sets,
        "sets": sets,
        "teams": teams,
    }


# Collecting


def season_matches(fetcher, season: int, rounds: list[int] | None) -> list[int]:
    tour = tour_id(fetcher.get(calendar_url()).decode(), season)
    return match_ids(fetcher.get(calendar_url(tour)).decode(), rounds)


def _saved_rosters(store, html: str) -> dict[str, list[dict]]:
    """All saved versions, newest first, so players who left a team keep their id."""
    folder = store.raw / LEAGUE / "teams"
    return {
        team: [
            player
            for path in sorted(folder.glob(f"{team}-{tour}_*.html"), reverse=True)
            for player in parse_roster(path.read_text(encoding="utf-8"))
        ]
        for team, tour, _ in _header_teams(html)
    }


def collect(match: int, fetcher, store) -> tuple[dict | None, datetime]:
    page = fetcher.get(match_url(match))
    now = datetime.now(UTC)
    html = page.decode("utf-8")
    store.save_raw(LEAGUE, match, page, now)
    if not has_report(html, match):
        return None, now
    pdf = fetcher.get(report_url(match))
    store.save_raw(LEAGUE, match, pdf, now, "pdf")
    for team, tour, _ in _header_teams(html):
        roster = f"{team}-{tour}"
        if roster not in fetcher.seen:  # once per run
            store.save_raw(f"{LEAGUE}/teams", roster, fetcher.get(roster_url(team, tour)), now)
            fetcher.seen.add(roster)
    return parse_match(html, pdf, _saved_rosters(store, html), match), now


def parse_raw(path, match: int, store) -> dict | None:
    html = path.read_text(encoding="utf-8")
    pdf = path.with_suffix(".pdf")
    if not has_report(html, match) or not pdf.exists():
        return None
    return parse_match(html, pdf.read_bytes(), _saved_rosters(store, html), match)
