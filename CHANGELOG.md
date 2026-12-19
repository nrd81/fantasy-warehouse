# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- `requirements.txt` / `requirements-dev.txt` and a `pyproject.toml` (ruff and pytest configuration).
- `tests/`: pytest unit tests for the pure parsing and transform logic (ID crosswalk, nflverse weekly
  stats, game environment rows, draft-pick value mapping, FantasyPros rank mapping, FF Coach block
  extraction, snake-draft slot math). No network or database needed.
- GitHub Actions CI: ruff, pytest on Python 3.10 and 3.12, a PostgreSQL 16 job that applies `schema.sql`
  and `phase3_views.sql` to an empty database and asserts the key tables and views exist, and shellcheck.
- Dependabot (pip and GitHub Actions), `.gitattributes`, `.editorconfig`, `SECURITY.md`.
- `warehouse_db.py`: one place for the connection string. `DATABASE_URL` is honoured everywhere; the
  original password-file fallback is unchanged.

### Changed
- `draft_live.py`, `draft_sim.py`, `export_intel.py` and `ingest_auction.py` no longer read the password
  file when imported (it is read when they connect), and `ingest_sleeper.py` reads `SLEEPER_USER_ID`
  inside `main()`. Every script can now be imported without a database, secrets file or environment.
- Parsing code in `ingest_external.py`, `ingest_games.py` and `ingest_picks.py` was moved into small
  pure functions (`parse_crosswalk`, `parse_stats`, `parse_games`, `parse_pick_rows`) so it can be tested.
  Behaviour is unchanged.
- Shell wrappers: added a shebang and `set -u -o pipefail`; `cd ... || exit 1` so a failed `cd` cannot run
  the pipeline in the wrong directory; `DATABASE_URL` is assigned before it is exported so a failed
  password lookup is no longer masked. Passes `shellcheck`.
- `.env.example` and `SQL_Cheatsheet.md`: replaced a personal Sleeper user id, private IP and e-mail
  address with placeholders.

### Fixed
- Removed dead variables and an `== False` comparison flagged by ruff (`draft_live.py`, `draft_sim.py`).

## [1.0.0] - 2026-07-31

The state of the repository as published in July 2026.

### Added
- 2026-07-31: Film Room (EPA and ten situational splits), bio layer and persisted ID crosswalk,
  Auction Engine (bid history, room-price curve, scoring-true values, watchlist), Monte Carlo draft
  simulator, live draft console feed, 24-section intel exporter.
- 2026-07-22: FantasyPros expert-consensus feed (the eighth data source) on the draft board.
- 2026-07-18: PolyForm Noncommercial 1.0.0 license; README with hero image and dashboard gallery.
- 2026-07-15: external feeds (nflverse, FantasyCalc, DynastyProcess), behavioral layer, league history,
  edge views, signal computation and the weekly refresh.
- 2026-07-14: schema and the Sleeper ingest (phase 1); portfolio README.
