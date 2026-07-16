# fantasy-warehouse

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16_star_schema-4169E1?logo=postgresql&logoColor=white)
![Sources](https://img.shields.io/badge/sources-Sleeper_%7C_nflverse_%7C_FantasyCalc-orange)
![Status](https://img.shields.io/badge/status-Phases_1--4_live-brightgreen)

An end-to-end analytics pipeline that also happens to win fantasy leagues: **API ingest → Postgres star schema → SQL views → notebooks & dashboards**, refreshed automatically every week. The twist: alongside player stats it warehouses the *other managers' behavior* — transaction history, FAAB spending, panic drops — and turns it into negotiating leverage.

**Portfolio context:** working demonstration of dimensional modeling, idempotent API ingestion, ID crosswalking across data vendors, window-function analytics (all-play expected wins), and scheduled ELT — the full data-analyst stack on real, personally meaningful data.

## Architecture

```
 Sleeper API ──────┐
 (leagues, rosters,│
  transactions,    ├──►  Python ingests  ──►  PostgreSQL 16       ──►  SQL views      ──►  Jupyter notebooks
  drafts, matchups)│     (idempotent          `fantasy` schema         (edge layer)        Power BI dashboards
 nflverse ─────────┤      upserts,            star schema
 (weekly stats)    │      cron: Mon 06:00)
 FantasyCalc ──────┘
 (market values)
```

## Data model (schema `fantasy`)

| Table | Grain | Source |
|-------|-------|--------|
| `dim_player` | NFL player | Sleeper (12k+ players) |
| `dim_league` / `dim_manager` | league-season / manager-in-league | Sleeper |
| `fact_roster` | player-on-roster | Sleeper |
| `fact_weekly_stats` | player-week | nflverse (gsis→sleeper ID crosswalk) |
| `fact_trade_value` | player-day-format | FantasyCalc (dynasty + redraft snapshots) |
| `fact_transaction` | player-move | Sleeper (walks `previous_league_id` chains for full history) |
| `fact_matchup` | manager-week score | Sleeper |
| `fact_draft_pick` / `fact_traded_pick` | pick / future-pick ownership | Sleeper |
| `manager_signal` | manager-signal | computed (churn, FAAB aggression, regret drops) |

**Views (the edge layer):** `v_league_power` (roster market value rankings), `v_market_vs_production` (price vs. output — the `hype_gap`), `v_waiver_gold` (valued players nobody rosters), `v_trade_radar` (rivals' assets, priced), `v_manager_profile` (behavioral tells per manager).

## What's here

| File | Purpose |
|------|---------|
| `schema.sql` | Warehouse DDL — dims, facts, signal bridge. Idempotent. |
| `ingest_sleeper.py` | Leagues, managers, rosters, player universe |
| `ingest_external.py` | nflverse weekly stats + FantasyCalc values (with URL fallback + validation) |
| `ingest_transactions.py` | Full transaction history via league-chain walking |
| `ingest_history.py` | Matchup scores, drafts, traded picks |
| `compute_signals.sql` | Behavioral signals → `manager_signal` + profile view |
| `phase3_views.sql` | The edge views |
| `SQL_Cheatsheet.md` | 13 teaching queries, beginner → window functions |
| `refresh_warehouse.sh` | One-shot refresh (all ingests + signals + push notification) |

## Example insights this produces

- **All-play luck analysis** — expected wins from weekly all-play records vs. actual record exposes which managers' self-assessments are inflated by schedule luck.
- **Hype gap** — market rank minus production rank flags sell-high and buy-low candidates.
- **Regret drops** — every drop joined to today's market value, ranked. Trade-talk ammunition.
- **Behavioral profiles** — moves/season, FAAB aggression, and trade frequency per manager identify who overbids, who never trades, and who cuts stars on bad news.

## Run it

```bash
export DATABASE_URL=postgresql://USER:PASS@HOST:5432/DB   # never commit this
export SLEEPER_USER_ID=<your sleeper user id>             # GET https://api.sleeper.app/v1/user/<username>
pip install psycopg2-binary

psql "$DATABASE_URL" -f schema.sql
python3 ingest_sleeper.py
python3 ingest_external.py
python3 ingest_transactions.py
python3 ingest_history.py
psql "$DATABASE_URL" -f compute_signals.sql
psql "$DATABASE_URL" -f phase3_views.sql
```

Schedule `refresh_warehouse.sh` via cron for hands-off weekly refresh.

## Guardrails

Official APIs and public data files only — no scraping, no paywalled content, polite rate limiting throughout. Secrets live in env vars, never in the repo. League-identifying IDs stay out of the code; the pipeline discovers leagues at runtime from your Sleeper user id.

## License

MIT — see [LICENSE](LICENSE).
