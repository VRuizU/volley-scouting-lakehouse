# Volley Scouting Lakehouse

Turns public volleyball match statistics into scouting tables on Databricks: who scores, how
efficiently, and in what form each team comes into a match.

**Status:** version 1, Italian SuperLega, plus a collector for the Polish men's league. The
collectors and the table logic are tested locally, and the pipeline runs in a Databricks workspace.

## How it works

```mermaid
flowchart LR
  A[League website] -->|slow, polite requests| B[Collector on your computer]
  B -->|match documents| C[Unity Catalog volume]
  C -->|Auto Loader| D[bronze_match_documents]
  D -->|Auto CDC, SCD type 2| E[match_history]
  E --> F[Silver: matches, sets, players, teams]
  F --> G[Gold: season stats, form before each match]
```

| Layer | Tables |
|---|---|
| Bronze | `bronze_match_documents` |
| Silver | `match_history`, `matches`, `match_sets`, `team_match_stats`, `team_set_stats`, `player_match_stats`, `team_reconciliation` |
| Gold | `player_season_stats`, `team_season_stats`, `team_match_summary` |

The dashboard in `dashboards/` reads these tables. It has three pages: league standings and attack
efficiency, player rankings, and a page to prepare for one opponent.

## Design decisions

- **One match document for every league.** Each league has its own collector, but all of them
  produce the format in `pipeline/contract.py`. Adding a league needs no pipeline change.
- **The collector runs outside Databricks.** Free Edition only allows internet access to a limited
  set of trusted domains. It also keeps request speed under control.
- **Corrections are kept as history.** The Italian league finalizes statistics the day after the
  last match. A changed match becomes a new document, and Auto CDC keeps both versions.
- **Raw pages are saved.** After a parser fix, `volley-collect reparse` rebuilds the documents
  without contacting the website again.
- **Quality rules come from the sport.** A player's points must equal aces + kills + blocks, and
  player sums must match the official team total (`team_reconciliation`).
- **No future information in form columns.** Every `*_before` column in `team_match_summary`
  excludes the match itself, so it can safely feed a win probability model.

Known limits: season reception rates are approximate, because the source only publishes rounded
percentages. `break_points` counts points credited to players, not opponent errors.

## Run it

Needs [uv](https://docs.astral.sh/uv/) and the Databricks CLI.

```bash
uv sync --group spark
uv run pytest
```

Collect matches. `--rounds` counts from the start of the season; leave it out for all rounds.

```bash
uv run volley-collect season --season 2026 --rounds 1 2 3
```

The Polish league (TAURON Liga, formerly PlusLiga) works the same way. Here `--rounds` takes the
round numbers shown on the website:

```bash
uv run volley-collect --league poland season --season 2026 --rounds 11 13
```

Its statistics come from PDF reports. A report can be a printed picture without text (one of the
first nine was); such a match is listed as failed and left out.

Log in and deploy. The dashboard uses the warehouse named "Serverless Starter Warehouse"; change
`warehouse_id` in `databricks.yml` if yours has another name.

```bash
databricks auth login --host <workspace-url> --profile volley
databricks bundle validate --strict -p volley
databricks bundle deploy -p volley
databricks bundle summary -p volley
```

The summary shows the schema name, which gets a prefix with your name in development. Upload the
documents and run the pipeline:

```bash
databricks fs cp -r data/landing dbfs:/Volumes/workspace/<schema>/landing/matches -p volley
databricks bundle run volley -p volley
```

## Data use

This is a non-commercial project. The repository contains code and invented test data only, and
`data/` is git-ignored. The collector waits at least two seconds between requests and stops if the
site refuses one. Check each website's terms before collecting from it.

## Next

1. Japanese SV.League collector, reading the HTML match reports
   ([example match](https://www.svleague.jp/en/match/detail/38053/),
   [its report](https://www.svleague.jp/en/match/form/?id=38053&sheet=b))
   - Before collecting: check the site's terms. Its `robots.txt` allows general crawling but
     reserves AI training, which could affect the win probability model.
   - The report has no reception errors, blocked attacks, break points or team stats per set.
     Look for them elsewhere on the site; otherwise store null, not 0. Attack efficiency needs
     blocked attacks, so it would be blank for players. For teams, the opponent's blocks can
     stand in: the report counts them separately from attack errors.
   - "Positive" receptions exclude perfect ones, so add both for `reception_positive_pct`.
2. Genie Agent, checked against questions with known answers
3. Win probability model, compared with simple baselines
