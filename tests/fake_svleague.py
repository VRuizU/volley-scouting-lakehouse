"""Builds a Japanese match report and player list with invented teams and players."""

NOTHING = "0 0 0 - - 0 0 0 - 0 - 0 0 0 0 - 0 0 0 -"
# number, libero mark, name, sets, marks, then attack 5, back attack 4, block 2, serve 5, reception 4
HOME = [
    (
        "4",
        "",
        "Test Taro(C)",
        3,
        "■■□",
        "20 9 2 45.0 3.00 5 2 0 40.0 1 0.33 10 2 1 3 12.5 8 2 3 43.8",
    ),
    ("5", "L", "Libero Jiro", 3, "●●●", "0 0 0 - - 0 0 0 - 0 - 0 0 0 0 - 12 0 6 25.0"),
    ("9", "", "Bench Saburo", 0, "   ", NOTHING),
    ("10", "", "Sub Shiro", 1, "  ■", NOTHING),
    *[(str(n), "", f"Starter {n}", 3, "■■■", NOTHING) for n in range(11, 16)],
]
HOME_TOTAL = "20 9 2 45.0 3.00 5 2 0 40.0 1 0.33 10 2 1 3 12.5 20 2 9 32.5"
AWAY = [
    ("7", "", "Away Goro", 3, "■■■", "15 4 3 26.7 1.33 0 0 0 - 2 0.67 9 0 3 1 -5.6 0 0 0 -"),
    *[(str(n), "", f"Starter {n}", 3, "■■■", NOTHING) for n in range(11, 16)],
]
AWAY_TOTAL = "15 4 3 26.7 1.33 0 0 0 - 2 0.67 9 0 3 1 -5.6 0 0 0 -"


def _tds(values) -> str:
    return "".join(f"<td>{v}</td>" for v in values)


def _team(players, total) -> str:
    rows = "".join(
        f"<tr>{_tds([number, libero, name, sets, *marks.ljust(5), *stats.split()])}</tr>"
        for number, libero, name, sets, marks, stats in players
    )
    return (
        f"<table><tr><td>num</td></tr>{rows}"
        f'<tr><td colspan="3">Team Total</td>{_tds([3, "", "", "", "", "", *total.split()])}</tr></table>'
    )


def report(scores=("25-18", "25-20", "25-22"), home=HOME, home_total=HOME_TOTAL) -> str:
    five = [s.split("-") for s in scores] + [["&nbsp;", "&nbsp;"]] * (5 - len(scores))
    times = ["0:28"] * len(scores) + [""] * (5 - len(scores))
    return (
        '<p class="match_date left">Date<span>2026/11/08</span></p>'
        "<h2>2026-27 TEST SV.LEAGUE MEN&nbsp;&nbsp;Regular Season&nbsp;Matchweek 3/GAME1</h2>"
        '<p class="venue"> <span>Test &amp; Arena, Testshima</span></p>'
        '<li><span class="label">Attendance:</span><span>1,234</span></li>'
        '<li><span class="label">Start:</span><span>13:05</span></li>'
        '<li><span class="label2" style="x">1stREF:</span><span>Ref One</span></li>'
        '<li><span class="label2" style="x">2ndREF:</span><span>Ref Two</span></li>'
        f"<table><tr><th>Team</th><th>Set</th></tr><tr>{_tds(['ALFA', 3, 3, *[s[0] for s in five], 75])}</tr>"
        f"<tr>{_tds(['BETA', 0, 0, *[s[1] for s in five], 60])}</tr>"
        f'<tr><td colspan="3">Total</td>{_tds([*times, "1:24"])}</tr></table>'
        '<img src="/files/2026-27/team/alfa/emblem.png"><img src="/files/2026-27/team/beta/emblem.png">'
        "<table><tr><td>Coach A</td><td>HC</td><td>Coach B</td></tr></table>"
        f"{_team(home, home_total)}{_team(AWAY, AWAY_TOTAL)}"
    )


def roster(*players: tuple[int, int, str]) -> str:
    return "".join(
        f'<li><a href="/en/player/detail/?id={i}"> <div><img src="x"></div> <div class="field">'
        f"<b>{number}</b> <strong>{name}</strong></div></a></li>"
        for i, number, name in players
    )


ROSTERS = {
    "alfa": roster((500, 4, "Test Taro"), (501, 5, "Libero J.")),
    "beta": roster((600, 7, "Goro Away")),
}


def day(*matches: tuple[int, int, str]) -> str:
    """Schedule entries: match id, match week, and sets won as "3-1", or "" before the match."""

    def side(won):
        numbers = ["25", "20", "25", "", "", won] if won else [""] * 6
        return '<div class="game">' + "".join(f"<span>{n}</span>" for n in numbers) + "</div>"

    footer = "<ul><li><span>MEN</span></li><li><span></span></li></ul>"
    return (
        "".join(
            f"<dt><div><b> Matchweek{week} GAME1 </b></div></dt><dd>"
            f'{side(score[:1])}{side(score[-1:])}<a href="/en/match/detail/{i}/">Detail</a></dd>'
            for i, week, score in matches
        )
        + footer
    )
