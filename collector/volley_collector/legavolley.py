"""Lega Pallavolo Serie A (Italy): finds matches and turns a match page into a match document."""

import re
from datetime import UTC, date, datetime

from .html_tables import Cell, PageChanged, read_tables

LEAGUE = "ita_legavolley"
CALENDAR = (
    "https://www.legavolley.it/calendario/?lang=en&stagione={season}&campionato={competition}"
)
MATCH_PAGE = "https://ww2.legavolley.it/TabellinoGara_i.asp?IdGara={match}"
ENCODING = "cp1252"  # the page declares ISO-8859-1

SUPERLEGA = 999  # competition number of the regular season

PLAYER_CELLS = 24
TOTAL_CELLS = 17
SET_CELLS = 18


def calendar_url(season: int, competition: int, round_id: int | None = None) -> str:
    url = CALENDAR.format(season=season, competition=competition)
    return url + (f"&giornata={round_id}" if round_id else "")


def match_url(match: int) -> str:
    return MATCH_PAGE.format(match=match)


def round_ids(calendar_html: str) -> list[int]:
    return list(dict.fromkeys(int(x) for x in re.findall(r'data-round="(\d+)"', calendar_html)))


def match_ids(calendar_html: str) -> list[int]:
    """Matches with a details link. Matches not played yet do not have one."""
    found = re.findall(r"dettaglio-partita/[^\"']*?gara=(\d+)", calendar_html)
    return list(dict.fromkeys(int(x) for x in found))


def _count(cell: Cell) -> int:
    text = cell.text
    if text in ("", "."):
        return 0
    if not re.fullmatch(r"[+-]?\d+", text):
        raise PageChanged(f"expected a number, got {text!r}")
    return int(text)


def _pct(cell: Cell, attempts: int) -> int | None:
    if attempts == 0:
        return None
    return _count(Cell(parts=[cell.text.rstrip("%")]))


def _skills(c: list[Cell]) -> dict:
    """The 13 serve, reception, attack and block cells, in page order."""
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


def _points(c: list[Cell]) -> dict:
    return {"points": _count(c[0]), "break_points": _count(c[1]), "won_lost": _count(c[2])}


def _id(cell: Cell, key: str) -> str | None:
    m = re.search(rf"[?&]{key}=([^&']+)", cell.links)
    return m.group(1) if m else None


def _player(row: list[Cell]) -> dict:
    name = row[1].text
    sets = [c.text for c in row[3:8]]
    return {
        "player_id": _id(row[1], "Atleta"),
        "player_name": re.sub(r"\s*\(L\d?\)\s*$", "", name),
        "shirt_number": int(row[0].text) if row[0].text.isdigit() else None,
        "is_libero": bool(re.search(r"\(L\d?\)$", name)),
        "sets_played": sum(1 for s in sets if s),
        "sets_started": sum(1 for s in sets if s.isdigit()),  # a digit is a starting rotation
        **_points(row[8:11]),
        **_skills(row[11:24]),
    }


def _team(table: list[list[Cell]], side: str, team_id: str | None) -> dict:
    players, sets, total = [], [], None
    for row in table:
        if len(row) == PLAYER_CELLS and "Atleta=" in row[1].links:
            players.append(_player(row))
        elif row and row[0].text.lower().startswith("totali squadra"):
            if len(row) != TOTAL_CELLS:
                raise PageChanged(f"team total has {len(row)} cells, expected {TOTAL_CELLS}")
            total = {**_points(row[1:4]), **_skills(row[4:17])}
        elif row and (m := re.fullmatch(r"(\d)° Set", row[0].text)):
            if len(row) != SET_CELLS:
                raise PageChanged(f"set total has {len(row)} cells, expected {SET_CELLS}")
            sets.append(
                {
                    "set_number": int(m.group(1)),
                    "opponent_errors": _count(row[4]),
                    **_skills(row[5:18]),
                }
            )
    if total is None or not players:
        raise PageChanged(f"no player statistics found for the {side} team")
    coach = next((c.text for row in table for c in row if c.title == "Allenatore"), None)
    return {
        "side": side,
        "team_id": team_id,
        "team_name": table[0][0].text,
        "coach": coach or None,
        **total,
        "players": players,
        "sets": sets,
    }


