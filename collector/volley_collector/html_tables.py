"""Reads HTML tables with the standard library, including nested and badly closed ones."""

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser


class PageChanged(ValueError):
    """The page no longer looks the way its parser expects."""


@dataclass
class Cell:
    parts: list[str] = field(default_factory=list)
    links: str = ""  # onclick and href values, which carry team and player ids
    title: str = ""

    @property
    def text(self) -> str:
        return re.sub(r"\s+", " ", "".join(self.parts).replace("\xa0", " ")).strip()


class _TableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[Cell]]] = []
        self._stack: list[dict] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "table":
            rows: list[list[Cell]] = []
            self.tables.append(rows)
            self._stack.append({"rows": rows, "cell": None})
        elif not self._stack:
            return
        elif tag == "tr":
            self._stack[-1]["rows"].append([])
            self._stack[-1]["cell"] = None
        elif tag in ("td", "th"):
            top = self._stack[-1]
            if not top["rows"]:
                top["rows"].append([])
            top["cell"] = Cell(title=a.get("title") or "")
            top["rows"][-1].append(top["cell"])
        cell = self._stack[-1]["cell"] if self._stack else None
        if cell is not None:
            if tag == "br":
                cell.parts.append(" ")
            cell.links += " ".join(filter(None, (a.get("onclick"), a.get("href")))) + " "

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag == "table" and self._stack:
            self._stack.pop()
        elif tag in ("td", "th", "tr") and self._stack:
            self._stack[-1]["cell"] = None

    def handle_data(self, data):
        if self._stack and not self._skip and self._stack[-1]["cell"] is not None:
            self._stack[-1]["cell"].parts.append(data)


def read_tables(html: str) -> list[list[list[Cell]]]:
    parser = _TableParser()
    parser.feed(html)
    parser.close()
    return parser.tables
