<div align="center">

# 🏈 Fantasy Warehouse

### A production data platform that happens to play fantasy football

**Eight data feeds → PostgreSQL star schema → SQL edge views → Power BI**
Refreshed automatically. Backed up nightly. Monitored with a dead-man's switch.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16_·_star_schema-4169E1?logo=postgresql&logoColor=white)
![Power BI](https://img.shields.io/badge/Power_BI-9--page_report-F2C811?logo=powerbi&logoColor=black)
![Sources](https://img.shields.io/badge/data_feeds-8-orange)
![Status](https://img.shields.io/badge/status-v1.0_shipped-brightgreen)

<img src="docs/war_room.png" width="850" alt="The War Room — roster value vs production quadrant analysis"/>

*The differentiator: alongside market and stat feeds, it warehouses the **other managers' behavior** — transaction history, FAAB patterns, tilt windows, news latency — and fuses it into per-manager scouting dossiers no commercial tool can produce.*

</div>

---

## Table of Contents

- [The Dashboard](#the-dashboard)
- [Architecture](#architecture)
- [Data Model](#data-model)
- [Operations](#operations)
- [Getting Started](#getting-started)
- [Guardrails](#guardrails)

---

## The Dashboard

| | |
|:---:|:---:|
| <img src="docs/desk.png" width="420"/><br/>**The Desk** — standing, market pulse, and a DAX-generated trade pitch with a 2-for-1 package finder | <img src="docs/pulse.png" width="420"/><br/>**Season Pulse** — weekly all-play heatmap: luck-stripped strength, boom-bust fingerprints |
| <img src="docs/trade_radar.png" width="420"/><br/>**Trade Radar** — every rival asset priced vs. production, diagonal-shaded mispricing scatter, click-to-retarget pitch text | <img src="docs/manager_dossier.png" width="420"/><br/>**Manager Dossier** — 8-signal behavioral radar, exploit-protocol rules engine, H2H record, "what he threw away" ledger |
| <img src="docs/player_dossier.png" width="420"/><br/>**Player Dossier** — value, owner, weekly shape, and full transaction history for any of 12,000 players | <img src="docs/position_board.png" width="420"/><br/>**Position Board** — consistency map (volatility % vs. production) with position-adaptive metrics |
| <img src="docs/player_splits.png" width="420"/><br/>**Player Splits** — EPA-per-play by situation: game script, red zone, surface, temperature, wind, time slot | <img src="docs/season_pulse_ki.png" width="420"/><br/>**Key Influencers** — ML-driven "what actually drives scoring" analysis on league data |

---

## Architecture

```
 Sleeper API ─────────┐  leagues, rosters, weekly lineups,
 (official)           │  transactions, drafts, matchups, trending
 nflverse ────────────┤  weekly stats + yardage (gsis→sleeper crosswalk)
 nfldata games ───────┤  venue, roof, surface, temp, wind
 FantasyCalc ─────────┤  player market values (daily snapshots)
 FantasyPros ─────────┤  expert consensus ranks (ECR · best/worst · spread)
 DynastyProcess ──────┤  ID crosswalk + draft-pick values
 FF Coach (own PWA) ──┤  behavioral signal profiles (z-scores, verdicts)
 Manual intel notes ──┘
          │
          ▼
   Python ingests — idempotent upserts, loud failures, season auto-rollover
          │   cron: Mon 06:00 full · daily 05:30 market snapshot · 03:30 pg_dump
          ▼
   PostgreSQL 16 · schema `fantasy` · star model + etl_log observability
          │
          ▼
   SQL edge views — league power, hype gap, waiver gold, trade radar,
   manager intel, lineup efficiency, draft ROI, player venue
          │
          ▼
   ├─ Power BI — 9-page analyst workbench: DAX trade pitches, hover
   │  tooltip verdict cards, drill-through dossiers, field parameters
   ├─ FF Coach — private PWA command center: sidebar navigation, omnisearch,
   │  mission-control dashboard, live 14-signal behavioral grids, swipeable
   │  team-themed player cards (identity ⇆ war room), 24-section intel feed
   └─ War Room — auction console: $200 dollar-value board vs the room's
      learned price curve, measurements-only watchlist with max bids, and a
      live bidding view that polls Sleeper directly on draft day
```

*One warehouse, three fronts: the BI report is the deep-analysis workbench, the PWA is the daily driver, and the War Room is draft day. All three render the same SQL-computed decision layer — verdicts are computed once, in the database, never per-screen. (The PWA/console code stays private: it embeds league-specific scouting intelligence.)*

---

## Data Model

| Table | Grain | Source |
|-------|-------|--------|
| `dim_player` / `dim_league` / `dim_manager` | player · league-season · manager | Sleeper |
| `dim_game` / `dim_stadium` | NFL game w/ environment · venue geo | nfldata / seeded |
| `fact_roster` · `fact_lineup` | current roster · weekly lineup history | Sleeper |
| `fact_weekly_stats` | player-week (+ yardage, team, opponent) | nflverse |
| `fact_trade_value` · `fact_pick_value` | player/pick-day snapshot series | FantasyCalc / DynastyProcess |
| `fact_transaction` | player-move (full league-chain history) | Sleeper |
| `fact_matchup` · `fact_draft_pick` · `fact_traded_pick` | scores · draft picks · pick ledger | Sleeper |
| `fact_buzz` | player-day trending adds/drops | Sleeper |
| `fact_expert_rank` | player-day expert consensus (ECR · best · worst · sd) | FantasyPros |
| `manager_signal` | manager-signal (quantitative + z-scored behavioral) | computed / FF Coach |
| `intel_note` | timestamped scouting note | human |
| `etl_log` | every pipeline step's outcome | pipeline |

**Edge Views:** `v_league_power` · `v_market_vs_production` (hype gap) · `v_waiver_gold` · `v_trade_radar` · `v_manager_profile` · `v_manager_intel` · `v_lineup_efficiency` (points left on bench) · `v_draft_roi` · `v_player_venue` · `v_draft_board` (market value × expert consensus draft prep) · `v_manager_tilt` (post-loss decision quality)

### The Decision Layer

[`decision_views.sql`](decision_views.sql) computes *answers*, not just data — once, in SQL, consumed identically by every front end:

- **`v_player_verdict`** — every player gets a league-true verdict (TARGET / AVOID / CLAIM / SELL HIGH / HOLD / FAIR) with a plain-English reason composed from production-vs-price gaps, expert-vs-market divergence, and expert disagreement
- **`v_trade_package`** — best-fit 2-for-1 trade packages: my assets × every rival's top holdings, value-balanced
- **`v_trade_triangle`** — three-team trade cycles where every leg balances within 12% *and* every team receives at a position it measurably needs (`v_position_need`)
- **`v_player_comps`** — equal-value trade currency (±7%) for instant negotiation math
- **`v_live_signals`** — a 14-signal behavioral engine (FAAB velocity, panic-drop rate, post-loss tilt, hot-hand chase quality, zero-start rate, schedule luck, and more) computed live from transaction/lineup/matchup history and percentile-ranked within each league — a scouting report on every manager that refreshes with the pipeline

### The Film Room & Splits ([`film_splits.sql`](film_splits.sql))

Four seasons of nflverse play-by-play (197k plays) bridged into Sleeper-id space via a persisted crosswalk: per-player EPA, CPOE, success rate, aDOT, red-zone/deep target counts, and **Script Δ** (efficiency trailing vs leading — measured script independence). Plus environmental splits (indoor/outdoor, grass/turf, warm/cold, calm/windy, home/road) with an outlier surfacer for players who are secretly a different player in the wind. Bio layer adds age, size, college, and draft capital from immutable data.

### The Auction Engine ([`auction_engine.sql`](auction_engine.sql) + [`ingest_auction.py`](ingest_auction.py))

For auction leagues, the market has a memory: real winning bids from past auctions become **spending identities** per manager (positional allocation, points-per-dollar ROI), a **room-price curve** (what *this specific room* pays for the RB7 or the QB3), **scoring-true dollar values** (market values position-adjusted by measured league-true points), and **`v_my_targets`** — a measurements-only draft watchlist with tiers (ANCHOR / VALUE / LOTTERY), hard max bids, and a receipts string explaining every inclusion. A Monte Carlo snake-draft simulator ([`draft_sim.py`](draft_sim.py)) covers snake formats using observed manager tendencies.

---

## Operations

- **Weekly full refresh** (Mon 06:00), **daily market snapshot** (05:30), **nightly `pg_dump`** with 14-day retention (03:30)
- Every step logs to `fantasy.etl_log`; failures exit non-zero, push a phone notification, and trip an **Uptime-Kuma dead-man monitor** if a scheduled run ever goes silent
- **Season rollover is automatic** — ingests probe the current year and fall back gracefully
- Sources fail **loudly** — row-count assertions refuse implausibly small loads rather than writing garbage

---

## Getting Started

**Bring your own league.** This repo is the *method*, not the data: point it at any PostgreSQL database (`DATABASE_URL`) and any Sleeper account (`SLEEPER_USER_ID`), and the pipeline discovers *your* leagues and builds *your* warehouse from the same public APIs. My data never leaves my homelab. (`ingest_ffcoach.py` is specific to my setup — skip it, or treat it as a template for bridging your own behavioral app. `ingest_fantasypros.py` is optional: set `FANTASYPROS_API_KEY`, or drop exported rankings CSVs into `imports/`, to add the expert-consensus layer.)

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

Point Power BI (Import mode) at the `fantasy` schema, and schedule `refresh_warehouse.sh`, `snapshot_values.sh`, and `backup_warehouse.sh` via cron. A 13-query learning path lives in [`SQL_Cheatsheet.md`](SQL_Cheatsheet.md).

---

## Guardrails

Official APIs and public data files only — no scraping, polite rate limits, and row-level provenance tags (`src`) that keep measured behavior separable from scouting opinion. Secrets live in env/files outside the repo. League-identifying IDs are discovered at runtime, never hardcoded.

---

## License

**[PolyForm Noncommercial 1.0.0](LICENSE)** — free to use, study, modify, and share for any *noncommercial* purpose (personal leagues, learning, research). **Commercial use requires a license** — contact me via [GitHub](https://github.com/nrd81).

---

<div align="center">

*Built on a self-hosted Proxmox homelab · see [homelab-infra](https://github.com/nrd81/homelab-infra)*

</div>