def _labelled(tables, label: str) -> Cell | None:
    for table in tables:
        for row in table:
            if len(row) > 1 and row[0].text == label:
                return row[1]
    return None


def _table_starting(tables, first_cell: str):
    found = [t for t in tables if t and t[0] and t[0][0].text == first_cell]
    if not found:
        raise PageChanged(f"no table starting with {first_cell!r}")
    return found[0]


def parse_match(html: str, match: int) -> dict | None:
    """The match document without fetch metadata, or None if the match has no statistics yet."""
    if "Totali squadra" not in html:
        return None
    tables = read_tables(html)

    header = next((t for t in tables if t and t[0] and t[0][0].text.startswith("Stagione")), None)
    if header is None or len(header) < 3:
        raise PageChanged("match header not found")
    title = re.sub(r"\s+", " ", header[0][0].text)
    m = re.match(r"Stagione (\d{4}/\d{4}) - (.+?) - (.+?)(?: - Gara n°.*)?$", title)
    if not m:
        raise PageChanged(f"unexpected match title: {title!r}")
    season, competition, round_name = m.groups()

    info = _table_starting(tables, "Data")[1]
    day, month, year = (int(x) for x in info[0].text.split("/"))

    sets = []
    for row in _table_starting(tables, "Set")[1:]:
        if len(row) != 6 or not row[0].text.isdigit():
            continue
        home, away = (int(x) for x in row[5].text.split("-"))
        if home == away == 0:
            continue  # the page always lists five sets
        minutes = re.match(r"\d+", row[1].text)
        sets.append(
            {
                "set_number": int(row[0].text),
                "duration_min": int(minutes.group()) if minutes else None,
                "home_points": home,
                "away_points": away,
            }
        )

    team_tables = [
        t for t in tables if any(r and r[0].text.lower().startswith("totali squadra") for r in t)
    ]
    if len(team_tables) != 2:
        raise PageChanged(f"found {len(team_tables)} team tables, expected 2")

    text = lambda label: (c.text or None) if (c := _labelled(tables, label)) else None  # noqa: E731
    mvp = _labelled(tables, "Nomination MVP")
    referees = text("Arbitri")
    attendance = re.sub(r"\D", "", info[2].text)
    return {
        "match_id": f"{LEAGUE}:{match}",
        "league": LEAGUE,
        "source_match_id": str(match),
        "source_url": match_url(match),
        "season": season,
        "competition": competition,
        "round": round_name,
        "match_date": date(year, month, day).isoformat(),
        "start_time": info[1].text or None,
        "venue": text("Impianto"),
        "city": text("Città"),
        "attendance": int(attendance) if attendance else None,
        "referees": [r.strip() for r in referees.split(" - ")] if referees else [],
        "mvp_player_id": _id(mvp, "Atleta") if mvp else None,
        "home_sets": _count(header[1][1]),
        "away_sets": _count(header[2][1]),
        "sets": sets,
        "teams": [
            _team(team_tables[0], "home", _id(header[1][0], "Squadra")),
            _team(team_tables[1], "away", _id(header[2][0], "Squadra")),
        ],
    }


def season_matches(
    fetcher, season: int, rounds: list[int] | None, competition: int = SUPERLEGA
) -> list[int]:
    found = round_ids(fetcher.get(calendar_url(season, competition)).decode())
    if not found:
        raise PageChanged("no rounds found in the calendar")
    if rounds:
        found = [found[n - 1] for n in rounds if 0 < n <= len(found)]
    matches: list[int] = []
    for round_id in found:
        matches += match_ids(fetcher.get(calendar_url(season, competition, round_id)).decode())
    return list(dict.fromkeys(matches))


def collect(match: int, fetcher, store) -> tuple[dict | None, datetime]:
    page = fetcher.get(match_url(match))
    now = datetime.now(UTC)
    store.save_raw(LEAGUE, match, page, now)
    return parse_match(page.decode(ENCODING, "replace"), match), now


def parse_raw(path, match: int, store) -> dict | None:
    return parse_match(path.read_bytes().decode(ENCODING, "replace"), match)
