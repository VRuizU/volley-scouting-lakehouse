"""Builds a Polish match page, roster and PDF report with invented teams and players."""

from fpdf import FPDF

# number, L, name, box per set (digit: started, "-": came on, " ": did not play), vote and stats
NOTHING = ". . . . . . . . . . . . . . . . ."


def _starters(first: int, count: int) -> list[tuple]:
    return [
        (str(n), "", f"Starter {'ABCDEF'[n - first]}", "333", NOTHING)
        for n in range(first, first + count)
    ]


HOME = [
    ("4", "", "Nowy Adam", "11-", "6 12 4 +8 10 1 2 8 1 50% (25%) 20 2 1 9 45% 1"),
    ("5", "L", "Lisek Jan", "---", ". . . -2 . . . 12 2 67% (0%) . . . . . ."),
    ("9", "", "Lawka Piotr", "   ", NOTHING),
    ("10", "", "Zmiennik Olek", "  1", NOTHING),
    *_starters(11, 5),
]
HOME_TOTAL = "12 4 +6 10 1 2 20 3 60% (10%) 20 2 1 9 45% 1"
AWAY = [
    ("7", "", "Gosc Karol", "222", ". 5 1 -3 9 3 . 6 2 33% (17%) 15 3 2 4 27% 1"),
    *_starters(11, 5),
]
AWAY_TOTAL = "5 1 -3 9 3 . 6 2 33% (17%) 15 3 2 4 27% 1"

SET_X = [170, 181, 192, 203, 214]
STAT_X = [235, 259, 276, 292, 318, 335, 352, 373, 391, 406, 428, 463, 481, 498, 514, 529, 559]
SET_POINT_X = [231, 249, 267, 289]


def report(
    scores=("25-18", "25-20", "25-22"), home_total=HOME_TOTAL, english=False, home=HOME
) -> bytes:
    pdf = FPDF(unit="pt", format=(596, 843))
    pdf.add_page()

    def put(x, y, text, size=7):
        pdf.set_font("Courier", size=size)
        pdf.text(x, y, text)

    put(406, 50, "Set")
    put(492, 50, "Partial" if english else "Wynik")
    put(560, 50, "Score" if english else "Wynik")
    for i, score in enumerate(scores):
        put(411, 64 + 14 * i, str(i + 1))
        put(443, 64 + 14 * i, "00:25")
        put(492, 64 + 14 * i, "8-5")
        put(560, 62 + 14 * i, score)

    def table(y, players, total, coach):
        put(190, y - 11, "Set")  # the group heading above the column names
        for i, x in enumerate(SET_X):
            put(x, y + 4.5 * (i % 2), str(i + 1))  # circled numbers are printed off the line
        put(230, y, "Vote")
        for number, libero, name, sets, stats in players:
            y += 12
            put(26, y, number)
            put(38, y, libero)
            put(47, y, name)
            for x, mark in zip(SET_X, sets, strict=False):
                if mark == "-":
                    pdf.rect(x - 3, y - 5, 9.7, 5.2)
                elif mark != " ":
                    pdf.rect(x - 3, y - 7, 9.7, 9.7)
                    put(x, y, mark)
            for x, value in zip(STAT_X, stats.split(), strict=True):
                put(x, y, value)
        y += 12
        put(26, y, "Players total" if english else "Suma zawodnika")
        for x, value in zip(STAT_X[1:], total.split(), strict=True):
            put(x, y, value)
        y += 24
        put(26, y, f"{'Coach' if english else 'Trener'} {coach}")
        put(190, y, "Set 1")
        for x, value in zip(
            SET_POINT_X + STAT_X[4:], ["2", "9", "1", "6", *total.split()[3:]], strict=True
        ):
            put(x, y, value)
        return y

    y = table(140, home, home_total, "Trener Alfa")
    table(y + 40, AWAY, AWAY_TOTAL, "Trener Beta")
    return bytes(pdf.output())


def page(match=1, with_report=True, scores=("25-18", "25-20", "25-22")) -> str:
    rows = "".join(
        f"<tr><td>{i}</td><td>0:25</td><td>{s.replace('-', ' : ')}</td><td>1 : 0</td></tr>"
        for i, s in enumerate(scores, 1)
    )
    team = (
        '<div class="notranslate game-team {} gs" data-x="y"><a href="/teams/id/{}/tour/53.html">'
        "{}</a></div>"
    )
    link = f'<a href="/games/action/stats/id/{match}/nocookies/1.html">x</a>' if with_report else ""
    return (
        "<title>Alfa vs Beta - Sezon 2026/2027 - Mecze - Test Liga</title>"
        f"{team.format('left', 71, 'Alfa &amp; Co')}"
        '<div class="game-date">08.11.2026, 17:30</div>'
        f"{team.format('right', 45, 'Beta')}{link}<table>{rows}</table><table>"
        "<tr><th>Faza:</th><td>Zasadnicza</td></tr><tr><th>Termin:</th><td>3</td></tr>"
        '<tr><th>MVP:</th><td><a href="/players/id/900/tour/53.html">Adam Nowy</a></td></tr>'
        "<tr><th>Liczba widzów:</th><td>1234</td></tr>"
        "<tr><th>Sędzia pierwszy:</th><td>Ref One </td></tr>"
        "<tr><th>Sędzia drugi:</th><td>Ref Two</td></tr>"
        "<tr><th>Nazwa:</th><td>Hala Test</td></tr>"
        "<tr><th>Miasto:</th><td>00-001 Testowo, ul. Testowa 1</td></tr></table>"
    )


def roster(*players: tuple[int, int, str]) -> str:
    return "".join(
        f"<a href='/players/id/{i}/tour/53.html'><img src=\"x\" /><h2>{number}</h2><div>"
        f'<h3 class="notranslate">{name}</h3></div></a>'
        for i, number, name in players
    )


ROSTERS = {
    "71": roster((900, 4, "Adam Nowy"), (901, 5, "Ján Lisek Maria")),
    "45": roster((950, 7, "Karol Gość")),
}
