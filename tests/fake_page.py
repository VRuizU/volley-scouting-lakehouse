"""Builds match pages with invented teams and players in the layout of the Italian site."""

from html import escape

# number, id, name, sets, then: points bp w-l | serve err ace | rec err pos perf |
# attack err blocked kills pct | blocks
HOME = [
    (
        "4",
        "ROS-MAR-01",
        "Rossi Mario",
        ["1", "1", "1"],
        "12 4 +8 10 1 2 8 1 50% 25% 20 2 1 9 45% 1",
    ),
    ("5", "BIA-LUC-99", "Bianchi Luca (L)", ["*", "*", "*"], ". . -2 . . . 12 2 67% . . . . . . ."),
    ("9", "VER-PAO-03", "Verdi Paolo", ["", "", ""], ". . . . . . . . . . . . . . . ."),
]
HOME_TOTAL = "12 4 +6 10 1 2 20 3 60% 10% 20 2 1 9 45% 1"
AWAY = [
    ("7", "NER-UGO-98", "Neri Ugo", ["2", "2", "2"], "5 1 -3 9 3 . 6 2 33% 17% 15 3 2 4 27% 1"),
]
AWAY_TOTAL = "5 1 -3 9 3 . 6 2 33% 17% 15 3 2 4 27% 1"


def _cells(values: str) -> str:
    return "".join(f'<td class="LiteCol" align="center">{v}</td>' for v in values.split())


def _team(name: str, coach: str, players, total: str) -> str:
    rows = ""
    for number, pid, player, sets, stats in players:
        five = [*sets, "", ""][:5]
        rows += (
            f'<tr><td>{number}</td><td onclick="window.top.location.href='
            f"('https://example.test/?TipoStat=2.2&amp;Atleta={pid}&amp;Serie=1');\">"
            f"<font>&nbsp;{escape(player)} </font></td><td>.</td>"
            + "".join(f"<td>{s or '&nbsp;'}</td>" for s in five)
            + _cells(stats)
            + "</tr>"
        )
    skills = " ".join(total.split()[3:])
    return (
        '<table Id="Tabellino"><tr>'
        f'<td class="HeadCol" colspan="2">{name}</td><th rowspan="2">Voto</th></tr>'
        f'<tr><td title="Allenatore"><a href="#">{coach}</a></td><td>Tot</th></tr>{rows}'
        f'<tr><td colspan="8">Totali squadra</td>{_cells(total)}</tr>'
        "<tr><td>&nbsp;</td><th>Punti Vinti</th></tr>"
        f'<tr><td colspan="4">1° Set</td>{_cells("2 9 1 6 " + skills)}</tr></table>'
    )


def page(home_kills_fix: bool = False, sets=("25-18", "25-20", "25-22")) -> str:
    """With home_kills_fix, one block of the first player becomes a kill (a league correction)."""
    home, total = HOME, HOME_TOTAL
    if home_kills_fix:
        fixed = "12 4 +8 10 1 2 8 1 50% 25% 20 2 1 10 50% ."
        home = [(*HOME[0][:4], fixed), *HOME[1:]]
        total = "12 4 +6 10 1 2 20 3 60% 10% 20 2 1 10 50% ."
    rows = "".join(
        f"<tr><td class='DarkCol'>{i}</td><td>25'</td><td>8-5</td><td>16-10</td>"
        f"<td>21-15</td><td>{score}</td></tr>"
        for i, score in enumerate([*sets, "0-0", "0-0"][:5], 1)
    )
    won = sum(int(s.split("-")[0]) > int(s.split("-")[1]) for s in sets)
    link = "<td onclick=\"location.href=('https://example.test/?TipoStat=1.1&amp;Squadra={}&amp;x=1')\">"
    return (
        "<style>td{}</style><table><tr><td><table><tr><th>Stagione&nbsp; 2026/2027 - \n"
        " Test League - 1ª Giornata&nbsp;Andata - Gara n°1 <!-- 1 --></th></tr>"
        f"<tr>{link.format('AAA')}<span>Alfa Volley&nbsp;</span></td><td> {won} </td></tr>"
        f"<tr>{link.format('BBB')}<span>Beta Volley&nbsp;</span></td><td>{len(sets) - won}</td></tr>"
        "</table></td></tr><tr><td><table>"
        "<tr><th>Data</th><th>Ora</th><th>Spettatori</th><th>Incasso</th></tr>"
        "<tr><td>8/11/2026&nbsp;</td><td>16:00&nbsp;</td><td>1.234&nbsp;</td><td></td></tr>"
        "<tr><td>Impianto</td><td>Test Arena&nbsp;</td></tr><tr><td>Città</td><td>Testville</td></tr>"
        "<tr><td>Arbitri</td><td><span>Ref One</span> - <span>Ref Two</span></td></tr>"
        "<tr><td>Nomination MVP</td><td onclick=\"x('?Atleta=ROS-MAR-01&amp;y=1')\">Rossi</td></tr>"
        "</table></td><td><table><tr><th>Set</th><th>Durata</th><th>Parziali</th>"
        f"<th>Punteggio</td></tr>{rows}<tr><th>TOT</th><td>01:15</td></tr></table></td></tr></table>"
        f"<table></td></tr><tr><td>{_team('Alfa Volley', 'Coach A', home, total)}</td></tr>"
        f"<tr><td>{_team('Beta Volley', 'Coach B', AWAY, AWAY_TOTAL)}</td></tr></table>"
    )
