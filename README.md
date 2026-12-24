# Volley Scouting Lakehouse

Turns public volleyball match statistics into scouting tables on Databricks: who scores, how
efficiently, and in what form each team comes into a match.

**Status:** version 1, Italian SuperLega and Japanese SV.League men, plus a collector for the Polish
men's league that needs the league's permission before wider use. The collectors and the table logic
are tested locally, and the pipeline runs in a Databricks workspace.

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

The dashboard in `dashboards/` reads these tables. A league filter applies to its three
pages: league standings and attack efficiency, player rankings, and a page to prepare for one opponent.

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

The Japanese league takes the match week numbers shown on the website:

```bash
uv run volley-collect --league japan season --season 2026 --rounds 8
```

It does not publish reception errors, break points, team statistics per set, or which player was
blocked. Those are null, so attack efficiency is available for its teams but not for its players.

The Polish league (TAURON Liga, formerly PlusLiga) works the same way. Here `--rounds` takes the
round numbers shown on the website:

```bash
uv run volley-collect --league poland season --season 2026 --rounds 11 13
```

Its statistics come from PDF reports. A report can be a printed picture without text (one of the
first nine was); such a match is listed as failed and left out.
The [site's terms](https://www.tauronliga.pl/documents/id/1.html) forbid downloading a substantial part
of its databases without written consent, so ask the league before collecting more than a sample.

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

1. Genie Agent, checked against questions with known answers
2. Win probability model, compared with simple baselines. The SV.League's `robots.txt` reserves AI
   training, so decide first whether its matches can be used here
