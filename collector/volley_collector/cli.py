"""Collects match statistics slowly and saves them for upload to Databricks."""

import argparse
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from . import legavolley
from .store import Store

USER_AGENT = "volley-scouting-lakehouse/0.1 (non-commercial research)"
MIN_DELAY = 2.0


class Blocked(RuntimeError):
    """The site refused the request, so collecting must stop."""


class Fetcher:
    def __init__(self, delay: float, attempts: int = 3):
        self.delay = max(delay, MIN_DELAY)
        self.attempts = attempts
        self._last = 0.0

    def get(self, url: str) -> bytes:
        for attempt in range(1, self.attempts + 1):
            wait = self.delay * attempt - (time.monotonic() - self._last)
            if self._last and wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    return response.read()
            except urllib.error.HTTPError as error:
                if error.code in (401, 403, 429):
                    raise Blocked(f"{url} answered {error.code}; stopping") from error
                if error.code < 500 or attempt == self.attempts:
                    raise
            except (urllib.error.URLError, TimeoutError):
                if attempt == self.attempts:
                    raise
        raise AssertionError("unreachable")


def collect_match(match: int, fetcher: Fetcher, store: Store) -> str:
    page = fetcher.get(legavolley.match_url(match))
    now = datetime.now(UTC)
    store.save_raw(legavolley.LEAGUE, match, page, now)
    document = legavolley.parse_match(page.decode(legavolley.ENCODING, "replace"), match)
    if document is None:
        return "no statistics yet"
    return "saved" if store.save_document(document, now) else "unchanged"


def season_matches(args, fetcher: Fetcher) -> list[int]:
    first = fetcher.get(legavolley.calendar_url(args.season, args.competition)).decode()
    rounds = legavolley.round_ids(first)
    if not rounds:
        raise legavolley.PageChanged("no rounds found in the calendar")
    if args.rounds:
        rounds = [rounds[n - 1] for n in args.rounds if 0 < n <= len(rounds)]
    matches: list[int] = []
    for round_id in rounds:
        url = legavolley.calendar_url(args.season, args.competition, round_id)
        matches += legavolley.match_ids(fetcher.get(url).decode())
    return list(dict.fromkeys(matches))


def run(matches: list[int], fetcher: Fetcher, store: Store) -> int:
    failed = 0
    for i, match in enumerate(matches, 1):
        try:
            result = collect_match(match, fetcher, store)
        except (legavolley.PageChanged, urllib.error.URLError, TimeoutError) as error:
            failed += 1
            result = f"FAILED: {error}"
        print(f"[{i}/{len(matches)}] match {match}: {result}", flush=True)
    print(f"done: {len(matches)} matches, {failed} failed")
    return 1 if failed else 0


def reparse(store: Store) -> int:
    """Rebuilds documents from the saved raw pages, for example after fixing the parser."""
    saved = failed = 0
    for path in sorted((store.raw / legavolley.LEAGUE).glob("*.html")):
        match, stamp = path.stem.split("_")
        try:
            page = path.read_bytes().decode(legavolley.ENCODING, "replace")
            document = legavolley.parse_match(page, int(match))
        except legavolley.PageChanged as error:
            failed += 1
            print(f"{path.name}: FAILED: {error}")
            continue
        fetched = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        if document and store.save_document(document, fetched):
            saved += 1
    print(f"done: {saved} new documents, {failed} failed")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="volley-collect", description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"), help="output folder")
    parser.add_argument("--delay", type=float, default=3.0, help="seconds between requests (min 2)")
    commands = parser.add_subparsers(dest="command", required=True)
    season = commands.add_parser("season", help="collect a season, or some of its rounds")
    season.add_argument("--season", type=int, required=True, help="first year, 2026 for 2026/2027")
    season.add_argument("--competition", type=int, default=999, help="999 is the SuperLega season")
    season.add_argument("--rounds", type=int, nargs="+", help="round positions, starting at 1")
    match = commands.add_parser("match", help="collect single matches by id")
    match.add_argument("ids", type=int, nargs="+")
    commands.add_parser("reparse", help="rebuild documents from saved raw pages")
    args = parser.parse_args(argv)

    store = Store(args.data)
    if args.command == "reparse":
        return reparse(store)
    fetcher = Fetcher(args.delay)
    try:
        matches = args.ids if args.command == "match" else season_matches(args, fetcher)
        return run(matches, fetcher, store)
    except Blocked as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
