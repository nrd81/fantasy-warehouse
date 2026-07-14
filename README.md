# fantasy-warehouse

A data-analyst-portfolio pipeline that also wins fantasy leagues: **acquire → warehouse (`postgres-central`) → SQL → dashboard**, fused with FF Coach's behavioral signals. Designed to run **hands-off** with a phone in the loop.

## The hands-off architecture
GitHub is the spine. Two agents meet here:

```
  CLOUD  (Cowork / Cowork scheduled tasks)          LAN  (Claude Code on GameRig)
  reaches the public web + this repo                reaches postgres-central + servers
  ── acquire: Sleeper API, scraped feeds ──►  GitHub  ◄── load + analyze + deploy ──
                                                │
                                            ntfy push ──► your phone (approve/deny)
```

- **Cloud half** pulls data (Sleeper official API; later, Bright Data scrapes) and commits it here — autonomously, on a schedule.
- **LAN half** (a write-scoped sibling of `claude-ro`) pulls this repo and applies it to `postgres-central`, runs analytics, deploys.
- **Phone-in-the-loop:** `ntfy` pings you at any decision gate; you approve from the Claude mobile app or an ntfy action button. That tap is the safety gate for anything stateful.

## What's here (Phase 1)
- `schema.sql` — the warehouse DDL (dims, facts, FF Coach signal bridge, a starter view).
- `ingest_sleeper.py` — pulls your leagues, managers, rosters, and the player universe from the **official Sleeper API** (no scraping, no auth) into `postgres-central`. User ID defaults to the one FF Coach uses.

## Run Phase 1
```bash
# on a host that can reach postgres-central (the VM or the local agent):
export DATABASE_URL=postgresql://USER:PASS@HOST:5432/DB      # never commit this
psql "$DATABASE_URL" -f schema.sql
pip install psycopg2-binary --break-system-packages
python3 ingest_sleeper.py
```

## Roadmap
- **Phase 2** — first external feed (Vegas implied totals or projections) via Bright Data → staging → warehouse.
- **Phase 3** — edge SQL views (buy-low targets, start/sit, waiver timing) + a Power BI / Grafana dashboard.
- **Phase 4** — schedule the refresh; publish a *sanitized* write-up to the public portfolio.

## Guardrails
Official API > polite public scrape > nothing. Respect ToS / robots.txt / rate limits. No secrets in the repo (`DATABASE_URL` and tokens live in env only). Keep league-identifying data private; publish only sanitized schema + code.
