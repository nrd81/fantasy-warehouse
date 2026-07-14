# fantasy-warehouse

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-star_schema-4169E1?logo=postgresql&logoColor=white)
![Data Source](https://img.shields.io/badge/source-Sleeper_API_(official)-orange)
![Status](https://img.shields.io/badge/status-Phase_1-yellow)

An end-to-end analytics pipeline that also happens to win fantasy leagues: **acquire → warehouse → SQL → dashboard**, fused with behavioral signals about the other managers in the league. Designed to run hands-off, with a phone tap as the only human step.

**Portfolio context:** this is a working demonstration of dimensional modeling (star schema), API ingestion with idempotent upserts, environment-based secrets management, and a cloud/LAN split architecture where GitHub acts as the message bus between two agents.

## Architecture

```
  CLOUD  (Cowork scheduled tasks)                LAN  (Claude Code on GameRig)
  reaches the public web + this repo             reaches postgres-central + servers
  ── acquire: Sleeper API, external feeds ──►  GitHub  ◄── load + analyze + deploy ──
                                                 │
                                             ntfy push ──► phone (approve/deny)
```

- **Cloud half** pulls data (official Sleeper API; later, external feeds) and commits it here — autonomously, on a schedule.
- **LAN half** (a write-scoped service account) pulls this repo and applies it to `postgres-central`, runs analytics, deploys.
- **Phone-in-the-loop:** `ntfy` pings at any decision gate; a tap from the mobile app is the safety gate for anything stateful.

## Data model

Star-ish schema in the `fantasy` Postgres schema:

| Table | Grain | Notes |
|-------|-------|-------|
| `dim_player` | one row per NFL player | full Sleeper player universe |
| `dim_league` / `dim_manager` | league, manager-in-league | |
| `fact_roster` | player-on-roster | current holdings per manager |
| `fact_weekly_stats` | player-week | snaps, targets, air yards, fantasy pts |
| `fact_projection` | player-week-source | multi-source, keeps floor/ceiling |
| `fact_injury` / `fact_vegas` | player-day / team-week | context feeds |
| `manager_signal` | manager-league-signal | behavioral signals from FF Coach |
| `v_manager_roster` | view | starter join across dims + roster |

## What's here (Phase 1)

- `schema.sql` — warehouse DDL: dims, facts, signal bridge, starter view. Idempotent (`create ... if not exists`).
- `ingest_sleeper.py` — pulls leagues, managers, rosters, and the player universe from the **official Sleeper API** (no scraping, no auth) with upsert semantics — safe to re-run.

## Run Phase 1

```bash
# on a host that can reach postgres-central:
export DATABASE_URL=postgresql://USER:PASS@HOST:5432/DB      # never commit this
psql "$DATABASE_URL" -f schema.sql
pip install psycopg2-binary --break-system-packages
python3 ingest_sleeper.py
```

## Roadmap

| Phase | Deliverable |
|-------|-------------|
| **1 (done)** | Schema + Sleeper ingest (this repo) |
| **2** | First external feed (Vegas implied totals or projections) → staging → warehouse |
| **3** | Edge SQL views (buy-low targets, start/sit, waiver timing) + Power BI / Grafana dashboard |
| **4** | Scheduled refresh; sanitized public write-up for the portfolio |

## Guardrails

Official API > polite public scrape > nothing. Respect ToS / robots.txt / rate limits. No secrets in the repo — `DATABASE_URL` and tokens live in env only. League-identifying data stays private; only sanitized schema + code get published.

## License

MIT — see [LICENSE](LICENSE).
