# fantasy-warehouse

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16_star_schema-4169E1?logo=postgresql&logoColor=white)
![Power BI](https://img.shields.io/badge/Power_BI-9_page_report-F2C811?logo=powerbi&logoColor=black)
![Sources](https://img.shields.io/badge/sources-7_feeds-orange)
![Status](https://img.shields.io/badge/status-v1.0_shipped-brightgreen)

A production data platform that happens to play fantasy football: **seven data feeds → PostgreSQL star schema → SQL edge views → Power BI**, refreshed automatically, backed up nightly, monitored with a dead-man's switch. The differentiator: alongside market and stat feeds it warehouses the *other managers' behavior* — transaction history, FAAB patterns, tilt windows, news latency — and fuses it into per-manager scouting dossiers no commercial tool can produce.

**Portfolio context:** end-to-end demonstration of dimensional modeling, multi-vendor ID crosswalking, idempotent ELT with observability, time-variant fact handling (daily market snapshots), semantic-model design in Power BI (star schema, DAX measure library, field parameters, drill-through architecture), and the model-surgery story of consolidating an inherited 28-table spaghetti model into a governed 20-table star.

## Architecture

```
 Sleeper API ─────────┐  leagues, rosters, weekly lineups,
 (official)           │  transactions, drafts, matchups, trending
 nflverse ────────────┤  weekly stats + yardage (gsis→sleeper crosswalk)
 nfldata games ───────┤  venue, roof, surface, temp, wind
 FantasyCalc ─────────┤  player market values (daily snapshots)
 DynastyProcess ──────┤  ID crosswalk + draft-pick values
 FF Coach (own PWA) ──┤  behavioral signal profiles (z-scores, verdicts)
 Manual intel notes ──┘
          │
          ▼
   Python ingests (idempotent upserts, loud failures, season auto-rollover)
          │  cron: Mon 06:00 full · daily 05:30 market snapshot · 03:30 pg_dump
          ▼
   PostgreSQL 16 · schema `fantasy` · star model + etl_log observability
          │
          ▼
   SQL edge views (league power, hype gap, waiver gold, trade radar,
   manager intel, lineup efficiency, draft ROI, player venue)
          │
          ▼
   Power BI: 9-page report — Desk, Position Board, War Room, Season Pulse,
   Trade Radar, Player & Manager Dossiers, Film Room — with DAX-generated
   trade pitches and scouting reports
```

## Data model (schema `fantasy`)

| Table | Grain | Source |
|-------|-------|--------|
| `dim_player` / `dim_league` / `dim_manager` | player · league-season · manager | Sleeper |
| `dim_game` / `dim_stadium` | NFL game w/ environment · venue geo | nfldata / seeded |
| `fact_roster` (starter/bench) | player-on-roster | Sleeper |
| `fact_lineup` | player-week lineup slot (history) | Sleeper matchups |
| `fact_weekly_stats` (+yardage, team, opponent) | player-week | nflverse |
| `fact_trade_value` | player-day-format (snapshot series) | FantasyCalc |
| `fact_pick_value` | pick-day (rank→value derived) | DynastyProcess |
| `fact_transaction` | player-move | Sleeper (league-chain walk) |
| `fact_matchup` / `fact_draft_pick` / `fact_traded_pick` | scores · picks · pick ledger | Sleeper |
| `fact_buzz` | player-day trending adds/drops | Sleeper |
| `manager_signal` | manager-signal (quant + FF Coach z-scored) | computed / FF Coach |
| `intel_note` | timestamped scouting note | human |
| `etl_log` | every pipeline step's outcome | pipeline |

**Edge views:** `v_league_power`, `v_market_vs_production` (hype gap), `v_waiver_gold`, `v_trade_radar`, `v_manager_profile`, `v_manager_intel`, `v_lineup_efficiency` (points left on bench), `v_draft_roi`, `v_player_venue` (geo/environment splits).

## The dashboard

*Screenshots in `docs/` — highlights:*

- **The Desk** — standing, market pulse, and a DAX-generated "Today's Move" trade pitch with a 2-for-1 package finder that searches the roster for value-window offers.
- **Season Pulse** — weekly all-play win heatmap: luck-stripped strength, boom-bust fingerprints per manager.
- **The War Room** — roster value vs. production quadrant chart with animated play axis and a self-writing manager scouting card.
- **Trade Radar** — every rival asset priced against production (hype gap), diagonal-shaded mispricing scatter, click-to-retarget pitch text.
- **Manager Dossier** — drill-through psychological workup: 8-signal radar, exploit protocol rules engine, H2H record, "what he threw away" ledger, traded-pick book.
- **Player Dossier** — value, owner, weekly shape, full transaction history for any of 12,000 players.

- docs/desk.png

## Operations

Weekly full refresh, daily market snapshot, and nightly `pg_dump` (14-day retention) via cron; every step logs to `fantasy.etl_log`; failures exit non-zero, notify via ntfy, and trip an Uptime-Kuma dead-man monitor if a scheduled run ever goes silent. Season rollover is automatic (ingests probe the current year and fall back). Sources fail *loudly* — row-count assertions refuse implausibly small loads.

## Run it

```bash
export DATABASE_URL=postgresql://USER:PASS@HOST:5432/DB
export SLEEPER_USER_ID=<your sleeper user id>
pip install psycopg2-binary json5

psql "$DATABASE_URL" -f schema.sql
python3 ingest_sleeper.py && python3 ingest_external.py && python3 ingest_picks.py
python3 ingest_transactions.py && python3 ingest_history.py && python3 ingest_games.py
psql "$DATABASE_URL" -f compute_signals.sql
psql "$DATABASE_URL" -f phase3_views.sql
```

Then point Power BI (Import mode) at the `fantasy` schema. Schedule `refresh_warehouse.sh`, `snapshot_values.sh`, `backup_warehouse.sh` via cron.

## Guardrails

Official APIs and public data files only — no scraping, polite rate limits, row-level provenance on subjective signals (`src` tags separate measured behavior from scouting opinion). Secrets in env/files outside the repo. League-identifying IDs discovered at runtime, never hardcoded.

## License

MIT — see [LICENSE](LICENSE).
